#!/usr/bin/env bash
# Plusieurs pack.py en parallèle sur UNE ville, chacun avec des réglages différents (diversité).
# Chaque passe repart de la meilleure solution de solutions/. Ctrl+C pour arrêter.
# Usage : ./run_sweep.sh <ville> [minutes par passe, défaut 20]
cd "$(dirname "$0")"
V=$1
MIN=${2:-20}
PY=.venv/bin/python
mkdir -p logs
trap 'kill 0' INT TERM
# maxIter perturb pUpgrade pPair nDrift pTriple pGreedy stallSec kickN backSec nShift pTarget
CONFIGS=(
  "20000 6 0.5 0.6 200 0.4 0.7 20 3 120 4 0.4"
  "100000 6 0.5 0.6 200 0.4 0.7 60 3 300 4 0.4"
  "5000 20 0.5 0.6 200 0.4 0.7 20 3 120 4 0.6"
  "20000 6 0.5 0.6 200 0.4 0.7 20 3 120 10 0.6"
  "50000 6 0.5 0.6 1000 0.4 0.7 30 3 180 4 0.4"
  "20000 6 0.5 0.8 200 0.6 0.9 20 3 120 4 0.4"
  "20000 6 0.5 0.6 200 0.4 0.7 60 5 240 4 0.8"
  "300000 6 0.5 0.6 200 0.4 0.7 120 3 600 6 0.5"
  "20000 10 0.5 0.6 0 0.4 0.7 20 4 120 6 0.9"
)
for c in "${!CONFIGS[@]}"; do
  (
    seed=$((RANDOM * 100 + c))
    while true; do
      seed=$((seed + 1))
      $PY pack.py $V $((MIN * 60)) $seed ${CONFIGS[$c]} >> logs/sweep_ville_${V}_$c.log 2>&1
    done
  ) &
done
echo "balayage lancé sur la ville $V (${#CONFIGS[@]} réglages, logs/sweep_ville_${V}_*.log)."
wait
