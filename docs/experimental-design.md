# Planejamento experimental

## 1. Objetivo e hipóteses

Comparar a latência HTTP das arquiteturas monolítica e de microsserviços sob diferentes atrasos do LLM simulado e condições de carga. A carga aberta complementa a carga fechada; os resultados dos dois modelos são analisados separadamente.

**Questão de pesquisa:** como a latência difere entre as arquiteturas sob diferentes tempos de processamento simulado e níveis de concorrência ou demanda?

- **H1:** microsserviços tendem a apresentar maior latência média sob condições equivalentes.
- **H2:** o acréscimo relativo de latência tende a diminuir com o aumento do tempo de processamento simulado.
- **H3:** a diferença de latência varia com o nível de carga.

A métrica principal é a latência HTTP média da medição. A arquitetura é comparada como um todo; não se isola causalmente a comunicação HTTP. O simulador espera com `Thread.sleep(delayMs)` e retorna `Resposta simulada para: ` seguida do prompt, sem inferência real, tokenização ou streaming.

## 2. Delineamento e matriz

| Fator | Carga fechada | Carga aberta |
|---|---|---|
| Arquitetura | Monolítica e microsserviços | Monolítica e microsserviços |
| Delay | 100, 500, 2000 ms | 100, 500, 2000 ms |
| Carga | 1, 10, 50, 100 VUs | 5 taxas por delay |
| Cenários | 2 × 3 × 4 = 24 | 2 × 3 × 5 = 30 |
| Repetições | 5 | 5 |
| Execuções oficiais | 120 | 150 |

Na carga fechada, cada VU envia requisições sequenciais sem pausa adicional. A taxa de chegada depende da duração das iterações. Os cenários E01–E12 correspondem ao monólito e E13–E24 aos microsserviços; dentro de cada arquitetura, a ordem dos delays é 100, 500 e 2000 ms, com VUs 1, 10, 50 e 100 por delay.

Na carga aberta, o executor `constant-arrival-rate` do k6 programa iterações independentemente da duração da resposta, com unidade de tempo de 1 s e limite de 400 VUs (pré-alocados e máximos).

| Delay (ms) | Taxas programadas (req/s) |
|---:|---|
| 100 | 100, 500, 1000, 1500, 2000 |
| 500 | 20, 100, 200, 300, 400 |
| 2000 | 5, 25, 50, 75, 100 |

Essas taxas correspondem a concorrências nominais de 10, 50, 100, 150 e 200, calculadas por taxa × delay em segundos. Não equivalem a concorrência real medida, pois não incluem custos adicionais.

Cada modelo possui cinco blocos completos de repetição, com a ordem dos cenários randomizada (semente 42). A unidade experimental é uma execução, não cada requisição. O plano fechado usa `random.Random(42)` e embaralhamentos sucessivos; o aberto preserva a ordem no manifesto. Não se agregam indiscriminadamente as 270 execuções.

## 3. Procedimento e controles

| Parâmetro | Valor |
|---|---|
| Aquecimento | 60 s, com a mesma carga da medição |
| Medição | 60 s |
| Cooldown | 10 s após encerramento dos serviços |
| Graceful stop | 30 s |
| Interface | POST `/chat`, JSON com `prompt` e `delayMs` |
| Quota total por arquitetura | 4 CPUs e 2 GiB |
| JVM | Padrão, sem ajuste manual de heap |
| Monitoramento | A cada 10 s |

Na carga aberta, o timeout HTTP é 60 s. O procedimento de cada execução é:

1. Encerrar serviços anteriores, iniciar a arquitetura selecionada e verificar prontidão.
2. Executar aquecimento com k6 e monitoramento; exportar e validar a fase.
3. Executar medição com novo processo k6, mantendo as aplicações ativas.
4. Exportar e validar os resultados, encerrar serviços, aguardar cooldown e registrar a execução no checkpoint quando concluída.

A carga fechada solicita build das imagens a cada execução; a aberta utiliza imagens locais sem rebuild ou atualização. Inicialização e build não integram as métricas HTTP. Os processos k6 são separados e existe intervalo variável entre fases; não se trata de carga contínua por 120 s. A finalização de iterações pode ultrapassar a janela nominal.

Padronizam-se hardware, código, versões, quotas, interface, simulador, duração e checks. As arquiteturas não executam simultaneamente. O ambiente e o monitoramento estão descritos em [experimental-environment.md](experimental-environment.md).

## 4. Evidências exploratórias e escolhas

Os testes exploratórios não integram a amostra oficial.

### Carga fechada

- **Aquecimento:** testes de 120 s em E01, E04, E13 e E16 (100 ms), com análise em janelas de 30 s. E16 recebeu teste adicional de 240 s; a latência reduziu-se durante cerca dos primeiros 60 s. Adotou-se aquecimento de 60 s, sem assumir estabilidade garantida.
- **Exportação bruta:** E16, três execuções de 120 s sem exportação (A) e três com exportação (B), sequência A1, B1, B2, A2, A3, B3. As diferenças médias observadas foram inferiores a 1% em magnitude.
- **Monitoramento:** E16, duas execuções por grupo, sem monitoramento (A) e com coletas de 10 s (B), sequência A1, B1, B2, A2. Não se observou degradação nas condições testadas.

| Métrica | Exportação A | Exportação B | Variação | Monitor A | Monitor B | Variação |
|---|---:|---:|---:|---:|---:|---:|
| Média (ms) | 127,0944 | 128,1825 | +0,8562% | 108,52 | 108,00 | −0,48% |
| P95 (ms) | 203,5239 | 204,1397 | +0,3026% | 135,30 | 131,83 | −2,57% |
| P99 (ms) | 305,2897 | 305,7065 | +0,1365% | 174,13 | 165,72 | −4,83% |
| Vazão (req/s) | 785,4081 | 778,6907 | −0,8553% | 919,09 | 923,46 | +0,48% |

Todos esses testes A/B apresentaram zero falhas HTTP e 100% de checks aprovados. São evidências descritivas de um único cenário, não provas de equivalência ou ausência de sobrecarga.

### Carga aberta

Foram realizados dois smoke tests, oito pilotos e dois controlled-checks. Os pilotos avaliaram níveis iniciais de demanda e o limite de VUs. Adotaram-se 400 VUs para a comparação controlada. Os controlled-checks avaliaram ambas as arquiteturas em 100 ms e 2000 req/s. Seis pilotos ampliados foram dispensados para limitar o custo experimental; os patamares mais altos foram mantidos na matriz definitiva para observar degradação. O limite de VUs é parte das condições do experimento e não garante geração de toda a demanda.

## 5. Métricas

| Métrica | Interpretação |
|---|---|
| `http_req_duration` | Tempo de envio, espera e recebimento HTTP; exclui DNS, conexão e bloqueio anterior ao envio |
| Média, P50, P95, P99 | Resumos de latência por execução; P95/P99 evidenciam a cauda |
| Throughput (fechado) | Taxa de `http_reqs` do resumo k6, incluindo falhas |
| Falhas HTTP e checks | Indicadores de sucesso HTTP e verificações funcionais |
| Válidas (aberto) | Requisições que atendem aos critérios funcionais |
| Descartes (aberto) | Iterações programadas que não puderam ser iniciadas |
| CPU e memória | Consumo amostrado de host e contêineres; k6 também monitorado na carga aberta |

Os três checks são HTTP 200, resposta textual esperada e `processingTimeMs` finito e maior ou igual ao delay. A proporção de checks aprovados não é necessariamente a proporção de requisições integralmente válidas.

Na carga aberta, diferenciar:

- demanda nominal: taxa programada × 60 s;
- atendimento nominal: válidas / demanda nominal × 100%;
- taxa válida nominal: válidas / 60 s;
- taxa efetiva de válidas: válidas / duração efetiva informada pelo k6;
- proporção de descartes: informar o denominador da tabela utilizada.

A latência HTTP é observada nas requisições efetivamente registradas, inclusive falhas; descartes não possuem latência HTTP observável. Interpretar latência, demanda atendida, descartes e falhas em conjunto. Pequenas divergências entre demanda nominal e iterações iniciadas mais descartadas podem ocorrer na fronteira da agenda.

## 6. Análise estatística

A fase de medição é a base da análise principal; o aquecimento é diagnóstico. Para cada cenário, resumir as cinco execuções por estatísticas descritivas (média, mediana, desvio-padrão amostral e, quando adequado, coeficiente de variação). A média dos P95/P99 de execuções não é o percentil de todas as requisições agrupadas.

Comparar as arquiteturas dentro do mesmo delay, nível de carga e bloco de repetição. Para a repetição i:

- Diferença absoluta: `d_i = L_micro,i − L_mono,i` (ms).
- Diferença relativa: `r_i = 100 × d_i / L_mono,i` (%).
- IC nominal de 95% da média das diferenças: `média(d) ± t(0,975; n−1) × s(d)/√n`.

O mesmo raciocínio de intervalo aplica-se a contrastes entre condições por bloco. Com cinco pares, t crítico é aproximadamente 2,776. Se a referência for zero, a diferença relativa não é definida. Não imputar observações ausentes. Com menos de dois pares, não calcular desvio-padrão amostral ou IC; reportar a quantidade de pares e as perdas.

| Hipótese | Carga fechada | Carga aberta |
|---|---|---|
| H1 | 12 comparações de latência média pareada | 15 comparações de latência média pareada |
| H2 | Contrastes do overhead relativo entre delays com VUs fixos (100–500, 500–2000 e 100–2000 ms) | Contrastes entre delays adjacentes com nível nominal equivalente |
| H3 | Diferenças absolutas por VU, tendo 1 VU como referência; diferenças relativas como complemento | Contrastes do overhead relativo entre níveis nominais adjacentes |

H2 na carga aberta exige cautela: taxas de chegada variam com o delay. H3 não pressupõe monotonicidade. Contrastes são calculados primeiro dentro dos blocos comuns, depois resumidos. ICs são exploratórios, sem ajuste para múltiplas comparações; cinco repetições limitam precisão e verificação de pressupostos. Não interpretar ausência de evidência de diferença como equivalência.

### Recursos e sensibilidade

Na carga fechada, utilizar as cinco coletas internas de 10 a 50 s (±2 s). Na aberta, usar janela de 5 a 55 s, conforme timestamps. Excluir amostras próximas ao encerramento das estatísticas internas, preservando os registros originais. CPU do host é percentual da capacidade total; aproximadamente 100% na escala Docker/k6 corresponde a uma CPU lógica. Memória absoluta em MiB. Somar recursos dos contêineres da arquitetura em ciclos correspondentes para agregação, sem somar host aos contêineres ou percentuais de memória individuais. Máximos amostrados não são picos contínuos.

A análise fechada inclui sensibilidade ao incidente de suspensão do computador, mantendo a amostra principal e comparando resultados sob exclusão das medições identificadas como posteriores à retomada. Os arquivos `sensitivity-*.csv` registram a avaliação. Não se excluem automaticamente valores extremos, descartes ou desempenho desfavorável.

O planejamento original previa também análise temporal detalhada do aquecimento em janelas de 10 s. Essa análise não é identificada como uma das tabelas definitivas geradas; os dados brutos permanecem disponíveis para investigação complementar, se necessária.

## 7. Validação e estado da coleta

Falhas operacionais ou de integridade interrompem a coleta para investigação. Preservar tentativas e registrar motivo de eventual reexecução, sem manipular checkpoint. Falhas HTTP e checks falhos na medição, ou descartes na carga aberta, não são motivos automáticos para exclusão. No fechado, a medição exige aquecimento válido, 0% de falhas HTTP e 100% de checks aprovados.

Até 01/12/2026:

| Verificação | Fechado | Aberto |
|---|---:|---:|
| Execuções oficiais | 120 | 150 |
| Fases | 240 | 300 |
| Tabelas finais | 12 | 10 |
| Gráficos (PNG e SVG) | 7 | 8 |

A análise fechada conferiu checkpoint, resumos CSV/JSON e 240 arquivos de recursos (1200 ciclos internos). As 12 tabelas da versão enxuta foram comparadas por hash com as anteriores e coincidiram. O runner original valida os arquivos brutos durante a coleta; a última execução do analisador enxuto não realizou nova varredura integral dos CSVs brutos fechados. Na aberta, a análise com `--verify-raw` verificou 300/300 fases e registrou 3.365.944 requisições válidas e 459.140 iterações descartadas na medição. As análises foram executadas novamente com sucesso após o arquivamento dos preliminares.

Os tempos nominais de coleta, sem custos operacionais, são 4 h 20 min (fechado) e 5 h 25 min (aberto). Não são durações efetivamente medidas.

## 8. Limitações

- Uma implementação por arquitetura, um ambiente e quotas fixas; não representa todo sistema monolítico ou distribuído.
- Espera bloqueante simula atraso, não computação de um LLM real; não há inferência, streaming ou escalabilidade horizontal.
- Uma JVM versus duas, quotas por serviço diferentes e compartilhamento físico com o gerador e o host.
- Aquecimento sem garantia de estado estacionário; amostragem limitada de recursos e ausência de instrumentação direta de GC, throttling e filas.
- P99 é impreciso com poucas observações (aproximadamente 30 requisições em 1 VU/2000 ms fechado e 300 em 5 req/s aberto, por fase).
- Na carga aberta, o limite de 400 VUs pode restringir a carga realmente enviada; não se estima capacidade máxima universal. CPU próxima da quota indica possível gargalo, não prova causal.
- Cinco repetições e comparações exploratórias; generalização limitada ao ambiente e cenários avaliados.

Os resultados numéricos completos permanecem nas tabelas e figuras geradas. A discussão científica será desenvolvida na monografia.
