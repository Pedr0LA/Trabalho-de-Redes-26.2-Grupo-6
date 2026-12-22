# Parte 4 — reexecução do experimento

Resolução independente da Parte 4 para Ubuntu 24.04, baseada no `ig_starter` do professor.
Use esta pasta dentro do repositório ou copie-a inteira para a VM. A topologia e os parâmetros são os do enunciado:
dois fluxos TCP Reno, gargalo de 10 Mb/s, fila drop-tail de 100 pacotes, RTT de
propagação de 40 ms e segundo fluxo iniciado 15 s após o primeiro.

## Instalação na VM (uma vez)

Se o ambiente da Parte 1 já foi preparado, confira apenas se os pacotes abaixo estão instalados.

```bash
sudo apt update
sudo apt install mininet openvswitch-switch openvswitch-testcontroller iperf3 \
  ethtool iproute2 iputils-ping git python3-numpy python3-pandas python3-matplotlib python3-scipy
sudo systemctl start openvswitch-switch
```

Se `modprobe sch_netem` falhar, instale `linux-modules-extra-$(uname -r)`.

## Executar tudo

No terminal, dentro da pasta copiada:

```bash
sudo bash run_p4.sh
```

Por padrão são feitas 3 repetições, cada uma com 150 segundos após o início do
segundo fluxo (duração total de coleta de cerca de 8 a 9 minutos). O script
coleta os dados, verifica a integridade e a sanidade das rodadas e depois gera
os gráficos e tabelas. Os módulos e o Open vSwitch são verificados no início.
Para executar na forma indicada no enunciado, `chmod +x run_p4.sh plot_all.sh`
uma vez na VM permite chamar `sudo ./run_p4.sh` e `./plot_all.sh`.

O script reaproveita repetições já coletadas e estruturalmente válidas no diretório
de dados. Uma tentativa incompleta é preservada com outro nome ao repetir o
comando. Alertas de CPU/vazão ficam registrados e pedem avaliação experimental.
Caso queira repetir o experimento do zero sem misturar com os anteriores, escolha
outro diretório. Por exemplo, para cinco novas repetições:

```bash
sudo env REPS=5 DATA_DIR=dados/p4/segunda-coleta RESULTS_DIR=resultados/segunda-coleta bash run_p4.sh
```

`DURATION` pode ser aumentado, mantendo o mínimo de 120 segundos após o segundo fluxo.
Diretórios personalizados devem ser novos caso se queira alterar a duração de rodadas já coletadas.

## Regenerar gráficos e tabelas (sem executar Mininet)

Os CSVs das três rodadas e os gráficos e tabelas dos resultados estão no
repositório. Os metadados e logs do iperf3 necessários para a validação
completa acompanham o ZIP da Parte 4 entregue no Google Classroom.
Para reproduzir a análise, extraia o ZIP e copie a pasta `dados/` para esta pasta
(`trabalho-redes-ig/parte4/`). Os scripts também podem ser executados
diretamente na pasta extraída do ZIP, que já inclui os dados. Em seguida:

```bash
bash plot_all.sh
```

Para outra coleta, use `bash plot_all.sh --data dados/p4/segunda-coleta --out resultados/segunda-coleta`.
O parâmetro opcional `--delta-ms 160` define a janela de agrupamento principal.
O programa sempre produz uma tabela de sensibilidade com 80, 120, 160 e 200 ms.

O mesmo comando também gera as comparações adicionais dos fatores de redução.
Para repetir somente essas comparações a partir das tabelas de eventos e ciclos:

```bash
python3 analise_fatores.py resultados/p4
```

## Dados brutos e resultados

```text
dados/p4/reno-n2-B100/
  rep1/ (e rep2/, rep3/ ...)
    flow1.csv, flow2.csv        # amostras TCP_INFO a cada 10 ms
    iperf_flow1.json, iperf_flow2.json
    queue.csv                   # fila e descartes a cada 50 ms
    cpu.csv                     # CPU total e por núcleo a cada segundo
    metadata.json               # configuração, versões, repetição e código
resultados/p4/
  p4-cwnd-reno-n2-B100.png       # gráfico obrigatório 4.1, repetição 1
  p4-decomp-reno-n2-B100.png     # gráfico obrigatório 4.2, repetição 1
  p4-convergence.png            # razões dos ciclos e médias por repetição
  sanidade.csv                  # CPU, vazão agregada, fila, RTT e cadência por rodada
  decomposicao.csv              # erros da identidade e soma das cwnd antes da perda
  reducoes_individuais.csv      # um episódio por fluxo, com início/fim e evidências
  eventos.csv                   # eventos agrupados e estados usados para U
  eventos_preservacao.csv       # comparação imediata e ao fim da recuperação (4.3)
  ciclos_todos.csv              # cada par de eventos, razão observada e motivo
  ciclos_motivos.csv            # contagem de aceitos e excluídos por motivo
  ciclos_resumo.csv             # média, mediana, desvio-padrão e contagem por rodada
  ciclos_ic95.csv               # média das rodadas e IC de Student (4.4)
  sensibilidade_delta.csv       # resultados com diferentes janelas de agrupamento
  fatores_eventos.csv           # fatores observados e classificação das reduções (4.3)
  fatores_preservacao.csv       # preservação de U por grupo de fatores
  fatores_ciclos.csv            # critérios adicionais e razão de cada ciclo (4.4)
  fatores_ciclos_resumo.csv     # média e contagem por repetição e critério
  fatores_ic95.csv              # comparação das médias e intervalos de confiança
```

Os outros gráficos de cwnd/decomposição têm sufixos `-rep2`, `-rep3`, etc.
O painel de RTT usa o SRTT do TCP em h1, já registrado nos CSVs. As linhas
verticais no painel de cwnd indicam início de eventos com um ou dois fluxos.
Os CSVs e gráficos estão no GitHub, e a coleta completa, incluindo os JSONs,
está no ZIP entregue no Google Classroom.
Os CSVs derivados e os gráficos podem ser gerados novamente pelo comando acima.

## Metodologia

### Coleta e sanidade

`dumbbell.py` mantém a topologia, a fila e os parâmetros do professor. O monitor
consulta a mesma estrutura `tcp_info` usada pelo `ss` via `NETLINK_SOCK_DIAG`,
com um socket persistente em cada emissor. O CSV preserva as sete colunas
obrigatórias e acrescenta `ca_state`, contadores de retransmissão, MSS e latência
da consulta. O relógio monotônico em comum evita ajustes do relógio de parede.
O kernel fornece `ssthresh` com o valor inicial grande, quando ainda indefinido.

O monitor de CPU usa as diferenças de `/proc/stat` em intervalos de um segundo
(inclusive `steal`, tempo que o hipervisor retirou da VM). O resumo computa vazão
de payload TCP por `bytes_acked` no intervalo comum aos dois fluxos. A comparação
com 10 Mb/s considera que cabeçalhos e retransmissões também consomem capacidade.
São levantados alertas se a vazão ficar fora de 90%–105% de C, houver CPU total
>=90%, algum núcleo >=95%, steal >=10%, lacunas >30 ms, fila suspeita ou RTT
de propagação discrepante. São indicadores diagnósticos, não provas isoladas de
saturação. O script não descarta uma repetição por esses alertas. Registre a decisão
sobre validade de cada rodada ao analisar os dados.

O `metadata.json` guarda `commit` quando o pacote está em um repositório,
o commit de base do clone do grupo e hashes SHA-256 dos arquivos que de fato
foram executados. Nas três rodadas entregues, a VM não continha o Git do grupo,
de modo que o campo `commit` é `desconhecida`. O commit de base é
`4f33c4d82bd55b2210f1c0884776990f8500b1aa`.
As versões originais dos dois scripts de análise e plotagem alterados após
a coleta estão em [proveniencia/](proveniencia/README.md).
Os hashes dos oito scripts originais foram conferidos com os metadados
das três rodadas.

**Correção da versão 2:** a primeira versão do monitor interpretava três campos
do `TCP_INFO` com índices incorretos. A janela aparecia como o MSS anunciado
(por exemplo, 1448), o `ssthresh` como a janela e o RTT como sua variação.
Agora os campos são lidos pelo nome, conforme o layout da estrutura do Linux,
e o monitor compara amostras estáveis com `ss -tin` no próprio namespace até
confirmar cwnd, MSS, RTT e, se definido, ssthresh. A sanidade também registra
os mínimos, máximos e número de valores distintos das janelas. A coleta da
versão antiga precisa ser refeita; rodadas sem `versao_coletor: 2` no metadata
serão rejeitadas e preservadas como tentativas anteriores pelo script de execução.

### Detecção de eventos (4.1 e 4.3)

- Uma diminuição de `ssthresh` ou queda de cwnd superior a 20% serve de sinal
  de redução, seguindo a sugestão do enunciado. A entrada nos estados CWR,
  Recovery ou Loss também identifica uma recuperação, inclusive quando o
  limiar permanece igual. A primeira amostra fora desses estados marca seu
  fim observado. Casos sem um estado de recuperação observado são sinalizados
  como `fallback`.
- Sinais durante a mesma recuperação compõem um episódio único. Loss, retransmissões
  associadas a RTO e cwnd <= 2 durante o episódio marcam um **possível** timeout.
- Para agrupar episódios, a janela principal é 160 ms (40 ms de propagação mais
  120 ms de fila cheia), começando no primeiro início observado. Cada fluxo conta
  uma vez; uma nova recuperação do mesmo fluxo começa outro evento.
- Para cada evento, são tomadas as últimas amostras brutas de cada fluxo antes
  do primeiro sinal e as primeiras a partir do último sinal. A terceira medida
  usa as primeiras amostras a partir do fim observado das recuperações. São
  rejeitadas medidas fora do período comum, cruzando o início do próximo evento
  ou distantes mais de 30 ms do instante pretendido. A comparação de U usa a
  tolerância máxima entre 5% de U antes e o piso de discretização, 1/(w1+w2)².
  A tabela de preservação separa os dois momentos e exclui possíveis timeouts.

Como a coleta é periódica, o verdadeiro instante da perda ou da mudança de estado
continua incerto dentro do intervalo entre amostras. Os horários e estados de cada
fluxo são gravados para permitir conferir casos ambíguos. O agrupamento temporal
estima a sincronização na reação do TCP, não identifica a causa física exata dos descartes.

### Decomposição e ciclos (4.2 e 4.4)

No gráfico temporal usa-se uma grade de 10 ms, com último valor observado de
cada fluxo, limitada ao tempo de atividade e a uma idade máxima de 30 ms. A
decomposição segue o enunciado: `c = 100 + 10e6*0.04/(1500*8) = 133,33` pacotes,
`mu=(1,1)`, e os erros da identidade são calculados também nos valores zero.

O cálculo de ciclos compara U imediatamente antes de dois eventos consecutivos. Para
entrar na estimativa, o primeiro deve atingir os dois fluxos (o final pode atingir
apenas um), ambos devem estar fora de slow start nos dois estados amostrados,
as recuperações não podem sobrepor as fronteiras do ciclo, não deve haver
timeout no primeiro evento e ambos os valores de U devem ser maiores que
5 vezes seu piso de discretização. Possíveis timeouts no evento final ocorrem
depois da amostra que encerra o ciclo. Casos identificados por fallback ficam
marcados, mas participam da análise quando atendem aos mesmos critérios.

**Foi retirado o filtro anterior de queda acumulada de cwnd superior a 20% durante
o crescimento aditivo.** Também não se impõe a preservação de U durante MD, a
razão próxima de 0,25 ou uma redução igual a 50% em cada janela. Todos os pares
e seus motivos ficam em `ciclos_todos.csv`; resultados divergentes são parte
do experimento. O IC 95% usa a distribuição t de Student sobre as médias das
repetições, com pelo menos três repetições com ciclos aceitos; os ciclos de uma
mesma execução não são tratados como repetições independentes.

Referências da interface de medição: [sock_diag(7)](https://man7.org/linux/man-pages/man7/sock_diag.7.html)
e [tcp_info e estados de congestionamento (Linux)](https://github.com/torvalds/linux/blob/master/include/uapi/linux/tcp.h).
Base do professor: `ig_starter`. O código desta versão foi revisado com assistência de IA.

### Comparações adicionais (4.3 e 4.4)

Em `analise_fatores.py`, os fatores de redução são calculados usando as duas
janelas antes do evento e depois do fim da recuperação. Consideramos
compatíveis com um fator comum as reduções para as quais existe um mesmo
fator que reproduz ambas as janelas com erro de até meio pacote.
Também identificamos as reduções exatas.

A análise de ciclos mantém os pares e critérios iniciais e seleciona os
subconjuntos em que as duas janelas caíram exatamente pela metade ou ficaram
a no máximo meio pacote da metade. Também verificamos os casos em que ambas
cresceram a mesma quantidade de pacotes depois da recuperação. O IC é
calculado sobre as médias das repetições que possuem ciclos selecionados,
quando há pelo menos três repetições representadas.

As comparações são complementares, realizadas após a análise inicial.
Os resultados sem esses filtros estão em `ciclos_ic95.csv` e os resultados
adicionais em `fatores_ic95.csv`.

## Licenças

O código utiliza a [licença MIT](LICENSE). Os dados das três rodadas e os
resultados derivados utilizam a licença CC BY 4.0, indicada no arquivo
`dados/LICENSE.md` do ZIP entregue no Classroom.
