#!/usr/bin/env python3
import glob, os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

NOMES = ["0.02", "0.1", "0.5", "2"] # nomes das pastas
PS = [2e-4, 1e-3, 5e-3, 2e-2] # valores respectivos

def ler(pasta):
    for arq in glob.glob(os.path.join(pasta, "*.csv")):
        df = pd.read_csv(arq)
        if {"t_s", "cwnd_pkts", "ssthresh_pkts", "bytes_acked"} <= set(df.columns):
            return df
    return None

linhas = []
for p, nome in zip(PS, NOMES):
    for pasta in sorted(glob.glob(f"dados/p5/reno-p{nome}/rep*")):
        df = ler(pasta)
        if df is None:
            raise SystemExit(f"Rodada do {nome} deu erro, verificar run_p5.sh")
        df = df[df.t_s - df.t_s.min() >= 20.0]
        if len(df) < 2:
            print("aviso: rodada curta demais:", pasta)
            continue
        ss = df.ssthresh_pkts.dropna()
        linhas.append(dict(
            p=p, rep=os.path.basename(pasta),
            w=df.cwnd_pkts.mean(),
            perdas=int((ss.diff().fillna(0) != 0).sum()),
            mbps=8e-6 * (df.bytes_acked.iloc[-1] - df.bytes_acked.iloc[0]) / (df.t_s.iloc[-1] - df.t_s.iloc[0])))

r = pd.DataFrame(linhas)
r.to_csv("p5-rodadas.csv", index=False)

g = r.groupby("p").w.agg(["mean", "std", "count"])
ic = np.array([4.303 * s / np.sqrt(n) if n > 1 else 0 for s, n in zip(g["std"], g["count"])]) 
# t-student95 de gl = 2 é 4.303

x, y = np.log(r.p), np.log(r.w)
(a, b), cov = np.polyfit(x, y, 1, cov=True)
d = 2.228 * np.sqrt(cov[0, 0])
# t-student95 de gl = 10 é 2.228
alpha = -1 / a
lim = sorted([-1 / (a - d), -1 / (a + d)])
print(f"\ninclinacao = {a:.3f} +- {d:.3f} (teoria: -0.5 da secao 3.4)")
print(f"alpha = {alpha:.2f}, IC95% [{lim[0]:.2f}, {lim[1]:.2f}] (teoria: 2 da secao 3.4)")

xx = np.logspace(np.log10(min(PS)), np.log10(max(PS)), 100)
fig, ax = plt.subplots(figsize=(8, 4.8))

ax.plot(xx, 1.22 / np.sqrt(xx), color="gray", linestyle=":", linewidth=2,
        label=r"teoria (Mathis): $1{,}22/\sqrt{p}$")
ax.plot(xx, np.exp(b) * xx**a, color="darkgreen", linewidth=1.5,
        label=rf"reta ajustada ($\hat\alpha$ = {alpha:.2f})")
ax.errorbar(g.index, g["mean"], yerr=ic, fmt="D", color="crimson",
            capsize=6, label="medições (média e IC 95%)")

ax.set_xscale("log")
ax.set_yscale("log")
ax.set_xticks(PS, ["0,02%", "0,1%", "0,5%", "2%"])
ax.set_yticks([10, 20, 40, 80], ["10", "20", "40", "80"])
ax.minorticks_off()

ax.set_title("TCP Reno: janela média × taxa de perda")
ax.set_xlabel("perda de pacotes (p)")
ax.set_ylabel("cwnd média (pacotes)")
ax.grid(linestyle="--", alpha=0.4)
ax.legend(frameon=False)

fig.tight_layout()
fig.savefig("p5-scaling.png", dpi=150)