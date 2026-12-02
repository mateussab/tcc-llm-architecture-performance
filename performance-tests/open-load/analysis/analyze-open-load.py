"""Valida, consolida e analisa os experimentos oficiais de carga aberta."""
import argparse
import csv
import json
import math
import re
from datetime import datetime
from pathlib import Path
from statistics import mean
from statistical_analysis import descriptive, compare, hypotheses, METRICS

RATES = {100: (100, 500, 1000, 1500, 2000), 500: (20, 100, 200, 300, 400), 2000: (5, 25, 50, 75, 100)}
ARCHS = ('monolith', 'microservices')
COUNTERS = ('open_iterations_started', 'open_iterations_completed', 'open_requests_valid', 'http_reqs', 'dropped_iterations')


def require(condition, message):
    if not condition:
        raise ValueError(message)


# Leitura dos arquivos locais, sem classes ou dependencias externas.
def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def verify_raw_counts(path, expected):
    # Soma apenas os contadores, sem guardar milhoes de linhas na memoria.
    totals = dict.fromkeys(COUNTERS, 0.0)
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        require({'metric_name', 'metric_value', 'timestamp'} <= set(reader.fieldnames or ()),
                f'Cabecalho invalido: {path}')
        rows = 0
        for row in reader:
            rows += 1
            metric = row['metric_name']
            if metric in totals:
                value = float(row['metric_value'])
                require(math.isfinite(value) and value >= 0, f'Valor bruto invalido: {path}')
                totals[metric] += value
    require(rows and totals == expected, f'Contadores brutos divergentes: {path}')


def key(r):
    return f"{r['architecture']}_{r['delay_ms']}ms_{r['rate']}rps_rep{r['repetition']}"


def mib(value):
    match = re.fullmatch(r'\s*([\d.]+)\s*(B|KiB|MiB|GiB|kB|MB|GB)\s*', value.split('/')[0])
    require(match, f'Unidade de memoria desconhecida: {value}')
    factors = {'B': 1, 'KiB': 1024, 'MiB': 1024**2, 'GiB': 1024**3, 'kB': 1000, 'MB': 1000**2, 'GB': 1000**3}
    return float(match[1])*factors[match[2]]/1024**2


def resource_stats(rows, arch, label):
    # Janela definida antes da coleta: 5 a 55 s; exclui bordas.
    groups = {}
    for r in rows:
        require(r['status'] == 'ok', f'Monitoramento com erro: {label}')
        if 5 <= float(r['elapsed_seconds']) <= 55:
            service = r['source']
            if service == 'container':
                service = next((s for s in ('monolith', 'chat-service', 'llm-service') if r['container'].endswith('-'+s+'-1')), None)
                require(service, f'Container desconhecido: {r}')
            groups.setdefault(service, []).append(r)
    services = ['monolith'] if arch == 'monolith' else ['chat-service', 'llm-service']
    require(set(groups) == set(services+['host', 'k6']), f'Fontes ausentes: {label}')
    result = []
    for service, group in groups.items():
        cpu = [float(r['cpu_percent']) for r in group]
        mem = [mib(r['memory_usage']) for r in group]
        pct = [float(r['memory_percent']) for r in group]
        require(all(math.isfinite(x) and x >= 0 for x in cpu+mem+pct), f'Recurso invalido: {label}')
        result.append(dict(source=service, samples=len(group), cpu_mean_pct=mean(cpu), cpu_max_pct=max(cpu), memory_mean_mib=mean(mem), memory_max_mib=max(mem), memory_mean_pct=mean(pct)))
    # Soma das medias por servico (nao soma de maximos ou percentuais de memoria).
    app = [r for r in result if r['source'] in services]
    result.append(dict(source='architecture', samples=min(r['samples'] for r in app), cpu_mean_pct=sum(r['cpu_mean_pct'] for r in app), cpu_max_pct=None, memory_mean_mib=sum(r['memory_mean_mib'] for r in app), memory_max_mib=None, memory_mean_pct=None))
    return result


def load(root, verify_raw=False):
    # 1. Confere a matriz e seleciona somente os IDs oficiais do checkpoint.
    require(root.is_dir(), f"Diretorio ausente: {root}")
    manifest = read_json(root / ('experimental-plan.json'))
    checkpoint = read_json(root / ('completed-runs.json'))
    plan = manifest['runs']
    done = checkpoint['runs']
    baseline = manifest['environment']
    expected_keys = {key(dict(architecture=a, delay_ms=d, rate=r, repetition=i)) for a in ARCHS for d, rates in RATES.items() for r in rates for i in range(1,6)}
    require(manifest['seed'] == 42 and manifest['repetitions'] == 5 and len(plan) == 150 and {key(r) for r in plan} == expected_keys, 'Matriz incorreta')
    require([r['repetition'] for r in plan] == [i for i in range(1,6) for _ in range(30)], 'Blocos incorretos')
    require((checkpoint['total'], checkpoint['completed'], checkpoint['pending']) == (150,150,0) and set(done) == expected_keys, 'Checkpoint incompleto')
    require(not checkpoint['incomplete_attempts'], 'Tentativas incompletas exigem revisao')
    folders = [done[key(r)]['run_id'] for r in plan]
    require(len(set(folders)) == 150, 'Run IDs duplicados')
    require({p.parent.name for p in root.glob('*/metadata.json')} == set(folders), 'Pastas divergentes do checkpoint')
    phases = []
    resources = []
    audit = []
    times = []
    commits = set()
    configs = {}
    raw_verified = 0
    for order, (run, folder) in enumerate(zip(plan, folders), 1):
        a,d,r,rep = (run[x] for x in ('architecture','delay_ms','rate','repetition'))
        tag = dict(order=order, run_id=folder, architecture=a, delay_ms=d, rate=r, nominal_concurrency=r*d//1000, repetition=rep)
        # 2. Confere identidade, configuracao e ambiente da execucao.
        meta = read_json(root / (folder+'/metadata.json'))
        outcome = read_json(root / (folder+'/outcome.json'))
        require(done[key(run)]['status'] == outcome['status'] == 'completed' and outcome['error'] is None and outcome['cleanup_error'] is None, f'Execucao incompleta: {folder}')
        expected = dict(mode='controlled', architecture=a, delay_ms=d, rates=[r], repetition=rep, pre_allocated_vus=400, max_vus=400, warmup_seconds=60, measurement_seconds=60, cooldown_seconds=10, planned_measurement_iterations=r*60)
        require(meta['run_id']==folder and all(meta['plan'].get(k)==v for k,v in expected.items()), f'Metadados divergentes: {folder}')
        for field in ('sha256','k6_version','docker_version','python_version','docker_resources'):
            require(meta[field]==baseline[field], f'Ambiente divergente: {folder} / {field}')
        images = {'monolith':'tcc-llm-monolith:1.0'} if a=='monolith' else {'chat-service':'tcc-chat-service:1.0','llm-service':'tcc-llm-service:1.0'}
        require(meta['image_ids']=={s:baseline['image_ids'][image] for s,image in images.items()}, f'Imagens divergentes: {folder}')
        compose = (root / folder / 'compose-config.yml').read_text(encoding='utf-8-sig')
        require(configs.setdefault(a,compose)==compose, f'Compose efetivo divergente: {folder}')
        commits.add(meta['git_commit'])
        times.append(datetime.fromisoformat(meta['timestamp_utc']))
        # 3. Valida cada fase e extrai as metricas.
        for phase in ('warmup','measurement'):
            prefix = folder+'/'+phase+'/'
            label = prefix.rstrip('/')
            data = read_json(root / (prefix+'summary.json'))
            val = read_json(root / (prefix+'validation.json'))
            inv = read_json(root / (prefix+'invocation.json'))
            exp = data['experiment']
            summary = data['summary']
            metrics = summary['metrics']
            expected = dict(run_id=folder+'_'+phase, experiment_type='open-load', mode='constant', architecture=a, delay_ms=d, duration_seconds=60, graceful_stop_seconds=30, http_timeout_seconds=60, pre_allocated_vus=400, max_vus=400, planned_iterations_nominal=r*60, segments=[dict(index=1,kind='hold',start_s=0,end_s=60,start_rate=r,end_rate=r)])
            require(all(exp.get(k)==v for k,v in expected.items()), f'Resumo divergente: {label}')
            env = inv['environment']
            expected_env = dict(ARCHITECTURE=a, DELAY_MS=d, MODE='constant', RUN_ID=folder+'_'+phase, PRE_ALLOCATED_VUS=400, RATE=r, DURATION_SECONDS=60)
            require(inv['phase']==phase and all(env.get(k)==v for k,v in expected_env.items()) and read_json(root / (prefix+'k6-config.json'))=={}, f'Invocacao divergente: {label}')
            # Contadores do k6 e do runner devem concordar.
            counts = {n:metrics[n]['values']['count'] if n in metrics else 0 for n in COUNTERS}
            require(all(n in metrics for n in COUNTERS[:-1]) and all(val[n]==v for n,v in counts.items()), f'Contadores divergentes: {label}')
            started, completed, valid, requests, dropped = counts.values()
            require(0<=valid<=completed<=requests<=started and dropped>=0, f'Contagens invalidas: {label}')
            require(val['planned_iterations_nominal']==r*60 and math.isclose(val['valid_per_nominal'],valid/(r*60)) and math.isclose(val['nominal_valid_rate_rps'],valid/60), f'Taxas divergentes: {label}')
            fail=metrics['http_req_failed']['values']
            checks=metrics['open_request_valid_rate']['values']
            require(fail['passes']+fail['fails']==requests and checks['passes']==valid and checks['fails']==completed-valid, f'Taxas de erro inconsistentes: {label}')
            duration=summary['state']['testRunDurationMs']/1000
            require(60<=duration<=90.5, f'Duracao inesperada: {label}')
            trend=metrics['http_req_duration']['values']
            vus=metrics['vus']['values']['max']
            require(vus<=400 and metrics['vus_max']['values']['max']==400, f'VUs divergentes: {label}')
            # Recursos: somente amostras internas para a media.
            rr=read_csv(root / prefix / 'resources.csv')
            require(len(rr)==val['resources_rows'] and sum(x['source']=='k6' and x['status']=='ok' for x in rr)==val['k6_samples'] and val['resource_errors']==0, f'Monitoramento divergente: {label}')
            rs=resource_stats(rr,a,label)
            raw_present=(root / prefix / 'raw.csv').is_file()
            if verify_raw:
                require(raw_present, f'CSV bruto ausente: {label}')
                verify_raw_counts(root / prefix / 'raw.csv', counts)
                raw_verified+=1
            app=next(x for x in rs if x['source']=='architecture')
            base=dict(**tag,phase=phase)
            resources.extend(dict(**base,**x) for x in rs)
            # Uma linha por fase; descartes nao sao falhas HTTP.
            phases.append(dict(**base, planned=r*60, **counts, nominal_delta=started+dropped-r*60,
                valid_per_nominal_pct=100*valid/(r*60), dropped_pct=100*dropped/(started+dropped), valid_rps_nominal=valid/60, valid_rps_effective=valid/duration,
                duration_actual_s=duration, invalid_requests=completed-valid, incomplete_iterations=started-completed, http_failure_pct=100*fail['rate'], vus_observed_max=vus,
                **{f'latency_{name}_ms':trend[k] for name,k in [('avg','avg'),('min','min'),('med','med'),('max','max'),('p90','p(90)'),('p95','p(95)'),('p99','p(99)')]},
                app_cpu_pct=app['cpu_mean_pct'], app_memory_mib=app['memory_mean_mib'], cpu_ms_per_valid_estimate=(app['cpu_mean_pct']/100)*60*1000/valid if valid else None))
            audit.append(dict(**base, raw_present=raw_present, raw_verified=verify_raw, log_present=(root / prefix / 'k6.log').is_file(), resource_rows=len(rr), interior_min_samples=min(x['samples'] for x in rs), warnings='; '.join(val['warnings'])))
    require(len(commits)==1 and times==sorted(times) and len(set(times))==150, 'Commit ou ordem temporal divergente')
    return phases,resources,audit,dict(git_commit=next(iter(commits)), first_start=times[0].isoformat(), last_start=times[-1].isoformat(), max_gap_s=max((b-a).total_seconds() for a,b in zip(times,times[1:])), raw_phases_verified=raw_verified, environment=baseline)


def save_csv(path, rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    root=Path('performance-tests/results/open-load')
    parser.add_argument('--input',type=Path,default=root/'controlled',help='Diretorio local de coleta')
    parser.add_argument('--output',type=Path,default=root/'analysis'/'controlled',help='Diretorio separado para analise')
    parser.add_argument('--verify-raw',action='store_true',help='Rele todos os CSVs brutos locais e compara contadores')
    args=parser.parse_args()
    if args.input.resolve()==args.output.resolve() or (args.input.is_dir() and args.input.resolve() in args.output.resolve().parents):
        parser.error('Saida deve ficar fora do diretorio original da coleta')
    phases, resources, audit, meta = load(args.input, args.verify_raw)
    # Warmup e diagnostico; apenas measurement entra na estatistica.
    rows = [r for r in phases if r['phase'] == 'measurement']
    rr = [r for r in resources if r['phase'] == 'measurement']
    fields=('architecture','delay_ms','rate','nominal_concurrency')
    desc=descriptive(rows,fields,METRICS)
    pairs,comp=compare(rows)
    blocks,contrasts=hypotheses(pairs)
    res_desc=descriptive(rr,fields+('source',),('cpu_mean_pct','memory_mean_mib','cpu_max_pct','memory_max_mib','memory_mean_pct'))
    # Arquivos novos, separados da coleta original.
    args.output.mkdir(parents=True,exist_ok=True)
    tables={'consolidated-measurements':rows,'phase-statistics':phases,'validation-audit':audit,
            'descriptive-statistics':desc,'paired-differences':pairs,'comparative-statistics':comp,
            'hypothesis-block-values':blocks,'hypothesis-contrasts':contrasts,'resource-run-statistics':rr,
            'resource-descriptive-statistics':res_desc}
    for name,table in tables.items():
        save_csv(args.output/(name+'.csv'),table)
    report=dict(status='OK',runs=len(rows),scenarios=30,repetitions=5,phases=len(phases),
        measurement_valid=sum(r['open_requests_valid'] for r in rows),measurement_dropped=sum(r['dropped_iterations'] for r in rows),
        measurement_invalid=sum(r['invalid_requests'] for r in rows),measurement_incomplete=sum(r['incomplete_iterations'] for r in rows),
        warmup_valid=sum(r['open_requests_valid'] for r in phases if r['phase']=='warmup'),
        nominal_delta_range=[min(r['nominal_delta'] for r in phases),max(r['nominal_delta'] for r in phases)],
        resource_rows=sum(r['resource_rows'] for r in audit),interior_samples_range=[min(r['interior_min_samples'] for r in audit),max(r['interior_min_samples'] for r in audit)],
        raw_phases_present=sum(r['raw_present'] for r in audit),log_phases_present=sum(r['log_present'] for r in audit),
        phases_with_validation_warnings=sum(bool(r['warnings']) for r in audit),**meta,
        limitations=['IC t de 95% nao ajustados por multiplicidade, n=5; exploratorios, condicionados as suposicoes do modelo.',
            'Latencias HTTP apenas de requisicoes observadas; descartes nao possuem latencia medida.',
            'CPU por requisicao e estimativa baseada na media de cinco amostras internas e 60 s nominais; nao e medicao integral.',
            'H2 compara concorrencia nominal, nao taxa fixa; delay e taxa variam juntos.',
            'A ausencia de CSV bruto no ZIP impede verificacao independente dos contadores brutos sem --verify-raw.'])
    (args.output/'analysis-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f"Medicoes oficiais: {len(rows)} | Cenarios: 30 | Repeticoes: 5 | OK")
    print(f"Validas: {report['measurement_valid']} | Descartadas: {report['measurement_dropped']}")
    print(f"Fases com CSV bruto verificado: {report['raw_phases_verified']}/300")
    print(f"Resultados: {args.output.resolve()}")


if __name__=='__main__':
    main()
