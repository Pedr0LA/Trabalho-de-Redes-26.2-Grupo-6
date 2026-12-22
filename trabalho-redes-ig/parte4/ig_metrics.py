"""Metricas da geometria da informacao do AIMD e leitura dos dados do dumbbell.py.

Notacao (Secao 3 do enunciado):
    x   vetor de taxas (ou janelas, se os RTTs forem iguais) dos n fluxos
    mu  direcao "justa" (mu = 1 quando todos os RTTs sao iguais)
    c   capacidade (na Parte 4: c = BDP + B, em pacotes)

    U(x) = n log(AM(z)/GM(z)),  z = x/mu                        (injustica)
    I(x) = n (rho - log rho - 1), rho = AM(z) sum(mu) / c        (ineficiencia)
    D_IS(x || x*) = U(x) + I(x),  x* = c mu / sum(mu)            (decomposicao pitagorica)

detect_backoffs detecta episodios de recuperacao usando o estado do TCP.
"""

from __future__ import annotations

import glob
import json
import os

import numpy as np
import pandas as pd


# ----------------------------------------------------------------------------- metricas
def unfairness(x, mu) -> float:
    """U = n log(AM/GM) de z = x/mu. Zero sse x e paralelo a mu; invariante por escala."""
    z = np.asarray(x, float) / np.asarray(mu, float)
    if z.size == 2:
        # U = -log(1 - ((z1-z2)/(z1+z2))^2), estavel perto da igualdade.
        d = (z[0] - z[1]) / (z[0] + z[1])
        return float(-np.log1p(-d*d))
    return float(z.size * (np.log(z.mean()) - np.log(z).mean()))


def projected_utilization(x, mu, c: float) -> float:
    """rho = AM(x/mu) sum(mu) / c."""
    z = np.asarray(x, float) / np.asarray(mu, float)
    return float(z.mean() * np.sum(mu) / c)


def inefficiency(x, mu, c: float) -> float:
    """I = n (rho - log rho - 1)."""
    rho = projected_utilization(x, mu, c)
    return float(np.size(x) * (rho - np.log(rho) - 1.0))


def itakura_saito(x, y) -> float:
    """D_IS(x || y) = sum_r [x_r/y_r - log(x_r/y_r) - 1]."""
    r = np.asarray(x, float) / np.asarray(y, float)
    return float(np.sum(r - np.log(r) - 1.0))


def optimum(mu, c: float) -> np.ndarray:
    """x* = c mu / sum(mu)."""
    mu = np.asarray(mu, float)
    return c * mu / mu.sum()


def decompose_series(X: np.ndarray, mu, c: float) -> dict[str, np.ndarray]:
    """Aplica U, I e D_IS(x(t) || x*) a cada linha de X (T x n). Linhas com zeros viram NaN."""
    xs = optimum(mu, c)
    out = {"U": [], "I": [], "D": []}
    for x in X:
        if np.any(~np.isfinite(x)) or np.any(x <= 0):
            for k in out:
                out[k].append(np.nan)
            continue
        out["U"].append(unfairness(x, mu))
        out["I"].append(inefficiency(x, mu, c))
        out["D"].append(itakura_saito(x, xs))
    return {k: np.asarray(v) for k, v in out.items()}


# ----------------------------------------------------------------------------- dados
def load_run(run_dir: str) -> tuple[dict[str, pd.DataFrame], dict]:
    """Le flow*.csv e metadata.json de uma rodada do dumbbell.py."""
    flows = {}
    for path in sorted(glob.glob(os.path.join(run_dir, "flow*.csv")),
                       key=lambda p: int("".join(ch for ch in os.path.basename(p) if ch.isdigit()))):
        df = pd.read_csv(path)
        flows[os.path.basename(path)[:-4]] = df
    meta_path = os.path.join(run_dir, "metadata.json")
    meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
    return flows, meta


def aligned(flows: dict[str, pd.DataFrame], column: str = "cwnd_pkts",
            dt: float = 0.01, max_age: float = 0.03) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Coloca os fluxos numa grade de tempo comum (passo dt), repetindo a ultima amostra.

    Antes/depois do fluxo ou quando a amostra tem mais de max_age segundos: NaN.
    """
    names = list(flows)
    t_end = max(df["t_s"].max() for df in flows.values())
    t = np.arange(0.0, t_end, dt)
    X = np.full((t.size, len(names)), np.nan)
    for j, name in enumerate(names):
        df = flows[name].dropna(subset=[column])
        ts = df["t_s"].to_numpy()
        idx = np.searchsorted(ts, t, side="right") - 1
        ok = (idx >= 0) & (t <= ts[-1]) & (t - ts[np.maximum(idx, 0)] <= max_age)
        X[ok, j] = df[column].to_numpy(float)[idx[ok]]
    return t, X, names


def throughput_mbps(df: pd.DataFrame, t_from: float | None = None, t_to: float | None = None) -> float:
    """Vazao media (Mb/s) a partir de bytes_acked entre t_from e t_to."""
    d = df.dropna(subset=["bytes_acked"])
    if t_from is not None:
        d = d[d["t_s"] >= t_from]
    if t_to is not None:
        d = d[d["t_s"] <= t_to]
    dt = d["t_s"].iloc[-1] - d["t_s"].iloc[0]
    return float(8e-6 * (d["bytes_acked"].iloc[-1] - d["bytes_acked"].iloc[0]) / dt)


# ----------------------------------------------------------------------------- eventos de perda
RECOVERY_STATES = {'CWR', 'Recovery', 'Loss'}


def detect_backoffs(df: pd.DataFrame) -> list[dict]:
    """Episodios de um fluxo, em ordem temporal (amostras brutas).

    Uma diminuicao de ssthresh e o sinal principal sugerido no enunciado;
    uma queda de cwnd superior a 20% tambem marca uma candidata a reducao.
    Os estados CWR/Recovery/Loss capturam recuperacoes sem mudanca do limiar
    e a saida desse conjunto marca o fim observado.
    Uma recuperacao pode conter varios sinais: conte uma vez. O timestamp de
    inicio e o primeiro sinal observado, entre a amostra anterior e esta.
    """
    events = []
    active = None
    previous = None
    for row in df.itertuples(index=False):
        in_recovery = row.ca_state in RECOVERY_STATES
        old_thresh = previous.ssthresh_pkts if previous else np.nan
        thresh = row.ssthresh_pkts
        decreased = (previous is not None and np.isfinite(thresh) and thresh > 0
                     and (not np.isfinite(old_thresh) or thresh < old_thresh))
        cwnd_drop = previous is not None and row.cwnd_pkts < 0.8 * previous.cwnd_pkts
        if active is None and (decreased or cwnd_drop or in_recovery):
            signals = []
            if decreased:
                signals.append('ssthresh')
            if cwnd_drop:
                signals.append('cwnd')
            if in_recovery:
                signals.append(row.ca_state)
            active = {
                'inicio': row.t_s, 'anterior': previous.t_s if previous else np.nan,
                'fim': np.nan, 'cwnd_antes': previous.cwnd_pkts if previous else np.nan,
                'cwnd_min': row.cwnd_pkts, 'cwnd_fim': np.nan,
                'srtt_ms': previous.srtt_ms if previous else row.srtt_ms,
                'sinais': '+'.join(signals), 'estado_observado': in_recovery,
                'timeout': False, 'completo': False,
                'lacuna_max_s': 0.0,
            }
        if active is not None:
            active['cwnd_min'] = min(active['cwnd_min'], row.cwnd_pkts)
            active['timeout'] |= (row.ca_state == 'Loss' or row.rto_retransmits > 0
                                  or row.cwnd_pkts <= 2)
            if previous is not None:
                active['lacuna_max_s'] = max(active['lacuna_max_s'], row.t_s - previous.t_s)
            if not in_recovery:
                active.update(fim=row.t_s, cwnd_fim=row.cwnd_pkts, completo=True)
                events.append(active)
                active = None
        previous = row
    if active is not None:
        events.append(active)
    return events


def group_backoffs(backoffs: list[dict], delta: float) -> list[dict]:
    """Agrupa por inicio observado, em janela fixa iniciada no primeiro sinal.

    Uma segunda recuperacao do mesmo fluxo inicia outro evento global.
    A sobreposicao de recuperacoes entre eventos fica visivel na analise.
    """
    groups = []
    for item in sorted(backoffs, key=lambda e: e['inicio']):
        last = groups[-1] if groups else None
        if (last is None or item['inicio'] > last['inicio'] + delta
                or item['fluxo'] in last['fluxos']):
            last = {'inicio': item['inicio'], 'fluxos': set(), 'episodios': []}
            groups.append(last)
        last['fluxos'].add(item['fluxo'])
        last['episodios'].append(item)
    for g in groups:
        es = g['episodios']
        g['ultimo_sinal'] = max(e['inicio'] for e in es)
        g['fim'] = max(e['fim'] for e in es) if all(e['completo'] for e in es) else np.nan
        g['timeout'] = any(e['timeout'] for e in es)
        g['fallback'] = any(not e['estado_observado'] for e in es)
        g['lacuna_max_s'] = max(e['lacuna_max_s'] for e in es)
    return groups


