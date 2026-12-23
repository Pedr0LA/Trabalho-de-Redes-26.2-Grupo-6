# Trabalho de Redes 2026.2 — Grupo 6

Bufferbloat, controle de congestionamento e a geometria da informação do AIMD.

Este repositório contém o código base fornecido (`ig_starter`, de
<https://github.com/danielsadoc/trabalho-redes-ig>) e os nossos scripts, dados e gráficos.
Este README explica como montar o ambiente (parte 1) e como reproduzir as Partes 2, 4 e 5

## Ambiente garantido

- Ubuntu 24.04

## 1. Setup inicial

### 1.1 Instalar os pacotes

```bash
sudo apt-get update
sudo apt install mininet openvswitch-switch openvswitch-testcontroller iperf iperf3 \
     ethtool git python3-numpy python3-pandas python3-matplotlib
```

Se aparecer a pergunta "Start Iperf3 as a daemon automatically?", responda **No**.

### 1.2 Carregar os módulos do kernel e ajustar o TCP

```bash
sudo modprobe -a openvswitch sch_netem sch_htb
sudo systemctl enable --now openvswitch-switch
sudo sysctl -w net.ipv4.tcp_no_metrics_save=1
```

### 1.3 Testar o Mininet

```bash
sudo mn --test pingall
```

O esperado é `0% dropped`. Se o Mininet travar ou for interrompido, rode `sudo mn -c`.

### 1.4 Clonar este repositório

```bash
cd ~
git clone https://github.com/Pedr0LA/Trabalho-de-Redes-26.2-Grupo-6
cd Trabalho-de-Redes-26.2-Grupo-6/trabalho-redes-ig/ig_starter
```

## 2. Parte 2: Bufferbloat e o dente de serra do Reno

Um único fluxo TCP Reno com um gargalo de 1.5 Mb/s, rodando em dois cenários
com buffers differentes, um com 100 pacotes e o outro com 20, a princípio.

Os dados obtidos nessa parte estão no diretório `trabalho-redes-ig/ig_starter/dados/p2`, 
no arquivo ZIP com todos os arquivos.

Para rodar o primeiro caso basta, no diretório raíz, executar os comandos:

```bash
cd trabalho-redes-ig/ig_starter
sudo python3 dumbbell.py --n 1 --cc reno --rtt-ms 20 --bw 1.5 --buffer 100 --duration 200 --qmon --ping --out dados/p2/q100 
```

Em seguida, para obter a imagem, em png, do gráfico junto da média e 
desvio padrão do RTT, utiliza-se o comando:

```bash
python3 plot_cwnd.py dados/p2/q100 -o p2-q100.png
```

Para obter os mesmos resultados porém com o buffer de tamanho 20, os comandos são:

```bash
cd trabalho-redes-ig/ig_starter
sudo python3 dumbbell.py --n 1 --cc reno --rtt-ms 20 --bw 1.5 --buffer 20 --duration 200 --qmon --ping --out dados/p2/q20
python3 plot_cwnd.py dados/p2/q20 -o p2-q20.png 
```

Também foram feitos duas rodadas adicionais com buffers de tamanho 5 e 3, utilizando os 
mesmos comandos mas trocando a flag `--buffer` para o valor correspondente (5 ou 3) e 
trocando a flag `--out` para o diretório correto (`dados/p2/q3`, por exemplo). 
Também é necessário trocar os parâmetros do `plot_cwnd.py` para `dados/p2/q3 -o p2-q3.png` (ou `q5` para o outro caso).

Por fim, o script `analise.py` retorna 4 métricas: *Pico, Vale, Ocupacao* e *Fila media*. 
Ele funciona coletando os dados de um experimento específico, determinado pela variável `RODADA` presente no código. 
Ela deve ser alterada manualmente no código para analisar diferentes experimentos. 

Por exemplo, se quisermos a análise do experimento com buffer de 100 pacotes 
a única alteração que deve ser feita no código é alterar o valor da variável:

```bash
RODADA = "q100"
```


## 3. Parte 4: Medindo a decomposição pitagórica

Dois fluxos TCP Reno compartilham um gargalo de 10 Mb/s, com buffer de
100 pacotes, RTT de 40 ms e início escalonado de 15 s. São três repetições
de 150 s após o início do segundo fluxo.

Na raiz do repositório, instale as dependências adicionais e execute:

    sudo apt install python3-scipy iproute2 iputils-ping
    cd trabalho-redes-ig/parte4
    sudo ./run_p4.sh

Os CSVs das três repetições e os gráficos estão nas pastas
[dados/p4](trabalho-redes-ig/parte4/dados/p4/) e
[resultados/p4](trabalho-redes-ig/parte4/resultados/p4/).
Os metadados e logs do iperf3 acompanham o ZIP entregue no Google Classroom.
Para reproduzir todos os gráficos e tabelas, copie a pasta dados/ desse ZIP
para trabalho-redes-ig/parte4/ e execute, dentro da Parte 4:

    ./plot_all.sh

Consulte o [README da Parte 4](trabalho-redes-ig/parte4/README.md) para as
instruções completas, critérios de análise e como executar novas rodadas.

## 4. Parte 5: Leis de escala janela x perda

Um único fluxo TCP Reno passa por um gargalo de 50 Mb/s, com buffer de 2000 pacotes e
RTT de propagação de 100 ms. Uma perda aleatória e independente por pacote é aplicada no
switch. Medimos a janela média para quatro valores de `p` e estimamos o expoente α a partir
da inclinação da reta no gráfico log-log (inclinação = −1/α; teoria para o Reno: α = 2).

### 4.1 Arquivos

| Arquivo | Função |
|---|---|
| `ig_starter/run_p5.sh` | Roda as 12 rodadas (4 valores de p × 3 repetições × 200 s) |
| `ig_starter/plot_p5.py` | Lê os dados, ajusta a reta e gera o gráfico |
| `ig_starter/dados/p5/` | Dados brutos: um CSV de `cwnd` e um `metadata.json` por rodada |
| `ig_starter/p5-rodadas.csv` | Resumo por rodada: janela média, eventos de perda, vazão |
| `ig_starter/p5-scaling.png` | Gráfico final (log-log, com barras de erro) |

### 4.2 Rodar os experimentos

Dentro de `ig_starter`:

```bash
chmod +x run_p5.sh
sudo ./run_p5.sh
```

São 12 rodadas de 200 s, cerca de **40 minutos**. Deixe o PC ligado e sem suspender.

Valores de `p` testados (o `--loss` do `dumbbell.py` é em porcentagem):

| p | `--loss` | Pasta |
|---|---|---|
| 2 × 10⁻⁴ | 0.02 | `dados/p5/reno-p0.02/rep1..3` |
| 10⁻³ | 0.1 | `dados/p5/reno-p0.1/rep1..3` |
| 5 × 10⁻³ | 0.5 | `dados/p5/reno-p0.5/rep1..3` |
| 2 × 10⁻² | 2 | `dados/p5/reno-p2/rep1..3` |

### 4.3 Gerar o gráfico e as tabelas

Sem rodar o Mininet de novo, a partir dos dados brutos:

```bash
python3 plot_p5.py
```

O script imprime a inclinação e o α̂ com IC de 95% e grava `p5-scaling.png` e
`p5-rodadas.csv`.

## 4.4. Verificação de sanidade da CPU

O Mininet só é fiel enquanto a CPU não é o gargalo. Para conferir, rode uma rodada
adicional e meça a CPU em outro terminal:

```bash
sudo apt install sysstat
```

Terminal 1:

```bash
sudo mn -c
sudo python3 dumbbell.py --n 1 --cc reno --rtt-ms 100 --bw 50 --buffer 2000 \
     --loss 0.02 --duration 200 --out dados/cpu-check
```

Terminal 2:

```bash
mpstat -P ALL 5 36 | tee cpu-p5.txt
```

Observe a coluna `%idle` dos núcleos individuais. Na nossa medição (`cpu-p5.txt`), todos
os núcleos ficaram com pelo menos 83% de tempo ocioso.

## 5. Licença

- Código do grupo: MIT (ver `LICENSE`)
