# tcc-llm-architecture-performance

Projeto experimental do TCC de Ciência da Computação da Universidade Federal do Maranhão (UFMA).

**Tema:** Análise Comparativa da Latência entre Arquiteturas Monolítica e de Microsserviços em Aplicações com Integração Simulada a LLMs.

O objetivo é comparar o desempenho das duas arquiteturas sob diferentes atrasos simulados e condições de carga. O LLM é representado por uma espera bloqueante (`Thread.sleep(delayMs)`) e uma resposta determinística, sem inferência real.

## Arquiteturas

| Serviço | Responsabilidade | Porta | CPU | RAM |
|---|---|---|---:|---:|
| `monolith` | Chat e simulador na mesma aplicação | 8080 | 4 | 2 GiB |
| `chat-service` | Chat e chamada HTTP síncrona via RestClient | 8081 | 2 | 1 GiB |
| `llm-service` | Simulador do LLM | 8082 (interna) | 2 | 1 GiB |

As arquiteturas são executadas separadamente, com a mesma quota total de CPU e memória. A distribuição por serviço e o número de JVMs fazem parte da comparação.

## Tecnologias

Java 21, Spring Boot 4.1.2, Maven, Docker Compose (WSL2), k6, Python 3.14.3, psutil 7.2.2 e Matplotlib (gráficos).

## Estrutura

```text
monolith/tcc-llm-monolith/
microservices/
  chat-service/
  llm-service/
performance-tests/
  scripts/                 # Execução e monitoramento da carga fechada
  analysis/                # Análise e gráficos da carga fechada
  open-load/
    scripts/               # Execução e monitoramento da carga aberta
    analysis/              # Pilotos, análise definitiva e gráficos
  results/                 # Dados locais (não versionados)
  requirements.txt
docs/
  experimental-design.md
  experimental-environment.md
docker-compose.yml
README.md
```

## Experimentos

| Modelo | Variável de carga | Cenários | Repetições | Execuções concluídas |
|---|---|---:|---:|---:|
| Fechado (Closed Load) | 1, 10, 50 e 100 VUs | 24 | 5 | 120 |
| Aberto (Open Load) | Taxa programada de chegada | 30 | 5 | 150 |

Ambos utilizam atrasos de 100, 500 e 2000 ms, aquecimento de 60 s, medição de 60 s e cooldown de 10 s. A ordem foi randomizada por blocos com semente 42. O planejamento detalha as taxas de chegada, critérios de análise e limitações.

**Situação em 01/12/2026:** 270 execuções oficiais concluídas, análises geradas e validadas localmente. A coleta exploratória (pilotos e testes preliminares) não integra essa amostra.

## Preparação

Na raiz do projeto, com Python, k6 e Docker Desktop disponíveis:

```powershell
python -m pip install -r performance-tests/requirements.txt
python -m pip install matplotlib==3.11.2
```

A instalação do Matplotlib é necessária para os gráficos, não para gerar carga. Java e Maven locais são opcionais para execução via Docker.

## Reproduzir os experimentos

Os comandos abaixo são para reprodução, não para repetir a coleta já concluída. Preserve os dados existentes, confira o ambiente e execute apenas um runner por vez.

### Carga fechada

```powershell
python performance-tests/scripts/run-experiments.py --mode plan-only
python performance-tests/scripts/run-experiments.py --mode preliminary --max-runs 1
python performance-tests/scripts/run-experiments.py --mode official --max-runs 10 --confirm-official
```

A coleta oficial usa checkpoint e retoma as pendências. O plano CSV é exportado por `plan-only`. Preserve o plano e capture o log de cada lote (por exemplo, com `Tee-Object`).

### Carga aberta

```powershell
python performance-tests/open-load/scripts/run-open-experiments.py --help
python performance-tests/open-load/scripts/run-open-batch.py --mode plan-only
python performance-tests/open-load/scripts/run-open-batch.py --mode run --max-runs 1 --confirm-open-load
```

A última linha exemplifica um lote oficial de uma execução pendente; o runner de lote utiliza o manifesto e o checkpoint. Antes de iniciar, confirme as imagens locais corretas, as quotas e o espaço disponível. Os modos smoke, pilot e controlled-check são exploratórios.

## Analisar os resultados existentes

Não é necessário iniciar Docker nem gerar carga para analisar os arquivos já coletados.

```powershell
python performance-tests/analysis/analyze-results.py
python performance-tests/analysis/plot-closed-load.py

python performance-tests/open-load/analysis/analyze-open-load.py --verify-raw
python performance-tests/open-load/analysis/plot-open-load.py
```

| Modelo | Dados originais | Análises e gráficos |
|---|---|---|
| Fechado | `performance-tests/results/official/` | `performance-tests/results/analysis/closed-load/` |
| Aberto | `performance-tests/results/open-load/controlled/` | `performance-tests/results/open-load/analysis/controlled/` |
| Pilotos abertos | `performance-tests/results/open-load/pilot/` | `performance-tests/results/open-load/analysis/pilots/` |

A análise fechada produz 12 tabelas e 7 gráficos; a aberta, 10 tabelas CSV, um relatório JSON e 8 gráficos. As figuras são exportadas em PNG e SVG.

Os dados, checkpoints, logs e figuras geradas são mantidos localmente e em backup independente do Git. Resultados preliminares, smoke e controlled-check foram arquivados fora do projeto; preserve-os como evidência metodológica. A existência de uma pasta `.gitkeep` não significa que seus dados estejam no repositório. Um clone sem os dados não consegue reproduzir as tabelas existentes apenas executando os analisadores.

## Documentação

- [Planejamento experimental](docs/experimental-design.md): hipóteses, protocolos, métricas, análises e limitações.
- [Ambiente experimental](docs/experimental-environment.md): hardware, software, Docker, scripts, validação e rastreabilidade.
