#!/usr/bin/env python3
"""Parte 4: sanidade, decomposicao, eventos e razoes de ciclo a partir dos CSVs."""

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import t as student_t
from cwnd_monitor import COLLECTOR_SCHEMA

from ig_metrics import (RECOVERY_STATES, aligned, decompose_series, detect_backoffs,
                        group_backoffs, load_run, unfairness)

MU = np.ones(2)
DT = 0.01
MAX_AGE = 0.03  # um ponto nao representa a janela se a ultima amostra e antiga
NOISE_FACTOR = 5
TOLERANCE = 0.05


def validate_run(path):
    flows, meta = load_run(str(path))
    if meta.get('versao_coletor') != COLLECTOR_SCHEMA:
        raise ValueError(f'{path}: dados de coletor antigo; necessaria nova coleta')
    args = meta['args']
    if (args['n'], args['cc'], float(args['bw']), args['buffer'], args['qdisc']) != (2, 'reno', 10.0, 100, 'pfifo'):
        raise ValueError(f'{path}: configuracao diferente da Parte 4 obrigatoria')
    if (meta['rtt_prop_ms_por_fluxo'] != [40.0, 40.0] or args['stagger'] != 15
            or args['duration'] < 120 or args['interval'] != DT
            or args['ecn'] or args['loss'] != 0):
        raise ValueError(f'{path}: tempos, RTT, ECN ou perdas incorretos')
    if list(flows) != ['flow1', 'flow2']:
        raise ValueError(f'{path}: esperados dois arquivos de fluxo')
    for key in ('iperf_exit_codes', 'monitor_exit_codes'):
        if meta[key] != [0, 0]:
            raise ValueError(f'{path}: erro em {key}: {meta[key]}')
    required = ['t_s', 'flow_id', 'cwnd_pkts', 'ssthresh_pkts', 'srtt_ms', 'bytes_acked',
                'ca_state', 'total_retrans', 'rto_retransmits', 'query_ms', 'snd_mss']
    for name, df in flows.items():
        if len(df) < 2 or df[required].isna().any().any():
            raise ValueError(f'{path}: dados vazios ou incompletos em {name}')
        numeric = df[required].drop(columns='ca_state').to_numpy(float)
        if not np.isfinite(numeric).all() or (df['cwnd_pkts'] <= 0).any():
            raise ValueError(f'{path}: dados invalidos em {name}')
        if (df['cwnd_pkts'] == df['snd_mss']).all():
            raise ValueError(f'{path}: cwnd igual ao MSS em todas as amostras de {name}; erro de coleta')
        if (np.diff(df['t_s']) <= 0).any() or (np.diff(df['bytes_acked']) < 0).any():
            raise ValueError(f'{path}: tempos ou contador invalidos em {name}')
        if set(df['cc']) != {'reno'} or set(df['flow_id']) != {meta['flow_id_por_fluxo'][name]}:
            raise ValueError(f'{path}: algoritmo ou socket incorreto em {name}')
        if not set(df['ca_state']) <= {'Open', 'Disorder'} | RECOVERY_STATES:
            raise ValueError(f'{path}: estado TCP desconhecido em {name}')
        with (path / f'iperf_{name}.json').open() as fh:
            iperf = json.load(fh)
        if 'error' in iperf or 'sum_received' not in iperf.get('end', {}):
            raise ValueError(f'{path}: iperf incompleto ou erro em {name}')
    start = max(df['t_s'].iloc[0] for df in flows.values())
    end = min(df['t_s'].iloc[-1] for df in flows.values())
    if end - start < args['duration'] - 2:
        raise ValueError(f'{path}: apenas {end-start:.2f} s em comum')
    cpu = pd.read_csv(path / 'cpu.csv')
    queue = pd.read_csv(path / 'queue.csv')
    if cpu.empty or queue.empty:
        raise ValueError(f'{path}: faltam medicoes de CPU ou fila')

    # Bytes TCP confirmados, avaliados no mesmo intervalo para ambos os fluxos.
    check = {'rep': meta['repeticao'], 'inicio_comum_s': start, 'fim_comum_s': end,
             'duracao_comum_s': end - start}
    warnings = []
    for name, df in flows.items():
        ts = df['t_s'].to_numpy()
        acked = np.interp([start, end], ts, df['bytes_acked'])
        check[f'{name}_mbps'] = 8e-6 * (acked[1] - acked[0]) / (end - start)
        d = df[(df.t_s >= start) & (df.t_s <= end)]
        gaps = np.diff(d.t_s.to_numpy())
        if not len(gaps):
            raise ValueError(f'{path}: amostras insuficientes no periodo comum em {name}')
        check[f'{name}_amostras'] = len(d)
        check[f'{name}_cwnd_min_pkts'] = int(d.cwnd_pkts.min())
        check[f'{name}_cwnd_max_pkts'] = int(d.cwnd_pkts.max())
        check[f'{name}_cwnd_valores_distintos'] = int(d.cwnd_pkts.nunique())
        if d.cwnd_pkts.nunique() == 1:
            warnings.append(f'{name}: cwnd constante; investigar')
        check[f'{name}_cadencia_ms'] = 1000 * (d.t_s.iloc[-1] - d.t_s.iloc[0]) / len(gaps)
        check[f'{name}_gap_p95_ms'] = 1000 * np.percentile(gaps, 95)
        check[f'{name}_gap_max_ms'] = 1000 * gaps.max()
        check[f'{name}_gaps_maiores_30ms'] = int((gaps > MAX_AGE).sum())
        check[f'{name}_query_p95_ms'] = d.query_ms.quantile(.95)
        check[f'{name}_mss_mediana'] = d.snd_mss.median()
        check[f'{name}_srtt_min_ms'] = d.srtt_ms.min()
        check[f'{name}_srtt_mediana_ms'] = d.srtt_ms.median()
        if (gaps > MAX_AGE).any():
            warnings.append(f'{name}: lacunas >30 ms')
    check['vazao_total_mbps'] = sum(check[f'{name}_mbps'] for name in flows)
    if not 0.90 * args['bw'] <= check['vazao_total_mbps'] <= 1.05 * args['bw']:
        warnings.append('vazao TCP fora de 90%-105% de C')
    # Apenas intervalos de CPU completamente contidos no periodo comum.
    cpu = cpu[(cpu.t_s - cpu.interval_s >= start) & (cpu.t_s <= end)]
    overall, cores = cpu[cpu.cpu == 'cpu'], cpu[cpu.cpu != 'cpu']
    if overall.empty or cores.empty:
        raise ValueError(f'{path}: CPU sem amostras no periodo comum')
    check.update(cpu_media_pct=overall.busy_pct.mean(), cpu_pico_pct=overall.busy_pct.max(),
                 cpu_n_intervalos_90=int((overall.busy_pct >= 90).sum()),
                 cpu_n_nucleos_intervalos_95=int((cores.busy_pct >= 95).sum()),
                 cpu_pico_nucleo_pct=cores.busy_pct.max(), cpu_steal_pico_pct=cores.steal_pct.max())
    if check['cpu_n_intervalos_90'] or check['cpu_n_nucleos_intervalos_95']:
        warnings.append('CPU: intervalo com total >=90% ou nucleo >=95%')
    if check['cpu_steal_pico_pct'] >= 10:
        warnings.append('CPU: steal >=10%')
    q = queue[(queue.t_s >= start) & (queue.t_s <= end)]
    if q.empty:
        raise ValueError(f'{path}: fila sem amostras no periodo comum')
    check.update(fila_media_pkts=q.backlog_pkts.mean(), fila_max_pkts=q.backlog_pkts.max(),
                 descartes_fila=int(q.dropped.iloc[-1] - q.dropped.iloc[0]))
    if check['descartes_fila'] == 0:
        warnings.append('sem descartes observados na fila')
    if check['fila_max_pkts'] > args['buffer']:
        warnings.append('fila medida acima de B')
    for host, measured in meta['rtt_medido_ping_ms'].items():
        check[f'{host}_rtt_propagacao_ms'] = measured
        if measured is None or not 36 <= measured <= 46:
            warnings.append(f'{host}: RTT de propagacao fora da faixa 36-46 ms')
    check['alertas'] = '; '.join(warnings)
    return flows, meta, check


def snapshot(flows, when, *, before, lower=-np.inf, upper=np.inf):
    """Uma amostra bruta de cada fluxo, proxima do instante de consulta.

    Antes: ultima estritamente anterior. Depois: primeira no instante ou depois.
    Retorna None se houver lacuna, fim de fluxo ou outro evento no intervalo.
    """
    if not np.isfinite(when):
        return None
    rows = []
    for df in flows.values():
        idx = np.searchsorted(df.t_s.to_numpy(), when, side='left') - int(before)
        if idx < 0 or idx >= len(df):
            return None
        row = df.iloc[idx]
        if abs(row.t_s - when) > MAX_AGE or not lower <= row.t_s < upper:
            return None
        rows.append(row)
    return rows


def snapshot_values(rows):
    if rows is None:
        return np.nan, np.nan, np.nan
    windows = np.array([r.cwnd_pkts for r in rows])
    return unfairness(windows, MU), windows.sum(), 1 / windows.sum()**2


def analyze_events(flows, backoffs, rep, delta, start, end):
    groups = group_backoffs(backoffs, delta)
    records = []
    for i, e in enumerate(groups):
        next_start = groups[i + 1]['inicio'] if i + 1 < len(groups) else np.inf
        pre = snapshot(flows, e['inicio'], before=True, lower=start, upper=end)
        imm = snapshot(flows, e['ultimo_sinal'], before=False, lower=start, upper=min(end, next_start))
        post = snapshot(flows, e['fim'], before=False, lower=start, upper=min(end, next_start))
        u0, s0, floor = snapshot_values(pre)
        ui, _, _ = snapshot_values(imm)
        uf, sf, _ = snapshot_values(post)
        limit = max(TOLERANCE * u0, floor) if pre else np.nan
        row = {'rep': rep, 'evento': i + 1, 'inicio_s': e['inicio'],
               'ultimo_sinal_s': e['ultimo_sinal'], 'fim_recuperacao_s': e['fim'],
               'n_fluxos': len(e['fluxos']), 'fluxos': ','.join(sorted(e['fluxos'])),
               'timeout_possivel': e['timeout'], 'fallback': e['fallback'],
               'lacuna_max_s': e['lacuna_max_s'], 'U_antes': u0, 'U_imediato': ui,
               'U_pos_recuperacao': uf, 'soma_cwnd_antes': s0, 'soma_cwnd_pos': sf,
               'piso_ruido': floor, 'tolerancia': limit,
               'preservou_imediato': abs(ui-u0) <= limit if pre and imm else None,
               'preservou_pos': abs(uf-u0) <= limit if pre and post else None,
               'pre_em_slow_start': any(r.cwnd_pkts < r.ssthresh_pkts for r in pre) if pre else None,
               'pre_em_recuperacao': any(r.ca_state in RECOVERY_STATES for r in pre) if pre else None}
        for label, snap in [('antes', pre), ('imediato', imm), ('pos', post)]:
            for name, sample in zip(flows, snap or [None]*len(flows)):
                row[f'{name}_t_{label}'] = sample.t_s if sample is not None else np.nan
                row[f'{name}_cwnd_{label}'] = sample.cwnd_pkts if sample is not None else np.nan
                row[f'{name}_estado_{label}'] = sample.ca_state if sample is not None else ''
        records.append(row)
    columns = ['rep', 'evento', 'inicio_s', 'ultimo_sinal_s', 'fim_recuperacao_s', 'n_fluxos',
               'fluxos', 'timeout_possivel', 'fallback', 'lacuna_max_s', 'U_antes', 'U_imediato',
               'U_pos_recuperacao', 'soma_cwnd_antes', 'soma_cwnd_pos', 'piso_ruido', 'tolerancia',
               'preservou_imediato', 'preservou_pos', 'pre_em_slow_start', 'pre_em_recuperacao']
    columns += [f'{name}_{field}_{label}' for label in ('antes', 'imediato', 'pos')
                for name in flows for field in ('t', 'cwnd', 'estado')]
    return pd.DataFrame(records, columns=columns)


def analyze_cycles(events):
    rows = []
    for e1, e2 in zip(events.itertuples(index=False), events.iloc[1:].itertuples(index=False)):
        # Cada par de eventos consecutivos e registrado, inclusive os descartados.
        valid_pre = np.isfinite([e1.U_antes, e2.U_antes]).all()
        ratio = e2.U_antes / e1.U_antes if valid_pre and e1.U_antes > 0 else np.nan
        if not valid_pre:
            reason = 'fora_periodo_comum_ou_amostra_ausente'
        elif e1.n_fluxos != 2:
            reason = 'MD_inicial_nao_sincronizada'
        elif e1.timeout_possivel:
            reason = 'timeout_possivel'
        elif e1.pre_em_slow_start or e2.pre_em_slow_start:
            reason = 'slow_start'
        elif (not np.isfinite(e1.fim_recuperacao_s) or e1.fim_recuperacao_s >= e2.inicio_s
              or e1.pre_em_recuperacao or e2.pre_em_recuperacao):
            reason = 'recuperacao_incompleta_ou_sobreposta'
        elif e1.U_antes <= NOISE_FACTOR * e1.piso_ruido or e2.U_antes <= NOISE_FACTOR * e2.piso_ruido:
            reason = 'piso_ruido'
        else:
            reason = 'aceito'
        # Sem filtro de queda acumulada, proporcionalidade ou proximidade de 0,25.
        rows.append(dict(rep=e1.rep, evento_inicial=e1.evento, evento_final=e2.evento,
                         inicio_s=e1.inicio_s, fim_s=e2.inicio_s,
                         U_m=e1.U_antes, U_m1=e2.U_antes, piso_m=e1.piso_ruido,
                         piso_m1=e2.piso_ruido, razao_observada=ratio,
                         fallback=e1.fallback or e2.fallback, motivo=reason))
    return pd.DataFrame(rows, columns=['rep', 'evento_inicial', 'evento_final', 'inicio_s', 'fim_s',
                                       'U_m', 'U_m1', 'piso_m', 'piso_m1', 'razao_observada',
                                       'fallback', 'motivo'])


def cycle_summary(cycles, reps):
    accepted = cycles[cycles.motivo == 'aceito']
    summary = accepted.groupby('rep').razao_observada.agg(['count', 'mean', 'median', 'std'])
    summary = summary.reindex(reps)
    summary['count'] = summary['count'].fillna(0).astype(int)
    means = summary['mean'].dropna().to_numpy()
    mean = means.mean() if len(means) else np.nan
    low = high = np.nan
    if len(means) >= 3:
        margin = student_t.ppf(.975, len(means)-1) * means.std(ddof=1) / np.sqrt(len(means))
        low, high = mean-margin, mean+margin
    overall = dict(reps_com_ciclos=len(means), ciclos=len(accepted), media_reps=mean,
                   media_ciclos=accepted.razao_observada.mean(), ic95_inf=low, ic95_sup=high)
    return summary, overall


def plot_run(flows, events, meta, out, rep):
    t, x, _ = aligned(flows, dt=DT, max_age=MAX_AGE)
    c = meta['args']['buffer'] + meta['args']['bw'] * 1e6 * .04 / (1500 * 8)
    metrics = decompose_series(x, MU, c)
    error = np.abs(metrics['D'] - metrics['U'] - metrics['I'])
    tag = 'reno-n2-B100' if rep == 1 else f'reno-n2-B100-rep{rep}'
    fig, ax = plt.subplots(figsize=(12, 5))
    for name, df in flows.items():
        ax.plot(df.t_s, df.cwnd_pkts, lw=.9, label=name)
    for e in events.itertuples(index=False):
        color = 'tab:green' if e.n_fluxos == 2 else '0.65'
        ax.axvline(e.inicio_s, color=color, alpha=.3, lw=.8)
    ax.plot([], [], color='tab:green', label='Evento com 2 fluxos')
    ax.plot([], [], color='0.65', label='Evento com 1 fluxo')
    ax.set(xlabel='Tempo (s)', ylabel='cwnd (pacotes)', title=f'TCP Reno, n=2, B=100 — repetição {rep}')
    ax.legend(); ax.grid(alpha=.3); fig.tight_layout()
    fig.savefig(out / f'p4-cwnd-{tag}.png', dpi=160); plt.close(fig)
    fig, ax = plt.subplots(figsize=(12, 5))
    for key, label in [('U', 'Injustiça U'), ('I', 'Ineficiência I'), ('D', 'Divergência D_IS')]:
        y = metrics[key]
        ax.plot(t, np.where(y > 0, y, np.nan), lw=.8, label=label)
    ax.set(xlabel='Tempo (s)', ylabel='Valor da métrica', yscale='log',
           title=f'Decomposição pitagórica — repetição {rep}')
    ax.legend(); ax.grid(alpha=.3); fig.tight_layout()
    fig.savefig(out / f'p4-decomp-{tag}.png', dpi=160); plt.close(fig)
    return dict(rep=rep, capacidade_pkts=c, erro_max=np.nanmax(error), erro_medio=np.nanmean(error),
                amostras_validas=int(np.isfinite(error).sum()),
                soma_cwnd_antes_media=events.soma_cwnd_antes.mean() if not events.empty else np.nan)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data', type=Path, default=Path('dados/p4/reno-n2-B100'))
    ap.add_argument('--out', type=Path, default=Path('resultados/p4'))
    ap.add_argument('--delta-ms', type=float, default=160)
    ap.add_argument('--check-run', type=Path, help='verifica integridade e imprime sanidade da rodada')
    args = ap.parse_args()
    if args.delta_ms <= 0:
        ap.error('--delta-ms precisa ser positivo')
    if args.check_run:
        _, _, check = validate_run(args.check_run)
        print(pd.Series(check).to_string())
        return
    paths = sorted((p for p in args.data.glob('rep*') if p.is_dir() and p.name[3:].isdigit()),
                   key=lambda p: int(p.name[3:]))
    if not paths:
        raise SystemExit(f'Nenhuma repeticao em {args.data}')
    args.out.mkdir(parents=True, exist_ok=True)
    checks, decomp, episodes, datasets = [], [], [], []
    for path in paths:
        flows, meta, check = validate_run(path)
        rep = meta['repeticao']
        if rep != int(path.name[3:]):
            raise ValueError(f'{path}: numero de repeticao divergente do metadata')
        checks.append(check)
        backoffs = [dict(e, rep=rep, fluxo=name) for name, df in flows.items()
                    for e in detect_backoffs(df)]
        episodes.extend(backoffs)
        if not backoffs:
            print(f'AVISO: rep{rep} sem reducoes detectadas')
        datasets.append((rep, flows, meta, check, backoffs))
    reps = [d[0] for d in datasets]
    pd.DataFrame(checks).to_csv(args.out / 'sanidade.csv', index=False)
    pd.DataFrame(episodes).to_csv(args.out / 'reducoes_individuais.csv', index=False)

    # O delta principal e as alternativas sao definidos antes de examinar as razoes.
    sensitivity = []
    for delta in sorted({80.0, 120.0, 160.0, 200.0, args.delta_ms}):
        events_all, cycles_all = [], []
        for rep, flows, meta, check, backoffs in datasets:
            events = analyze_events(flows, backoffs, rep, delta/1000,
                                    check['inicio_comum_s'], check['fim_comum_s'])
            cycles = analyze_cycles(events)
            events_all.append(events)
            cycles_all.append(cycles)
            if delta == args.delta_ms:
                decomp.append(plot_run(flows, events, meta, args.out, rep))
        events = pd.concat(events_all, ignore_index=True)
        cycles = pd.concat(cycles_all, ignore_index=True)
        summary, overall = cycle_summary(cycles, reps)
        sensitivity.append(dict(delta_ms=delta, eventos=len(events), **overall))
        if delta != args.delta_ms:
            continue
        events.to_csv(args.out / 'eventos.csv', index=False)
        cycles.to_csv(args.out / 'ciclos_todos.csv', index=False)
        summary.to_csv(args.out / 'ciclos_resumo.csv')
        pd.DataFrame([overall]).to_csv(args.out / 'ciclos_ic95.csv', index=False)
        cycles.groupby(['rep', 'motivo']).size().rename('quantidade').to_csv(args.out / 'ciclos_motivos.csv')
        counts = []
        if not events.empty:
            eligible = events[~events.timeout_possivel]
            for col in ('preservou_imediato', 'preservou_pos'):
                for (rep, n, preserved), count in eligible.groupby(['rep', 'n_fluxos', col]).size().items():
                    counts.append(dict(rep=rep, n_fluxos=n, momento=col, preservou=preserved, quantidade=count))
        pd.DataFrame(counts, columns=['rep', 'n_fluxos', 'momento', 'preservou', 'quantidade']).to_csv(
            args.out / 'eventos_preservacao.csv', index=False)
        accepted = cycles[cycles.motivo == 'aceito']
        fig, ax = plt.subplots(figsize=(8, 5))
        ax.scatter(accepted.rep, accepted.razao_observada, color='tab:blue', alpha=.7, label='Ciclo aceito')
        ax.scatter(summary.index, summary['mean'], marker='D', color='black', label='Média da repetição')
        ax.axhline(.25, color='tab:red', ls='--', label='Previsão 0,25')
        ax.set(xlabel='Repetição', ylabel='U(m+1)/U(m)', yscale='log', xticks=reps)
        ax.legend(); ax.grid(alpha=.3); fig.tight_layout()
        fig.savefig(args.out / 'p4-convergence.png', dpi=160); plt.close(fig)
        print(f'\nDelta principal = {delta:g} ms\n{summary.to_string()}\n{overall}')
    pd.DataFrame(decomp).to_csv(args.out / 'decomposicao.csv', index=False)
    pd.DataFrame(sensitivity).to_csv(args.out / 'sensibilidade_delta.csv', index=False)
    print('\nSanidade das rodadas:')
    print(pd.DataFrame(checks)[['rep', 'vazao_total_mbps', 'cpu_pico_nucleo_pct', 'alertas']].to_string(index=False))
    print(f'\nResultados em {args.out}. Nenhuma rodada foi descartada automaticamente por alerta de sanidade.')


if __name__ == '__main__':
    main()
