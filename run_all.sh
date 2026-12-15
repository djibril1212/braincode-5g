#!/usr/bin/env bash
# Améliore en continu les villes 3 à 7 en parallèle (Ctrl+C pour arrêter).
# Chaque passe repart de la meilleure solution de solutions/ et ne l'écrase que si elle trouve moins cher.
# Usage : ./run_all.sh [minutes par passe, défaut 20]
cd "$(dirname "$0")"
MIN=${1:-20}
mkdir -p logs
trap 'kill 0' INT TERM
for d in 3 4 5 6 7; do
  (
    seed=$RANDOM
    while true; do
      seed=$((seed + 1))
      T0=1500 python3 lns2.py $d $((MIN * 60)) $seed >> logs/ville_$d.log 2>&1
    done
  ) &
done
echo "Optimisation lancée (logs dans logs/). Ctrl+C pour arrêter."
wait
