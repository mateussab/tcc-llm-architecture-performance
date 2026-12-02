# Ambiente experimental

## 1. Hardware e software

Configuração registrada durante a preparação experimental de novembro de 2026. Os registros de cada coleta prevalecem sobre valores históricos quando houver divergências.

| Componente | Especificação |
|---|---|
| Processador | AMD Ryzen 5 3600, 6 núcleos físicos, 12 lógicos |
| Memória | 16 GiB DDR4, 2 × 8 GiB, 2400 MT/s |
| GPU | NVIDIA GeForce RTX 2060 (não utilizada para inferência) |
| Placa-mãe | Gigabyte B550M AORUS ELITE |
| Sistema | Windows 11 Pro 64 bits, build 26300 (10.0.26300.9974) |
| JDK do host | Oracle 21.0.10+8-LTS-217 |
| Java dos contêineres | Eclipse Temurin 21.0.13.1+2-LTS |
| Spring Boot | 4.1.2 |
| Maven (imagem de build consultada) | 3.9.16; Java 21.0.12.1 |
| Docker Desktop / Engine | 4.76.0 / 29.5.2 |
| Docker Compose | 5.1.4 |
| WSL / kernel Docker | 2.7.3.0 / 6.6.114.1-microsoft-standard-WSL2 |
| k6 | 2.4.0 |
| Python / psutil | 3.14.3 / 7.2.2 |
| PowerShell | 5.1.26100.9818 |
| Git | 2.53.0.windows.3 |
| Matplotlib (análise posterior, 01/12/2026) | 3.11.2 |

A versão do Maven refere-se à imagem consultada, não a uma instalação no host. A GPU e a placa-mãe são registros anteriores da preparação. Matplotlib foi instalado após a coleta para geração de figuras.

### Armazenamento

| Unidade | Disco | Uso |
|---|---|---|
| C: | Patriot P300 NVMe 128 GB | Windows e temporários |
| D: | Toshiba HDWD110 SATA 1 TB | Docker Desktop e backup |
| E: | WD10JPVX-22JC3T0 SATA 1 TB | Projeto e resultados |

As unidades NTFS foram identificadas em discos físicos diferentes. A separação reduz concorrência direta de I/O, mas não elimina interferências de hardware. Existe ainda um SSD Kingston SA400S37/240G. Espaço livre varia ao longo do tempo; conferir antes de reproduzir a coleta.

## 2. Docker e aplicações

Docker Desktop utiliza WSL2, Linux AMD64, contexto `desktop-linux`, rede bridge `tcc-network` (nome efetivo `tcc-llm-architecture-performance_tcc-network`). O servidor Docker reportou 12 CPUs lógicas e 8.284.901.376 bytes de memória (aprox. 7,72 GiB). Esses valores não correspondem às quotas de cada aplicação.

| Serviço | Imagem | CPU | RAM | RAM + swap | Porta |
|---|---|---:|---:|---:|---|
| monolith | `tcc-llm-monolith:1.0` | 4 | 2 GiB | 4 GiB | 8080 publicada |
| chat-service | `tcc-chat-service:1.0` | 2 | 1 GiB | 2 GiB | 8081 publicada |
| llm-service | `tcc-llm-service:1.0` | 2 | 1 GiB | 2 GiB | 8082 interna |

RAM + swap é o limite observado na preparação; não indica uso efetivo de swap. As quotas foram verificadas com `docker compose config`, `docker inspect` e `docker stats`; este último não comprova quota de CPU.

O monólito chama o simulador na mesma JVM. O chat-service utiliza RestClient e `LLM_SERVICE_URL=http://llm-service:8082` para consultar `/generate` por HTTP síncrono. A interface pública de ambas as arquiteturas é `POST /chat`, com `prompt` e `delayMs`, retornando `response` e `processingTimeMs`. A prontidão é verificada pelo runner, não pela mera dependência entre serviços no Compose.

Os Dockerfiles são multi-stage, com `maven:3.9-eclipse-temurin-21` para build e `eclipse-temurin:21-jre` para runtime. Usam `mvn dependency:go-offline -B`, `mvn clean package -DskipTests` e `java -jar app.jar`. Os checks do k6 são independentes de `-DskipTests`. Os POMs utilizam parent Spring Boot 4.1.2, Java 21, groupId `br.ufma`, versão `0.0.1-SNAPSHOT`, starter webmvc e starter webmvc-test (escopo test). Não há Actuator nem ajuste manual de heap documentado.

### JVMs

A preparação verificou a mesma distribuição e versão Java nas três imagens, sem fixação manual de `-Xms`, `-Xmx` ou flags de GC. As consultas de diagnóstico sob quotas registraram:

| Indicador | Monolith | Chat Service | LLM Service |
|---|---:|---:|---:|
| CPUs reconhecidas | 4 | 2 | 2 |
| Período CPU (µs) | 100000 | 100000 | 100000 |
| Quota CPU (µs) | 400000 | 200000 | 200000 |
| Heap máximo estimado (MiB) | 512 | 247,5 | 247,5 |

O provedor foi cgroupv2. Heaps estimados pertencem a JVMs de consulta, não são medições das aplicações ativas. Duas JVMs podem ter JIT, GC, heap e paralelismo diferentes de uma JVM, mesmo com quotas totais iguais. A distribuição integra a comparação.

## 3. Automação e monitoramento

Python, k6 e psutil executam no Windows; aplicações Java nos contêineres Linux do Docker Desktop. O gerador e o monitor compartilham o hardware físico com as aplicações.

| Script (relativo a `performance-tests/`) | Responsabilidade |
|---|---|
| `scripts/chat-load-test.js` | Geração de carga fechada, checks e exportação |
| `scripts/resource_monitor.py` | Monitoramento da carga fechada |
| `scripts/run-experiments.py` | Planejamento, execução, validação e checkpoint |
| `open-load/scripts/chat-open-load-test.js` | Geração de carga aberta e métricas |
| `open-load/scripts/open_load_resource_monitor.py` | Monitoramento da carga aberta |
| `open-load/scripts/run-open-experiments.py` | Execução individual, smoke, pilot, controlled-check e controlled |
| `open-load/scripts/run-open-batch.py` | Ordem experimental, execução em lote e checkpoint |

Os analisadores trabalham com dados locais, sem gerar novas requisições:

| Modelo | Consolidação e validação | Estatística | Gráficos |
|---|---|---|---|
| Fechado (`analysis/`) | `analyze-results.py` | `statistical_analysis.py` | `plot-closed-load.py` |
| Aberto (`open-load/analysis/`) | `analyze-open-load.py` | `statistical_analysis.py` | `plot-open-load.py` |

`open-load/analysis/analyze-pilot.py` analisa os experimentos exploratórios. Os dois módulos `statistical_analysis.py` são arquivos distintos em diretórios diferentes.

### Recursos

O monitor fechado utiliza uma thread auxiliar, relógio monotônico, `psutil.cpu_percent(interval=None)`, `psutil.virtual_memory()` e `docker stats --no-stream --no-trunc`, com timeout Docker de 8 s. Grava CSV incremental, encerra a thread antes de fechar o arquivo e registra falhas de coleta. O CSV fechado contém `timestamp_utc`, `elapsed_seconds`, `source`, `container`, `cpu_percent`, `memory_percent`, `memory_usage`, `error`.

São obrigatórios cinco ciclos completos em 10, 20, 30, 40 e 50 s (±2 s); ciclo próximo a 60 s é opcional e fica fora das estatísticas. Cada ciclo tem host e os contêineres esperados. Erros de monitoramento invalidam a fase oficial fechada. No aberto, o monitor registra também o processo k6; a análise usa observações na janela interna de 5 a 55 s.

CPU do host é normalizada; 100% na escala de CPU Docker/k6 equivale aproximadamente a uma CPU lógica. Docker Stats fornece amostragem curta, não média dos 10 s. Timestamps identificam a observação, não necessariamente o início exato da carga. Memória do contêiner não equivale ao heap Java.

## 4. Integridade e rastreabilidade

O runner fechado oferece `plan-only`, `preliminary` e `official`, com `--confirm-official` obrigatório na coleta oficial. Verifica ferramentas, solicita `docker compose down --remove-orphans`, executa `up -d --build` e consulta prontidão por POST `/chat` (prompt `Teste de inicialização`, delay 100 ms), com janela nominal de 120 s. A validação por fase inclui metadados, resumos, amostras brutas, contagens, latências, checks e recursos. Percentis brutos usam interpolação linear; throughput é confrontado com o resumo k6, não recalculado por timestamps.

O runner fechado utiliza `.experiment-runner.lock` para impedir instâncias simultâneas, checkpoint atualizado via arquivo temporário e reconciliação de execuções completas. Artefatos parciais, excedentes, duplicados ou inválidos interrompem a retomada; não são apagados automaticamente. Remover lock residual somente após confirmar que nenhuma execução está ativa.

Na carga aberta, preservar manifesto, checkpoint, metadados, configuração Compose, resumos, CSVs brutos e de recursos, registros de validação e logs. O lote exige `--confirm-open-load`. Não reconstruir imagens durante a coleta aberta. A existência de descartes não indica necessariamente falha do experimento: é uma métrica de investigação.

### Verificações exploratórias registradas

Antes da coleta fechada: 21 verificações do validador de recursos; testes integrados E04/E16; compilação, `--help`, `plan-only`; teste local do monitor revisado (cinco ciclos do host); teste de checkpoint com dados sintéticos. Esse último verificou recuperação, retomada sem duplicação e rejeição de artefatos ausentes, excedentes, inesperados e parciais, sem Docker/k6.

O E16 preliminar revisado (`E16_microservices_100ms_100vus_rep1_20261126_010230_497543`) registrou 26.410 requisições no aquecimento e 42.036 na medição, sem falhas HTTP e com checks 100%; seis ciclos completos por fase. O teste integrado precedeu a última revisão do monitor, cujo teste posterior foi apenas do host. Não confundir verificações sintéticas com recuperação real da coleta oficial.

### Conferir ambiente antes de reproduzir

```powershell
git status --short
git rev-parse HEAD
python --version
python -c "import psutil; print(psutil.__version__)"
k6 version
docker version
docker compose version
docker compose config
docker info --format 'OS={{.OSType}} Arch={{.Architecture}} CPUs={{.NCPU}} MemBytes={{.MemTotal}} Kernel={{.KernelVersion}}'
docker ps
```

Registrar commit e hashes dos scripts/Compose, versões, IDs e digests das imagens, quotas, plano, logs e horários. Consultar imagens locais com `docker image inspect`; `RepoDigests` pode estar vazio. Tags podem mudar. Não usar IDs históricos como se fossem IDs definitivos de toda a coleta.

Os registros históricos de imagens, digests de build/runtime, diagnósticos de JVM e comandos detalhados de caracterização continuam na versão anterior deste documento no histórico Git. Para identificar o ambiente oficial, consultar os logs de `results/official/logs/` (incluindo `experimental-environment-official.log`) e os `metadata.json` e `compose-config.yml` das execuções abertas. Este documento não substitui a conferência desses registros.

Durante a reprodução, manter apenas a arquitetura escolhida ativa, reduzir atividades concorrentes não essenciais, evitar suspensão, preservar proteções de segurança, conferir portas e espaço para resultados. Não executar diagnósticos simultaneamente ao k6. Capturar logs dos lotes fechados, por exemplo:

```powershell
$logs = 'performance-tests/results/official/logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss_fff'
python -u performance-tests/scripts/run-experiments.py --mode official --max-runs 10 --confirm-official 2>&1 | Tee-Object -FilePath "$logs/lote_$timestamp.log"
$LASTEXITCODE
```

Esse comando é exemplo de reprodução; não é necessário executá-lo para analisar a coleta existente. Mensagens Docker em stderr podem aparecer como `NativeCommandError` no PowerShell; conferir código de saída e validação. Nunca alterar checkpoint para simular sucesso.

## 5. Dados e organização final

```text
performance-tests/results/
  official/                       # Closed Load: 120 execuções
    logs/
    warmup/
    measurement/
    completed-runs.json
  analysis/closed-load/
    tables/
    figures/
  open-load/
    controlled/                   # Open Load: 150 execuções
    pilot/                        # 8 pilotos, fora da amostra oficial
    analysis/
      controlled/
        figures/
      pilots/
```

O Closed Load armazena cada fase como `<run_id>.csv` (resumo), `<run_id>.json` (resumo e metadados), `<run_id>_raw.csv` (amostras k6) e `<run_id>_resources.csv` (recursos). As fases compartilham o identificador com cenário, arquitetura, delay, VUs, repetição e timestamp. O plano CSV é exportado por `plan-only` em `preliminary/`; a coleta oficial regenera o plano em memória.

O Open Load utiliza uma pasta por execução, com `metadata.json`, `outcome.json`, `compose-config.yml`, logs Compose e subpastas `warmup/` e `measurement/`. Cada fase contém `summary.json`, `raw.csv`, `resources.csv`, `validation.json`, `invocation.json`, `k6-config.json` e `k6.log`. O manifesto e o checkpoint registram a coleta controlada.

Em 01/12/2026, `preliminary`, `open-load/controlled-check` e `open-load/smoke` foram movidos para `D:/Backup-TCC/resultados-preliminares/`, preservando evidências exploratórias. A estrutura `preliminary/` com `.gitkeep` foi restaurada no Git, sem restaurar os dados. Os dois analisadores foram executados com sucesso após a mudança.

Resultados originais, logs, checkpoints, CSVs, JSONs e figuras geradas devem permanecer fora do Git conforme `.gitignore`. Fazer backup independente de toda a coleta, incluindo dados brutos e configurações. Não editar os arquivos originais nem confundir um backup dos preliminares com backup dos resultados oficiais.

## 6. Limites da infraestrutura

A validação confirma consistência e integridade básica, não ausência de vieses. As quotas não são reservas exclusivas, o gerador compartilha hardware com as aplicações e as amostras de recursos não capturam todos os picos. Não foram medidos diretamente GC, heap ativo, throttling, ocupação de threads ou filas. As limitações e o tratamento estatístico estão no [planejamento experimental](experimental-design.md).
