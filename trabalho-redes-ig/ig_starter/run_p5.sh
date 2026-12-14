#!/usr/bin/env bash
# sudo ./run_p5.sh
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" -eq 0 ] || { echo "Use: sudo ./run_p5.sh"; exit 1; }

modprobe -a openvswitch sch_netem sch_htb
systemctl start openvswitch-switch
sysctl -w net.ipv4.tcp_no_metrics_save=1

# variaveis de ambiente para rodar testes rapidos
REPS=${REPS:-3}
DUR=${DUR:-200}

for rep in $(seq 1 "$REPS"); do
  for loss in 0.02 0.1 0.5 2; do
    out=dados/p5/reno-p$loss/rep$rep
    echo "$(date +%T)  p=$loss%  rep=$rep"
    rm -rf "$out"
    mn -c >/dev/null 2>&1
    python3 dumbbell.py --n 1 --cc reno --rtt-ms 100 --bw 50 --buffer 2000 \
      --loss "$loss" --duration "$DUR" --out "$out"
  done
done

[ -n "${SUDO_USER:-}" ] && chown -R "$SUDO_USER": dados
echo "Graficos usando: python3 plot_p5.py"
