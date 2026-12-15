"""
Visualisation d'un jeu de données et, en option, d'une solution.

Usage :
    python viewer.py datasets/3_suburbia.json
    python viewer.py datasets/1_peaceful_village.json solutions/ma_solution.json

Chaque bâtiment est un point, coloré selon sa population maximale sur les trois périodes.
Si une solution est donnée, chaque antenne est dessinée avec sa portée, et reliée aux bâtiments qu'elle couvre.

Nécessite matplotlib : pip install matplotlib
"""
import json
import sys

import matplotlib.pyplot as plt
from matplotlib.patches import Circle

RANGES = {"Nano": 50, "Spot": 100, "Density": 150, "MaxRange": 400}
COLORS = {"Nano": "tab:green", "Spot": "tab:blue", "Density": "tab:orange", "MaxRange": "tab:red"}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    dataset = json.load(open(sys.argv[1], encoding="utf-8"))
    buildings = {b["id"]: b for b in dataset["buildings"]}
    xs = [b["x"] for b in buildings.values()]
    ys = [b["y"] for b in buildings.values()]
    peak = [max(b["populationPeakHours"], b["populationOffPeakHours"], b["populationNight"]) for b in buildings.values()]

    fig, ax = plt.subplots(figsize=(10, 10))
    size = 4 if len(buildings) > 1000 else 40
    sc = ax.scatter(xs, ys, s=size, c=peak, cmap="viridis", zorder=3)
    fig.colorbar(sc, ax=ax, shrink=0.7, label="Population maximale sur les 3 périodes")

    title = f"{dataset.get('comment', '')} ({len(buildings)} bâtiments)"

    if len(sys.argv) > 2:
        solution = json.load(open(sys.argv[2], encoding="utf-8"))
        antennas = solution.get("antennas", [])
        for a in antennas:
            color = COLORS.get(a["type"], "black")
            ax.add_patch(Circle((a["x"], a["y"]), RANGES.get(a["type"], 0), fill=False, color=color, alpha=0.4, zorder=2))
            ax.plot(a["x"], a["y"], marker="^", color=color, markersize=8, zorder=4)
            for bid in a["buildings"]:
                b = buildings.get(bid)
                if b:
                    ax.plot([a["x"], b["x"]], [a["y"], b["y"]], color=color, linewidth=0.5, alpha=0.5, zorder=1)
        counts = {t: sum(1 for a in antennas if a["type"] == t) for t in RANGES}
        title += " · " + ", ".join(f"{n} {t}" for t, n in counts.items() if n)

    ax.set_title(title)
    ax.set_aspect("equal", adjustable="datalim")
    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    main()
