#!/usr/bin/env python3
"""Grafico da cwnd de cada fluxo de uma rodada do dumbbell.py, mais a fila do gargalo
(se a rodada usou --qmon) e o RTT, um painel para cada. Usa o ping quando
disponivel; caso contrario, usa o RTT suavizado do TCP do primeiro fluxo.

    python3 plot_cwnd.py dados/p4/reno-n2-B100/rep1 -o p4-cwnd-reno-n2-B100.png
    python3 plot_cwnd.py dados/p2/q100 -o p2-q100.png      # Parte 2: cwnd, fila e RTT
"""

import argparse
import os
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from ig_metrics import load_run  # noqa: E402

PING_RE = re.compile(r"^\[(\d+\.\d+)\].*time=([\d.]+) ms")


def load_ping(path: str, t0: float) -> pd.DataFrame:
    """Le a saida de `ping -D` e devolve t_s (desde t0) e rtt_ms."""
    rows = []
    with open(path) as fh:
        for line in fh:
            m = PING_RE.match(line)
            if m:
                rows.append((float(m.group(1)) - t0, float(m.group(2))))
    return pd.DataFrame(rows, columns=["t_s", "rtt_ms"])


def plot_cwnd(run_dir, output, events=None) -> None:
    flows, meta = load_run(run_dir)
    qpath = os.path.join(run_dir, "queue.csv")
    ppath = os.path.join(run_dir, "ping.txt")
    has_q = os.path.exists(qpath)
    has_p = os.path.exists(ppath) and "inicio_epoch" in meta
    has_srtt = not has_p and "flow1" in flows and "srtt_ms" in flows["flow1"]
    npan = 1 + has_q + (has_p or has_srtt)
    fig, axes = plt.subplots(npan, 1, figsize=(11, 2.2 + 2.0 * npan), sharex=True, squeeze=False)
    ax = axes[0, 0]
    ccs = meta.get("cc_por_fluxo", [])
    rtts = meta.get("rtt_prop_ms_por_fluxo", [])
    for k, (name, df) in enumerate(flows.items()):
        label = name
        if k < len(ccs) and k < len(rtts):
            label += f" ({ccs[k]}, {rtts[k]:g} ms)"
        ax.plot(df["t_s"], df["cwnd_pkts"], lw=0.9, label=label)
    if events is not None:
        for n, color in [(1, "0.55"), (2, "tab:green")]:
            times = events.loc[events["n_fluxos"] == n, "inicio_s"]
            for instant in times:
                ax.axvline(instant, color=color, alpha=0.4, lw=0.8, zorder=0)
            if len(times):
                ax.plot([], [], color=color, alpha=0.6, lw=1,
                        label=f"Evento com {n} fluxo{'s' if n > 1 else ''}")
    ax.set_ylabel("cwnd (pacotes)")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)
    k = 1
    if has_q:
        q = pd.read_csv(qpath)
        axes[k, 0].plot(q["t_s"], q["backlog_pkts"], color="0.3", lw=0.8)
        axes[k, 0].set_ylabel("fila (pacotes)")
        axes[k, 0].grid(alpha=0.3)
        k += 1
    if has_p:
        pg = load_ping(ppath, float(meta["inicio_epoch"]))
        axes[k, 0].plot(pg["t_s"], pg["rtt_ms"], color="tab:red", lw=0.8)
        axes[k, 0].set_ylabel("RTT do ping (ms)")
        axes[k, 0].grid(alpha=0.3)
        if len(pg):
            print(f"RTT do ping: media {pg['rtt_ms'].mean():.1f} ms, "
                  f"desvio {pg['rtt_ms'].std():.1f} ms ({len(pg)} amostras)")
    elif has_srtt:
        df = flows["flow1"]
        axes[k, 0].plot(df["t_s"], df["srtt_ms"], color="tab:red", lw=0.8)
        axes[k, 0].set_ylabel("RTT TCP de h1 (ms)")
        axes[k, 0].grid(alpha=0.3)
    axes[-1, 0].set_xlabel("tempo (s)")
    a = meta.get("args", {})
    if a:
        fig.suptitle(f"C={a.get('bw')} Mb/s, B={a.get('buffer')} pacotes"
                     + (f", {a.get('qdisc')}" if a.get("qdisc", "pfifo") != "pfifo" else "")
                     + (", RED" if a.get("red") and not a.get("qdisc") else "")
                     + (", ECN" if a.get("ecn") else "")
                     + (f", perda={a.get('loss')}%" if a.get("loss") else "")
                     + (f", repetição {meta['repeticao']}" if "repeticao" in meta else ""), fontsize=10)
    fig.tight_layout()
    fig.savefig(output, dpi=150)
    plt.close(fig)
    print(f"gravado {output}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("-o", "--output", default="cwnd.png")
    ap.add_argument("--events", help="CSV de eventos da Parte 4, opcional")
    args = ap.parse_args()
    events = None
    if args.events:
        _, meta = load_run(args.run_dir)
        events = pd.read_csv(args.events)
        events = events[events["rep"] == meta["repeticao"]]
    plot_cwnd(args.run_dir, args.output, events)


if __name__ == "__main__":
    main()
