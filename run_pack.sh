#!/usr/bin/env bash
# Lance pack.py en continu sur plusieurs villes en parallèle (un cœur chacune, Ctrl+C pour arrêter).
# Chaque passe repart de la meilleure solution de solutions/ et ne l'écrase que si elle trouve moins cher.
# Usage : ./run_pack.sh [minutes par passe, défaut 20] [villes, défaut "3 4 6 7"]
cd "$(dirname "$0")"
MIN=${1:-20}
VILLES=${2:-"3 4 6 7"}
PY=.venv/bin/python
mkdir -p logs
trap 'kill 0' INT TERM
for d in $VILLES; do
  (
    seed=$((RANDOM * 100 + d))
    while true; do
      seed=$((seed + 1))
      # on alterne des essais courts (beaucoup de tentatives) et longs (réparations profondes)
      if [ $((seed % 2)) -eq 0 ]; then it=5000; else it=20000; fi
      $PY pack.py $d $((MIN * 60)) $seed $it 6 0.5 0.3 >> logs/pack_ville_$d.log 2>&1
    done
  ) &
done
echo "pack lancé sur les villes $VILLES (logs dans logs/pack_ville_*.log). Ctrl+C pour arrêter."
wait
