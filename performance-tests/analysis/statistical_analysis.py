"""Estatísticas descritivas, comparações pareadas, hipóteses e sensibilidade.

Cada execução é uma observação. As cinco repetições formam os blocos
usados para comparar as arquiteturas, evitando pseudorreplicação.
"""
import csv
import math
from collections import defaultdict
from itertools import product
from statistics import mean, median, stdev

ARCH = ("monolith", "microservices")
DELAYS = (100, 500, 2000)
VUS = (1, 10, 50, 100)
REPS = (1, 2, 3, 4, 5)
T95 = 2.7764451051977987  # t de Student, 95%, 4 graus de liberdade
T95_BY_N = {4: 3.182446305284263, 5: T95}
DESCRIPTIVE_METRICS = (
    "total_requests", "throughput", "latency_avg_ms", "latency_min_ms",
    "latency_med_ms", "latency_max_ms", "latency_p90_ms", "latency_p95_ms",
    "latency_p99_ms", "error_rate_percent", "check_success_percent",
    "check_failure_percent",
)
COMPARATIVE_METRICS = (
    "latency_avg_ms", "latency_p95_ms", "latency_p99_ms",
    "throughput", "error_rate_percent",
)
RESOURCE_METRICS = tuple(
    f"{metric}_{stat}" for metric in ("cpu_percent", "memory_mib", "memory_percent")
    for stat in ("mean", "max")
)
SENSITIVITY_METRICS = COMPARATIVE_METRICS + (
    "app_cpu_percent_mean", "app_memory_mib_mean",
)
# Seis execuções da repetição 5 após a suspensão, registradas no protocolo anterior.
POST_RESUME = {"E13", "E16", "E24", "E11", "E19", "E07"}
STRATEGIES = ("affected_pairs", "exclude_block5")


def write_csv(rows, path):
    """Exportar uma tabela; o diretório é criado pelo script principal."""
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def describe(values, metric, resource=False):
    """Média e dispersão entre as cinco execuções, não entre requisições."""
    if len(values) != 5 or any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError(f"Amostra inválida: {metric}")
    if metric.endswith("_percent") and any(v > 100 for v in values):
        raise ValueError(f"Percentual inválido: {metric}")
    avg, sd = mean(values), stdev(values)
    # Preservar a definição de CV do código anterior.
    cv = None
    if avg > 0:
        if resource and "memory_percent" not in metric and "cpu_percent" not in metric:
            cv = 100 * sd / avg
        elif not resource and not metric.endswith("_percent"):
            cv = (sd / avg) * 100
    return dict(n=len(values), mean=avg, median=median(values), std=sd,
                cv_percent=cv, min=min(values), max=max(values))


def describe_groups(records, fields, metrics, resource=False):
    """Agrupar por cenário (e fase/origem, no caso de recursos)."""
    groups = defaultdict(list)
    for row in records:
        key = tuple(int(row[f]) if f in ("delay_ms", "vus") else row[f] for f in fields)
        groups[key].append(row)
    result = []
    for key, rows in sorted(groups.items()):
        if len(rows) != 5 or {int(r["repetition"]) for r in rows} != set(REPS):
            raise ValueError(f"Repetições incompletas: {key}")
        for metric in metrics:
            values = [float(r[metric]) for r in rows]
            result.append({**dict(zip(fields, key)), "metric": metric,
                           **describe(values, metric, resource)})
    return result


def confidence(values):
    """IC t bilateral de 95% para a média das diferenças dentro dos blocos."""
    avg, sd = mean(values), stdev(values)
    margin = T95_BY_N[len(values)] * sd / math.sqrt(len(values))
    return avg, avg - margin, avg + margin


def relative_difference(monolith, microservices, metric):
    if metric.endswith("_percent") or monolith == 0:
        return None
    return ((microservices - monolith) / monolith) * 100


def calculate_comparisons(records):
    """Comparar micro - mono dentro de cada repetição, para o mesmo delay/VUs."""
    data = {(int(r["delay_ms"]), int(r["vus"]), r["architecture"],
             int(r["repetition"])): r for r in records}
    if len(records) != 120 or set(data) != set(product(DELAYS, VUS, ARCH, REPS)):
        raise ValueError("Pareamento incompleto ou duplicado")
    comparisons, pairs = [], []
    for delay, vus in product(DELAYS, VUS):
        for metric in COMPARATIVE_METRICS:
            mono = [float(data[delay, vus, "monolith", rep][metric]) for rep in REPS]
            micro = [float(data[delay, vus, "microservices", rep][metric]) for rep in REPS]
            differences = [b - a for a, b in zip(mono, micro)]
            for rep, a, b, delta in zip(REPS, mono, micro, differences):
                pairs.append(dict(delay_ms=delay, vus=vus, metric=metric,
                                  repetition=rep, monolith=a, microservices=b,
                                  difference=delta,
                                  relative_difference_percent=relative_difference(a,b,metric)))
            avg, lo, hi = confidence(differences)
            a, b = mean(mono), mean(micro)
            comparisons.append(dict(delay_ms=delay, vus=vus, metric=metric,
                n_pairs=len(REPS), monolith_mean=a, microservices_mean=b,
                mean_difference=avg, difference_std=stdev(differences),
                relative_difference_percent=relative_difference(a,b,metric),
                ci95_lower=lo, ci95_upper=hi))
    return comparisons, pairs


# Contrastes das hipóteses: preservar as referências e unidades do estudo original.

def calculate_hypotheses(records):
    data = {}
    for row in records:
        key = (row["architecture"], int(row["delay_ms"]),
               int(row["vus"]), int(row["repetition"]))
        value = float(row["latency_avg_ms"])
        if key in data or not math.isfinite(value) or value <= 0:
            raise ValueError(f"Latencia ou chave invalida: {key}")
        data[key] = value

    if set(data) != set(product(ARCH, DELAYS, VUS, REPS)):
        raise ValueError("Esperados 120 registros e cinco blocos completos")

    def effect(delay, vus, rep, relative):
        mono = data[("monolith", delay, vus, rep)]
        micro = data[("microservices", delay, vus, rep)]
        delta = micro - mono
        return 100 * delta / mono if relative else delta

    summaries, pairs = [], []

    def contrast(hypothesis, measure, reference, target):
        relative = measure == "relative"
        # H1: efeito micro - mono na condicao alvo.
        # H2/H3: efeito alvo - efeito referencia, dentro do bloco.
        metadata = {
            "hypothesis": hypothesis,
            "measure": measure,
            "unit": ("percent" if hypothesis == "H1" else "pp")
                    if relative else "ms",
            "reference_delay_ms": reference[0] if reference else "",
            "reference_vus": reference[1] if reference else "",
            "target_delay_ms": target[0],
            "target_vus": target[1],
        }
        values = []
        for rep in REPS:
            base = effect(*reference, rep, relative) if reference else None
            end = effect(*target, rep, relative)
            delta = end - base if base is not None else end
            values.append(delta)
            pairs.append({**metadata, "repetition": rep,
                          "reference_effect": base, "target_effect": end,
                          "contrast": delta})

        avg, lo, hi = confidence(values)
        sd = stdev(values)
        summaries.append({
            **metadata, "n_blocks": len(values),
            "blocks": ";".join(map(str, REPS)),
            "mean_contrast": avg, "std": sd,
            "ci95_lower": lo, "ci95_upper": hi,
        })

    for delay, vus in product(DELAYS, VUS):
        contrast("H1", "absolute", None, (delay, vus))
        contrast("H1", "relative", None, (delay, vus))

    for vus in VUS:
        for low, high in ((100, 500), (500, 2000), (100, 2000)):
            contrast("H2", "relative", (low, vus), (high, vus))

    for delay in DELAYS:
        for vus in VUS[1:]:
            for measure in ("absolute", "relative"):
                contrast("H3", measure, (delay, 1), (delay, vus))

    return summaries, pairs

# Recursos: comparar somas da aplicação e medidas do hospedeiro.
def compare_resources(runs):
    """Comparacao descritiva por condicao; sem testes inferenciais."""
    groups = defaultdict(dict)
    fields = ("phase", "delay_ms", "vus", "scope")
    for row in runs:
        if row["scope"] not in ("host", "application"):
            continue
        key = tuple(row[f] for f in fields)
        pair_key = row["architecture"], row["repetition"]
        if pair_key in groups[key]:
            raise ValueError(f"Registro duplicado: {key}, {pair_key}")
        groups[key][pair_key] = row

    expected = set(product(ARCH, REPS))
    if len(groups) != 48:
        raise ValueError("Esperados 48 grupos de comparacao de recursos")
    result = []
    for key, rows in sorted(groups.items()):
        if set(rows) != expected:
            raise ValueError(f"Pareamento incompleto: {key}")
        for metric in RESOURCE_METRICS:
            mono = [rows["monolith", rep][metric] for rep in range(1, 6)]
            micro = [rows["microservices", rep][metric] for rep in range(1, 6)]
            differences = [b - a for a, b in zip(mono, micro)]
            avg_mono, avg_micro = mean(mono), mean(micro)
            result.append({
                **dict(zip(fields, key)),
                "metric": metric,
                "n_pairs": 5,
                "monolith_mean": avg_mono,
                "microservices_mean": avg_micro,
                "mean_difference": mean(differences),
                "difference_std": stdev(differences),
                "difference_unit": "MiB" if "memory_mib" in metric else "pp",
                "relative_difference_percent": (
                    100 * (avg_micro - avg_mono) / avg_mono if avg_mono > 0 else None
                ),
            })
    return result

# Sensibilidade: recalcular ICs sem as observações pós-suspensão.
def sign_ci(lo, hi):
    return "positive" if lo > 0 else "negative" if hi < 0 else "includes_zero"

def compare(values, affected, strategy):
    reps = sorted(values)
    keep = [rep for rep in reps if not (
        rep == 5 and (affected or strategy == "exclude_block5"))]
    avg, lo, hi = confidence([values[rep] for rep in reps])
    alt, altlo, althi = confidence([values[rep] for rep in keep])
    return dict(strategy=strategy, affected=affected,
                n_full=len(reps), n_sensitivity=len(keep),
                blocks=";".join(map(str, keep)),
                full_mean=avg, full_ci95_lower=lo, full_ci95_upper=hi,
                sensitivity_mean=alt, sensitivity_ci95_lower=altlo,
                sensitivity_ci95_upper=althi,
                change=alt-avg,
                full_ci_direction=sign_ci(lo, hi),
                sensitivity_ci_direction=sign_ci(altlo, althi))

def sensitivity_analysis(records, resource_rows, block_values):
    # Reutilizar os resumos de recursos da medição já carregados em memória.
    resource_rows = [row for row in resource_rows
                     if row["phase"] == "measurement" and row["scope"] == "application"]
    resources = {row["run_id"]: row for row in resource_rows}
    if len(resources) != 120 or len(resource_rows) != 120:
        raise ValueError("Resumos de recursos ausentes ou duplicados")
    if set(resources) != {row["run_id"] for row in records}:
        raise ValueError("Run IDs de recursos divergentes")

    data, scenario_data = {}, defaultdict(dict)
    affected_conditions = set()
    for row in records:
        delay, vus, rep = map(int, (row["delay_ms"], row["vus"], row["repetition"]))
        arch, scenario = row["architecture"], row["scenario_id"]
        key = (delay, vus, arch, rep)
        if key in data or rep in scenario_data[scenario]:
            raise ValueError("Medicao duplicada")
        resource = resources[row["run_id"]]
        for field in ("scenario_id", "architecture", "delay_ms", "vus", "repetition"):
            if str(row[field]) != str(resource[field]):
                raise ValueError("Metadados de recursos divergentes")
        if int(resource["n_samples"]) != 5:
            raise ValueError("Quantidade invalida de coletas")
        values = {metric: float(row[metric]) for metric in SENSITIVITY_METRICS[:5]}
        values.update(app_cpu_percent_mean=float(resource["cpu_percent_mean"]),
                      app_memory_mib_mean=float(resource["memory_mib_mean"]))
        if any(not math.isfinite(v) or v < 0 for v in values.values()):
            raise ValueError("Metrica invalida")
        data[key] = values
        scenario_data[scenario][rep] = values
        if scenario in POST_RESUME and rep == 5:
            affected_conditions.add((delay, vus))

    if len(data) != 120 or len(scenario_data) != 24 or len(affected_conditions) != 5:
        raise ValueError("Plano experimental ou condicoes afetadas divergentes")
    if not POST_RESUME.issubset(scenario_data):
        raise ValueError("Cenario posterior a suspensao ausente")
    if any(set(rows) != set(range(1, 6)) for rows in scenario_data.values()):
        raise ValueError("Blocos incompletos")

    checks = []
    for scenario in sorted(POST_RESUME):
        for metric in SENSITIVITY_METRICS:
            baseline = mean([scenario_data[scenario][rep][metric] for rep in range(1, 5)])
            post = scenario_data[scenario][5][metric]
            checks.append(dict(scenario_id=scenario, repetition=5, metric=metric,
                               prior_four_mean=baseline, post_resume=post,
                               difference=post-baseline,
                               relative_change_percent=100*(post-baseline)/baseline
                               if baseline > 0 else None))

    comparisons = []
    for delay in (100, 500, 2000):
        for vus in (1, 10, 50, 100):
            for metric in SENSITIVITY_METRICS:
                values = {rep: data[delay, vus, "microservices", rep][metric] -
                               data[delay, vus, "monolith", rep][metric]
                          for rep in range(1, 6)}
                for strategy in STRATEGIES:
                    comparisons.append(dict(delay_ms=delay, vus=vus, metric=metric,
                        **compare(values, (delay, vus) in affected_conditions, strategy)))

    # Contrastes H1-H3: preservar exatamente as definicoes do modulo de hipoteses.
    fields = ("hypothesis", "measure", "unit", "reference_delay_ms",
              "reference_vus", "target_delay_ms", "target_vus")
    groups = defaultdict(dict)
    for row in block_values:
        key = tuple(row[field] for field in fields)
        rep = row["repetition"]
        if rep in groups[key]:
            raise ValueError("Contraste duplicado")
        groups[key][rep] = row["contrast"]
    hypotheses = []
    for key, values in groups.items():
        if set(values) != set(range(1, 6)):
            raise ValueError("Contraste com blocos incompletos")
        target = (key[5], key[6])
        reference = (key[3], key[4])
        affected = target in affected_conditions or reference in affected_conditions
        for strategy in STRATEGIES:
            hypotheses.append(dict(zip(fields, key), **compare(values, affected, strategy)))

    if (len(checks), len(comparisons), len(hypotheses)) != (42, 168, 108):
        raise ValueError("Quantidades de sensibilidade divergentes")
    return checks, comparisons, hypotheses


def analyze(records, resources):
    """Gerar as mesmas onze tabelas analíticas do código anterior."""
    fields = ("scenario_id", "architecture", "delay_ms", "vus")
    descriptive = describe_groups(records, fields, DESCRIPTIVE_METRICS)
    comparisons, pairs = calculate_comparisons(records)
    hypotheses, blocks = calculate_hypotheses(records)
    resource_descriptive = describe_groups(resources, fields + ("phase", "scope"),
                                           RESOURCE_METRICS, resource=True)
    resource_comparisons = compare_resources(resources)
    checks, sensitivity_comparisons, sensitivity_hypotheses = sensitivity_analysis(
        records, resources, blocks)
    tables = {
        "descriptive-statistics.csv": descriptive,
        "comparative-statistics.csv": comparisons,
        "paired-differences.csv": pairs,
        "hypothesis-contrasts.csv": hypotheses,
        "hypothesis-block-values.csv": blocks,
        "resource-run-statistics.csv": resources,
        "resource-descriptive-statistics.csv": resource_descriptive,
        "resource-comparative-statistics.csv": resource_comparisons,
        "sensitivity-post-resume.csv": checks,
        "sensitivity-comparisons.csv": sensitivity_comparisons,
        "sensitivity-hypotheses.csv": sensitivity_hypotheses,
    }
    expected = (288, 60, 300, 54, 270, 840, 1008, 288, 42, 168, 108)
    if tuple(map(len, tables.values())) != expected:
        raise ValueError("Quantidade de registros analíticos divergente")
    return tables
