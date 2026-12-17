"""Tableau de bord dans le terminal : meilleur coût par ville vs le 1er du classement.

Usage : python3 progress.py        (se rafraîchit toutes les 10 s, Ctrl+C pour quitter)
Ne touche pas aux calculs en cours : il lit seulement le dossier solutions/.
"""
import os
import re
import time

# Meilleurs coûts du classement (équipe en tête, 15/12) : à mettre à jour si besoin
LEADER = {1: 21_000, 2: 45_000, 3: 26_585_000, 4: 28_660_000,  # classement du 17/12 13h36
          5: 163_995_000, 6: 24_165_000, 7: 137_739_000}
START = {}


def best_costs():
    out = {}
    for f in os.listdir("solutions"):
        m = re.match(r"(\d)_.*_best_(\d+)\.json$", f)
        if m:
            k, c = int(m.group(1)), int(m.group(2))
            out[k] = min(c, out.get(k, c))
    return out


def main():
    t0 = time.time()
    while True:
        b = best_costs()
        for k, v in b.items():
            START.setdefault(k, v)
        os.system("clear")
        print(f"Optimisation en cours depuis {int(time.time() - t0) // 60} min  ({time.strftime('%H:%M:%S')})\n")
        print(f"{'Ville':<6}{'Notre coût':>15}{'1er':>15}{'% du 1er':>10}{'Gagné ici':>14}")
        total = 0
        for k in sorted(LEADER):
            c = b.get(k)
            if not c:
                continue
            pts = 1_000_000 * min(LEADER[k], c) / c
            total += pts
            pct = 100 * LEADER[k] / c
            bar = "#" * int(pct / 5)
            print(f"{k:<6}{c:>15,}{LEADER[k]:>15,}{pct:>9.2f}%{START[k] - c:>14,}  {bar}")
        print(f"\nScore estimé : {total:,.0f} / 7,000,000")
        time.sleep(10)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
