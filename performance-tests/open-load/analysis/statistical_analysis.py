"""Estatistica descritiva, comparacao pareada e hipoteses H1, H2 e H3."""
from collections import defaultdict
from statistics import mean, median, stdev
from math import sqrt

# Quantil t bilateral 95%, 4 graus de liberdade (cinco blocos).
T95 = 2.7764451051977987
METRICS = ('latency_avg_ms','latency_med_ms','latency_p90_ms','latency_p95_ms','latency_p99_ms',
           'valid_rps_nominal','valid_rps_effective','valid_per_nominal_pct','dropped_pct',
           'http_failure_pct','app_cpu_pct','app_memory_mib','cpu_ms_per_valid_estimate')


def describe(values):
    x = [v for v in values if v is not None]
    n=len(x)
    if not n:
        return dict(n=0,mean=None,median=None,std=None,min=None,max=None,ci95_lower=None,ci95_upper=None)
    avg=mean(x)
    sd=stdev(x) if n>1 else None
    # IC t apenas quando as cinco repeticoes planejadas estao presentes.
    margin=T95*sd/sqrt(n) if n==5 else None
    return dict(n=n,mean=avg,median=median(x),std=sd,min=min(x),max=max(x),
                ci95_lower=avg-margin if margin is not None else None,ci95_upper=avg+margin if margin is not None else None)


def grouped(rows, fields):
    groups=defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in fields)].append(row)
    return groups


def descriptive(rows, fields, metrics):
    # Agrupa as cinco repeticoes de cada cenario e resume cada metrica.
    results = []
    for k, group in sorted(grouped(rows, fields).items()):
        for metric in metrics:
            values = [row[metric] for row in group]
            results.append(dict(**dict(zip(fields, k)), metric=metric, **describe(values)))
    return results


def compare(rows):
    paired=[]
    results=[]
    # O par usa mesmo delay, taxa e repeticao (bloco).
    fields=('delay_ms','rate','nominal_concurrency','repetition')
    for k,g in sorted(grouped(rows,fields).items()):
        by_arch={r['architecture']:r for r in g}
        if len(g)!=2 or set(by_arch)!={'monolith','microservices'}:
            raise ValueError(f'Par incompleto: {k}')
        for m in METRICS:
            a,b=(by_arch[arch][m] for arch in ('monolith','microservices'))
            diff=b-a if a is not None and b is not None else None
            paired.append(dict(**dict(zip(fields,k)),metric=m,monolith=a,microservices=b,difference=diff,
                               relative_difference_pct=100*diff/a if a not in (0,None) and diff is not None else None))
    # Resume as cinco diferencas pareadas; nao agrupa requisicoes individuais.
    group_fields=fields[:-1]+('metric',)
    for k,g in sorted(grouped(paired,group_fields).items()):
        for measure in ('difference','relative_difference_pct'):
            results.append(dict(**dict(zip(group_fields,k)),measure=measure,**describe([r[measure] for r in g])))
    return paired,results


def hypotheses(pairs):
    # H1: micro - mono; H2: overhead relativo no delay maior menos menor;
    # H3: mudanca de overhead absoluto e relativo entre niveis adjacentes.
    p=[r for r in pairs if r['metric']=='latency_avg_ms']
    index={(r['delay_ms'],r['nominal_concurrency'],r['repetition']):r for r in p}
    blocks=[]
    def contrast(h,measure,ref_d,ref_c,d,c,rep):
        target=index[d,c,rep][measure]
        value=target if ref_d is None else target-index[ref_d,ref_c,rep][measure]
        blocks.append(dict(hypothesis=h,measure=measure,reference_delay_ms=ref_d,reference_nominal_concurrency=ref_c,target_delay_ms=d,target_nominal_concurrency=c,repetition=rep,contrast=value))
    delays=(100,500,2000)
    levels=(10,50,100,150,200)
    for rep in range(1,6):
        for d in delays:
            for c in levels:
                contrast('H1','difference',None,None,d,c,rep)
        for d1,d2 in zip(delays,delays[1:]):
            for c in levels:
                contrast('H2','relative_difference_pct',d1,c,d2,c,rep)
        for d in delays:
            for c1,c2 in zip(levels,levels[1:]):
                for measure in ('difference','relative_difference_pct'):
                    contrast('H3',measure,d,c1,d,c2,rep)
    # Nao usa ausencia de significancia como evidencia de equivalencia.
    fields=('hypothesis','measure','reference_delay_ms','reference_nominal_concurrency','target_delay_ms','target_nominal_concurrency')
    results=[dict(**dict(zip(fields,k)),**describe([r['contrast'] for r in g])) for k,g in grouped(blocks,fields).items()]
    return blocks,results
