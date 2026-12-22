#!/bin/bash
# Regenera os graficos e tabelas da Parte 4, sem Mininet e sem sudo.
set -euo pipefail
cd "$(dirname "$0")"
python3 p4_analysis.py "$@"
