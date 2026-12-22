#!/usr/bin/env python3
import csv
""" Feito para a Parte 2 do trabalho 
    Le o log da fila para retornar a utilizacao do sistema (razao entre momentos que a fila esteve ocupada sobre o total)
    Le o log da janela para retornar o Pico e o Vale, contando apenas a partir dos 20 segundos para nao considerar o slow start
    Para trocar o cenario basta trocar a variavel RODADA
"""
RODADA = "q5"

# Janela de congestionamento (Pico e Vale)
with open(f"dados/p2/{RODADA}/flow1.csv", newline="") as f:
    rows_cwnd = list(csv.DictReader(f, skipinitialspace=True))

cwnd_estavel = [float(r["cwnd_pkts"]) for r in rows_cwnd[len(rows_cwnd) // 10 :]]
pico = max(cwnd_estavel)
vale = min(cwnd_estavel)

print(f"Pico = {pico:.1f}, Vale = {vale:.1f}")


# Ocupacao da fila
with open(f"dados/p2/{RODADA}/queue.csv", newline="") as f:
    rows_q = list(csv.DictReader(f, skipinitialspace=True))

q_total = [float(r["backlog_pkts"]) for r in rows_q]
ocupacao = (sum(1 for p in q_total if p > 0) / len(q_total)) * 100
media_q = sum(q_total) / len(q_total)

print(f"Ocupacao= {ocupacao:.2f}%, Fila media = {media_q:.2f} pacotes")
