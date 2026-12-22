#!/bin/bash
# Uma chamada para coletar, verificar e analisar a Parte 4 obrigatoria.
set -euo pipefail
cd "$(dirname "$0")"

if [[ $EUID -ne 0 ]]; then
    echo 'Execute: sudo bash run_p4.sh' >&2
    exit 1
fi

REPS=${REPS:-3}
DURATION=${DURATION:-150}
DATA_DIR=${DATA_DIR:-dados/p4/reno-n2-B100}
RESULTS_DIR=${RESULTS_DIR:-resultados/p4}
if [[ ! $REPS =~ ^[0-9]+$ || $REPS -lt 3 || ! $DURATION =~ ^[0-9]+$ || $DURATION -lt 120 ]]; then
    echo 'Use REPS >= 3 e DURATION >= 120 (inteiros)' >&2
    exit 1
fi
for cmd in mn iperf3 tc ip ss ping ethtool modprobe python3 ovs-vsctl; do
    command -v "$cmd" >/dev/null || { echo "Falta $cmd; consulte o README" >&2; exit 1; }
done
python3 -c 'import mininet, numpy, pandas, matplotlib, scipy' || {
    echo 'Faltam pacotes Python; consulte o README' >&2; exit 1;
}
python3 test_cwnd_monitor.py
modprobe sch_netem
modprobe sch_htb
modprobe sch_fifo 2>/dev/null || true  # pfifo pode estar embutido no kernel
modprobe tcp_diag 2>/dev/null || true
ovs-vsctl --timeout=5 show >/dev/null
mkdir -p "$DATA_DIR" "$RESULTS_DIR"

finish() {
    if [[ -n ${SUDO_UID:-} && -n ${SUDO_GID:-} ]]; then
        chown -R "$SUDO_UID:$SUDO_GID" "$DATA_DIR" "$RESULTS_DIR"
    fi
}
trap finish EXIT
trap 'mn -c >/dev/null 2>&1 || true; exit 130' INT TERM

for ((rep=1; rep<=REPS; rep++)); do
    run="$DATA_DIR/rep$rep"
    echo "=== Repeticao $rep/$REPS ==="
    if [[ -d $run ]]; then
        if python3 p4_analysis.py --check-run "$run"; then
            echo "Rodada valida existente em $run; reaproveitando."
            continue
        fi
        backup="$DATA_DIR/tentativa-rep${rep}-$(date +%Y%m%d-%H%M%S)-$$"
        mv -- "$run" "$backup"
        echo "Rodada incompleta preservada em $backup"
    fi
    mkdir -p "$run"
    mn -c >/dev/null 2>&1 || true
    if ! python3 dumbbell.py --n 2 --cc reno --rtt-ms 40 --bw 10 --buffer 100 \
            --stagger 15 --duration "$DURATION" --interval 0.01 \
            --qmon --queue-interval 0.05 --rep "$rep" --out "$run"; then
        mn -c >/dev/null 2>&1 || true
        echo "Falha na coleta de $run; arquivos preservados. Reexecute o comando." >&2
        exit 1
    fi
    mn -c >/dev/null 2>&1 || true
    python3 p4_analysis.py --check-run "$run"
done

bash plot_all.sh --data "$DATA_DIR" --out "$RESULTS_DIR"
