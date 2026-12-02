"""Valida os dados oficiais e coordena a análise do Closed Load.

Execute na raiz do projeto. Os resultados originais nunca são alterados.
"""
import csv
import json
import math
import re
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from statistics import mean

from statistical_analysis import (
    ARCH, DELAYS, VUS, REPS, analyze, write_csv,
)

BASE_DIR = Path(__file__).resolve().parents[1]
OFFICIAL_DIR = BASE_DIR / "results" / "official"
OUTPUT_DIR = BASE_DIR / "results" / "analysis" / "closed-load" / "tables"
PHASES = ("warmup", "measurement")
TIMES = (10, 20, 30, 40, 50)
SERVICES = {
    "monolith": ("monolith",),
    "microservices": ("chat-service", "llm-service"),
}
LIMITS_MIB = {"monolith": 2048, "chat-service": 1024, "llm-service": 1024}
UNITS = {
    "B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3,
    "TiB": 1024**4, "kB": 1000, "KB": 1000,
    "MB": 1000**2, "GB": 1000**3, "TB": 1000**4,
}
FIELDS = {
    "timestamp_utc", "elapsed_seconds", "source", "container",
    "cpu_percent", "memory_percent", "memory_usage", "error",
}


def read_summary(path, phase):
    """Cada CSV resumido deve conter uma única execução."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if len(rows) != 1:
        raise ValueError(f"CSV inválido: {path}")
    row = rows[0]
    if (row["experiment_type"], row["phase"], row["run_id"], row["duration"]) != (
        "official", phase, path.stem, "60s"
    ):
        raise ValueError(f"Metadados inválidos: {path}")

    # Conferir o CSV com o JSON original e os contadores/latências do k6.
    report = json.loads(path.with_suffix(".json").read_text(encoding="utf-8-sig"))
    for key, value in row.items():
        original = report["scenario"][key]
        if isinstance(original, (int, float)):
            if not math.isclose(float(value), original, rel_tol=1e-12, abs_tol=1e-12):
                raise ValueError(f"CSV e JSON divergem: {path}, {key}")
        elif value != original:
            raise ValueError(f"CSV e JSON divergem: {path}, {key}")
    metrics = report["summary"]["metrics"]
    reqs = metrics["http_reqs"]["values"]
    checks = metrics["checks"]["values"]
    latency = metrics["http_req_duration"]["values"]
    expected = {
        "total_requests": reqs["count"], "throughput": reqs["rate"],
        "error_rate_percent": metrics["http_req_failed"]["values"]["rate"] * 100,
        "check_success_percent": checks["rate"] * 100,
        "check_failure_percent": (1 - checks["rate"]) * 100,
    }
    for name, key in (("avg","avg"), ("min","min"), ("med","med"), ("max","max"),
                      ("p90","p(90)"), ("p95","p(95)"), ("p99","p(99)")):
        expected[f"latency_{name}_ms"] = latency[key]
    for key, value in expected.items():
        if not math.isclose(float(row[key]), value, rel_tol=1e-10, abs_tol=1e-10):
            raise ValueError(f"Métrica divergente do k6: {path}, {key}")
    return row


def load_measurements():
    """Conferir 120 execuções, 24 cenários e o checkpoint oficial."""
    expected = {
        (arch, delay, vus, rep)
        for arch, delay, vus, rep in product(ARCH, DELAYS, VUS, REPS)
    }
    records = []
    for path in sorted((OFFICIAL_DIR / "measurement").glob("E*.csv")):
        if not path.name.endswith(("_raw.csv", "_resources.csv")):
            records.append(read_summary(path, "measurement"))
    records.sort(key=lambda row: (row["scenario_id"], int(row["repetition"])))
    actual = {(r["architecture"], int(r["delay_ms"]), int(r["vus"]),
               int(r["repetition"])) for r in records}
    keys = {f'{r["scenario_id"]}_rep{r["repetition"]}' for r in records}
    checkpoint = json.loads((OFFICIAL_DIR / "completed-runs.json").read_text(encoding="utf-8-sig"))
    expected_keys = {f"E{i:02d}_rep{rep}" for i in range(1, 25) for rep in REPS}
    if len(records) != 120 or actual != expected or keys != expected_keys:
        raise ValueError("Plano experimental incompleto ou duplicado")
    if len(checkpoint) != 120 or set(checkpoint) != keys:
        raise ValueError("Checkpoint divergente")

    # O aquecimento não entra nas métricas principais de desempenho.
    warmups = sorted(p for p in (OFFICIAL_DIR / "warmup").glob("E*.csv")
                     if not p.name.endswith(("_raw.csv", "_resources.csv")))
    if {p.stem for p in warmups} != {r["run_id"] for r in records}:
        raise ValueError("Aquecimentos ausentes ou extras")
    by_id = {r["run_id"]: r for r in records}
    for path in warmups:
        row = read_summary(path, "warmup")
        for field in ("scenario_id", "architecture", "delay_ms", "vus", "repetition"):
            if row[field] != by_id[path.stem][field]:
                raise ValueError(f"Aquecimento divergente: {path}")
    return records


# Leitura dos recursos: selecionar os cinco ciclos internos de cada fase.
def nonnegative(value):
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"Valor numerico invalido: {value}")
    return value

def memory_mib(value):
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([A-Za-z]+)\s*", value)
    if not match or match[2] not in UNITS:
        raise ValueError(f"Formato de memoria desconhecido: {value!r}")
    return nonnegative(match[1]) * UNITS[match[2]] / 1024**2

def load_cycles(path, architecture):
    """Retorna os cinco ciclos completos, identificados pelo tempo nominal."""
    services = SERVICES[architecture]
    expected = {"host", *services}
    cycles = {}
    timestamps = {}

    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not FIELDS.issubset(reader.fieldnames or []):
            raise ValueError("Cabecalho de recursos invalido")

        for row in reader:
            if None in row or None in row.values() or row["error"].strip():
                raise ValueError("Registro incompleto ou erro do monitor")

            elapsed = nonnegative(row["elapsed_seconds"])
            stamp = datetime.fromisoformat(row["timestamp_utc"])
            if stamp.utcoffset() != timedelta(0):
                raise ValueError("Timestamp sem fuso UTC")
            if timestamps.setdefault(elapsed, stamp) != stamp:
                raise ValueError("Timestamps divergentes no mesmo ciclo")

            cpu = nonnegative(row["cpu_percent"])
            mem_pct = nonnegative(row["memory_percent"])

            if row["source"] == "host":
                source = "host"
                if row["container"].strip() or cpu > 100 or mem_pct > 100:
                    raise ValueError("Registro do host invalido")
                mem = memory_mib(row["memory_usage"])
            elif row["source"] == "container":
                matches = [
                    s for s in services
                    if row["container"].endswith(f"-{s}-1")
                ]
                if len(matches) != 1:
                    raise ValueError(f"Container inesperado: {row['container']}")
                source = matches[0]
                usage = row["memory_usage"].split("/")
                if len(usage) != 2:
                    raise ValueError("Uso/limite de memoria invalido")
                mem, limit = map(memory_mib, usage)
                if not math.isclose(limit, LIMITS_MIB[source], abs_tol=0.01):
                    raise ValueError(f"Limite de memoria divergente: {source}")
            else:
                raise ValueError(f"Origem inesperada: {row['source']}")

            cycle = cycles.setdefault(elapsed, {})
            if source in cycle:
                raise ValueError(f"Origem duplicada aos {elapsed}s: {source}")
            cycle[source] = (cpu, mem, mem_pct)

    for elapsed, cycle in cycles.items():
        if set(cycle) != expected:
            raise ValueError(f"Ciclo incompleto aos {elapsed}s")

    selected = []
    for nominal in TIMES:
        matches = [t for t in cycles if abs(t - nominal) <= 2]
        if len(matches) != 1:
            raise ValueError(f"Esperado um ciclo em {nominal} +/- 2s")
        elapsed = matches[0]
        cycle = dict(cycles[elapsed])
        # Somar os consumos no mesmo ciclo, nunca os maximos isolados.
        cpu = sum(cycle[s][0] for s in services)
        mem = sum(cycle[s][1] for s in services)
        limit = sum(LIMITS_MIB[s] for s in services)
        cycle["application"] = (cpu, mem, 100 * mem / limit)
        selected.append((nominal, elapsed, timestamps[elapsed], cycle))

    if any(a[2] >= b[2] for a, b in zip(selected, selected[1:])):
        raise ValueError("Timestamps dos ciclos fora de ordem")

    return selected

def summarize_run(record, phase, official_dir):
    run_id = record["run_id"]
    if Path(run_id).name != run_id or "/" in run_id or "\\" in run_id:
        raise ValueError("Run ID invalido")
    architecture = record["architecture"]
    path = official_dir / phase / f"{run_id}_resources.csv"

    try:
        cycles = load_cycles(path, architecture)
    except (ValueError, OSError, KeyError) as exc:
        raise ValueError(f"{path}: {exc}") from exc

    result = []
    for scope in ("host", *SERVICES[architecture], "application"):
        samples = [cycle[scope] for _, _, _, cycle in cycles]
        row = {
            "run_id": run_id,
            "scenario_id": record["scenario_id"],
            "architecture": architecture,
            "delay_ms": int(record["delay_ms"]),
            "vus": int(record["vus"]),
            "repetition": int(record["repetition"]),
            "phase": phase,
            "scope": scope,
            "n_samples": len(samples),
        }
        for index, metric in enumerate(("cpu_percent", "memory_mib", "memory_percent")):
            values = [s[index] for s in samples]
            row[f"{metric}_mean"] = mean(values)
            row[f"{metric}_max"] = max(values)
        result.append(row)
    return result


def main():
    records = load_measurements()
    resources = [
        row for record in records for phase in PHASES
        for row in summarize_run(record, phase, OFFICIAL_DIR)
    ]
    if len(resources) != 840:
        raise ValueError("Quantidade de resumos de recursos incorreta")

    # Calcular tudo antes de gravar, sem escrever em results/official.
    tables = analyze(records, resources)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(records, OUTPUT_DIR / "consolidated-measurements.csv")
    for name, rows in tables.items():
        write_csv(rows, OUTPUT_DIR / name)
    print("Medicoes oficiais: 120 | Cenarios: 24 | Repeticoes: 5 | OK")
    print("Checkpoint e resumos CSV/JSON: OK | Fases: 240")
    print("Arquivos de recursos: 240 | Ciclos internos: 1200 | OK")
    print(f"Tabelas geradas: {1 + len(tables)}")
    print(f"Resultados: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
