"""Gera gráficos do Closed Load a partir das tabelas já consolidadas."""
import csv
from pathlib import Path

import matplotlib.pyplot as plt

BASE = Path(__file__).resolve().parents[1] / "results" / "analysis" / "closed-load"
DELAYS = (100, 500, 2000)
VUS = (1, 10, 50, 100)
ARCH = {"monolith": "Monólito", "microservices": "Microsserviços"}


def read_table(name):
    with (BASE / "tables" / name).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def save(fig, name):
    """PNG para visualização e SVG vetorial para a monografia."""
    for extension in ("png", "svg"):
        fig.savefig(BASE / "figures" / f"{name}.{extension}", dpi=220,
                    bbox_inches="tight")
    plt.close(fig)


def plot_metric(rows, metric, title, ylabel, name):
    """Um painel por delay; cada ponto é a média de cinco execuções."""
    data = {(r["architecture"], int(r["delay_ms"]), int(r["vus"])): r
            for r in rows if r["metric"] == metric}
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.8), layout="constrained")
    for ax, delay in zip(axes, DELAYS):
        for arch, label in ARCH.items():
            selected = [data[arch, delay, vus] for vus in VUS]
            values = [float(r["mean"]) for r in selected]
            errors = [float(r["std"]) for r in selected]
            # Eixo categórico: cada configuração aparece com o mesmo espaçamento.
            ax.errorbar(range(len(VUS)), values, yerr=errors, marker="o",
                        capsize=3, label=label)
        ax.set_title(f"Delay: {delay} ms")
        ax.set_xticks(range(len(VUS)), VUS)
        ax.set_xlabel("VUs")
        ax.grid(alpha=0.25)
    axes[0].set_ylabel(ylabel)
    axes[0].legend(fontsize=8)
    fig.suptitle(title + " — média ± desvio-padrão entre execuções")
    save(fig, name)


def plot_overhead(rows):
    """H1 relativa: média das diferenças percentuais pareadas e IC t de 95%."""
    data = {(int(r["target_delay_ms"]), int(r["target_vus"])): r
            for r in rows if r["hypothesis"] == "H1" and r["measure"] == "relative"}
    fig, ax = plt.subplots(figsize=(7.5, 4.5), layout="constrained")
    for delay in DELAYS:
        selected = [data[delay, vus] for vus in VUS]
        values = [float(r["mean_contrast"]) for r in selected]
        lower = [v - float(r["ci95_lower"]) for v, r in zip(values, selected)]
        upper = [float(r["ci95_upper"]) - v for v, r in zip(values, selected)]
        ax.errorbar(range(len(VUS)), values, yerr=[lower, upper],
                    marker="o", capsize=3, label=f"{delay} ms")
    ax.axhline(0, color="gray", linewidth=0.8)
    ax.set_xticks(range(len(VUS)), VUS)
    ax.set_xlabel("VUs")
    ax.set_ylabel("Overhead relativo (%)")
    ax.set_title("Overhead da latência média — IC individual de 95%")
    ax.grid(alpha=0.25)
    ax.legend(title="Delay")
    save(fig, "overhead-relativo")


def main():
    (BASE / "figures").mkdir(parents=True, exist_ok=True)
    descriptive = read_table("descriptive-statistics.csv")
    resources = [r for r in read_table("resource-descriptive-statistics.csv")
                 if r["phase"] == "measurement" and r["scope"] == "application"]

    metrics = [
        ("latency_avg_ms", "Latência média", "Latência (ms)", "latencia-media"),
        ("latency_p95_ms", "Latência P95", "Latência (ms)", "latencia-p95"),
        ("latency_p99_ms", "Latência P99", "Latência (ms)", "latencia-p99"),
        ("throughput", "Vazão", "Requisições/s", "throughput"),
    ]
    for metric, title, ylabel, name in metrics:
        plot_metric(descriptive, metric, title, ylabel, name)
    plot_metric(resources, "cpu_percent_mean", "CPU da aplicação",
                "CPU (%)", "cpu")
    plot_metric(resources, "memory_mib_mean", "Memória da aplicação",
                "Memória (MiB)", "memoria")
    plot_overhead(read_table("hypothesis-contrasts.csv"))
    print(f"Graficos gerados: 7 | PNG e SVG | {BASE / 'figures'}")


if __name__ == "__main__":
    main()
