"""Solveur pour "5G or not 5G ?".

1. Glouton paresseux : on place à chaque étape l'antenne (type, bâtiment hôte)
   qui couvre le plus de "valeur" par euro, la valeur d'un bâtiment étant le
   coût de l'antenne la moins chère qui pourrait le couvrir seul.
2. Recherche locale : suppression d'antennes (réaffectation des bâtiments aux
   antennes voisines), fusion de paires, et re-placement au moins cher.

Usage : python solver.py [numéros de datasets...]   (défaut : tous)
"""
import heapq
import json
import math
import os
import random
import sys
import time
from collections import defaultdict

from score_function import getSolutionScore

TYPES = {
    "Nano": (50, 200, 5_000, 6_000),
    "Spot": (100, 800, 15_000, 20_000),
    "Density": (150, 5_000, 30_000, 50_000),
    "MaxRange": (400, 3_500, 40_000, 50_000),
}
TYPE_NAMES = list(TYPES)
DATASETS = ["1_peaceful_village", "2_small_town", "3_suburbia", "4_efrei",
            "5_isogrid", "6_manhattan", "7_final"]


class City:
    def __init__(self, dataset):
        b = dataset["buildings"]
        self.n = len(b)
        self.ids = [x["id"] for x in b]
        self.x = [x["x"] for x in b]
        self.y = [x["y"] for x in b]
        self.p = [(x["populationPeakHours"], x["populationOffPeakHours"],
                   x["populationNight"]) for x in b]
        self.pos_set = {(self.x[i], self.y[i]) for i in range(self.n)}
        self.cell = 400
        self.grid = defaultdict(list)
        for i in range(self.n):
            self.grid[(self.x[i] // self.cell, self.y[i] // self.cell)].append(i)

    def near(self, x, y, r):
        """Indices des bâtiments à distance <= r de (x, y)."""
        c = self.cell
        out = []
        r2 = r * r
        for gx in range((x - r) // c, (x + r) // c + 1):
            for gy in range((y - r) // c, (y + r) // c + 1):
                for i in self.grid.get((gx, gy), ()):
                    dx = self.x[i] - x
                    dy = self.y[i] - y
                    if dx * dx + dy * dy <= r2:
                        out.append(i)
        return out

    def cost(self, t, x, y):
        return TYPES[t][2] if (x, y) in self.pos_set else TYPES[t][3]


def solo_cost(pop):
    m = max(pop)
    if os.environ.get("W") == "load":
        return m + 300
    return min(TYPES[t][2] for t in TYPES if TYPES[t][1] >= m)


def greedy(city, rng=None, noise=0.0):
    n = city.n
    covered = [False] * n
    w = [solo_cost(city.p[i]) for i in range(n)]
    antennas = []  # [type, x, y, [building indices]]

    def evaluate(h, t):
        rad, cap, _, _ = TYPES[t]
        hx, hy = city.x[h], city.y[h]
        cand = [i for i in city.near(hx, hy, rad) if not covered[i]]
        if not cand:
            return 0, []
        # le plus "rentable" d'abord : valeur / charge, puis les plus proches
        cand.sort(key=lambda i: (-w[i] / (max(city.p[i]) + 1),
                                 (city.x[i] - hx) ** 2 + (city.y[i] - hy) ** 2))
        l0 = l1 = l2 = 0
        chosen = []
        gain = 0
        for i in cand:
            a, b, c = city.p[i]
            if l0 + a <= cap and l1 + b <= cap and l2 + c <= cap:
                l0 += a; l1 += b; l2 += c
                chosen.append(i)
                gain += w[i]
        return gain, chosen

    heap = []
    for h in range(n):
        for t in TYPE_NAMES:
            g, _ = evaluate(h, t)
            if g:
                pr = g / TYPES[t][2]
                if noise:
                    pr *= 1 + noise * rng.random()
                heap.append((-pr, h, t))
    heapq.heapify(heap)
    left = n
    while left:
        negpr, h, t = heapq.heappop(heap)
        g, chosen = evaluate(h, t)
        if not g:
            continue
        pr = g / TYPES[t][2]
        if noise:
            pr *= 1 + noise * rng.random()
        if heap and pr < -heap[0][0] - 1e-12:
            heapq.heappush(heap, (-pr, h, t))
            continue
        for i in chosen:
            covered[i] = True
        left -= len(chosen)
        antennas.append([t, city.x[h], city.y[h], chosen])
        heapq.heappush(heap, (-pr, h, t))
    return antennas


def load_of(city, blds):
    l0 = l1 = l2 = 0
    for i in blds:
        a, b, c = city.p[i]
        l0 += a; l1 += b; l2 += c
    return max(l0, l1, l2)


def best_site(city, blds, max_cost=None):
    """Antenne la moins chère (type, x, y) couvrant tout `blds`, ou None."""
    if not blds:
        return None
    load = load_of(city, blds)
    xs = [city.x[i] for i in blds]
    ys = [city.y[i] for i in blds]
    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)
    best = None
    for t in sorted(TYPE_NAMES, key=lambda t: TYPES[t][2]):
        rad, cap, con, coff = TYPES[t]
        if cap < load:
            continue
        if best and con >= best[0]:
            break
        if max_cost is not None and con >= max_cost:
            break
        r2 = rad * rad
        # quick reject: bbox diameter
        if (max(xs) - min(xs)) > 2 * rad or (max(ys) - min(ys)) > 2 * rad:
            continue
        # hôtes possibles : bâtiments à portée de tous -> à portée du 1er
        hosts = city.near(xs[0], ys[0], rad)
        hosts.sort(key=lambda h: (city.x[h] - cx) ** 2 + (city.y[h] - cy) ** 2)
        for h in hosts:
            hx, hy = city.x[h], city.y[h]
            if all((city.x[i] - hx) ** 2 + (city.y[i] - hy) ** 2 <= r2 for i in blds):
                best = (con, t, hx, hy)
                break
        if best and best[1] == t:
            continue
        if max_cost is not None and coff >= max_cost:
            continue
        if best and coff >= best[0]:
            continue
        # placement hors bâtiment : chercher un point entier près du centre
        p = off_site(city, blds, rad)
        if p:
            best = (coff, t, p[0], p[1])
    return best


def off_site(city, blds, rad):
    """Point entier à distance <= rad de tous les bâtiments (heuristique)."""
    r2 = rad * rad
    pts = [(city.x[i], city.y[i]) for i in blds]
    # centre du cercle minimal approximé par itérations (Badoiu-Clarkson)
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    for k in range(1, 200):
        far = max(pts, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        cx += (far[0] - cx) / (k + 1)
        cy += (far[1] - cy) / (k + 1)
    for dx in range(-3, 4):
        for dy in range(-3, 4):
            x = int(round(cx)) + dx
            y = int(round(cy)) + dy
            if x < 0 or y < 0:
                continue
            if all((px - x) ** 2 + (py - y) ** 2 <= r2 for px, py in pts):
                return (x, y)
    return None


class Sol:
    def __init__(self, city, antennas):
        self.city = city
        self.ant = {}
        self.owner = [None] * city.n
        self.next_id = 0
        for t, x, y, b in antennas:
            self.add(t, x, y, list(b))
        self.agrid = defaultdict(set)
        for k, a in self.ant.items():
            self.agrid[(a[1] // 400, a[2] // 400)].add(k)

    def add(self, t, x, y, b):
        k = self.next_id
        self.next_id += 1
        L = [0, 0, 0]
        for i in b:
            for j in range(3):
                L[j] += self.city.p[i][j]
            self.owner[i] = k
        self.ant[k] = [t, x, y, set(b), L]
        if hasattr(self, "agrid"):
            self.agrid[(x // 400, y // 400)].add(k)
        return k

    def remove(self, k):
        a = self.ant.pop(k)
        self.agrid[(a[1] // 400, a[2] // 400)].discard(k)
        return a

    def ant_cost(self, k):
        t, x, y, _, _ = self.ant[k]
        return self.city.cost(t, x, y)

    def total(self):
        return sum(self.ant_cost(k) for k in self.ant)

    def antennas_near(self, x, y, r):
        out = []
        for gx in range((x - r) // 400, (x + r) // 400 + 1):
            for gy in range((y - r) // 400, (y + r) // 400 + 1):
                out.extend(self.agrid.get((gx, gy), ()))
        return out

    def to_json(self):
        return {"antennas": [
            {"type": a[0], "x": a[1], "y": a[2],
             "buildings": sorted(self.city.ids[i] for i in a[3])}
            for a in self.ant.values() if a[3]]}


def fits(city, L, i, cap):
    p = city.p[i]
    return L[0] + p[0] <= cap and L[1] + p[1] <= cap and L[2] + p[2] <= cap


def try_remove(sol, k):
    """Supprime l'antenne k si tous ses bâtiments tiennent ailleurs."""
    city = sol.city
    t, x, y, blds, L = sol.ant[k]
    neigh = [j for j in sol.antennas_near(x, y, 800) if j != k]
    plan = []
    tmpL = {j: list(sol.ant[j][4]) for j in neigh}
    for i in sorted(blds, key=lambda i: -max(city.p[i])):
        bx, by = city.x[i], city.y[i]
        best = None
        for j in neigh:
            tj, xj, yj, _, _ = sol.ant[j]
            rad, cap = TYPES[tj][0], TYPES[tj][1]
            if (xj - bx) ** 2 + (yj - by) ** 2 > rad * rad:
                continue
            if not fits(city, tmpL[j], i, cap):
                continue
            slack = cap - max(tmpL[j][q] + city.p[i][q] for q in range(3))
            if best is None or slack < best[0]:
                best = (slack, j)
        if best is None:
            return False
        j = best[1]
        for q in range(3):
            tmpL[j][q] += city.p[i][q]
        plan.append((i, j))
    sol.remove(k)
    for i, j in plan:
        sol.ant[j][3].add(i)
        sol.owner[i] = j
        for q in range(3):
            sol.ant[j][4][q] += city.p[i][q]
    return True


def try_resite(sol, k):
    city = sol.city
    t, x, y, blds, L = sol.ant[k]
    if not blds:
        sol.remove(k)
        return True
    cur = city.cost(t, x, y)
    s = best_site(city, list(blds), max_cost=cur)
    if s and s[0] < cur:
        a = sol.ant[k]
        sol.agrid[(a[1] // 400, a[2] // 400)].discard(k)
        a[0], a[1], a[2] = s[1], s[2], s[3]
        sol.agrid[(a[1] // 400, a[2] // 400)].add(k)
        return True
    return False


def try_merge(sol, k):
    """Fusionne k avec une antenne voisine si une seule antenne suffit pour moins cher."""
    city = sol.city
    if k not in sol.ant:
        return False
    t, x, y, blds, L = sol.ant[k]
    ck = city.cost(t, x, y)
    for j in sol.antennas_near(x, y, 800):
        if j == k or j not in sol.ant:
            continue
        tj, xj, yj, bj, Lj = sol.ant[j]
        if (xj - x) ** 2 + (yj - y) ** 2 > 800 * 800:
            continue
        if max(L[q] + Lj[q] for q in range(3)) > 5000:
            continue
        cj = city.cost(tj, xj, yj)
        allb = list(blds | bj)
        s = best_site(city, allb, max_cost=ck + cj)
        if s and s[0] < ck + cj:
            sol.remove(j)
            sol.remove(k)
            sol.add(s[1], s[2], s[3], allb)
            return True
    return False


def try_swap_shift(sol, k):
    """Déplace des bâtiments de k vers des voisines pour permettre un type moins cher."""
    city = sol.city
    t, x, y, blds, L = sol.ant[k]
    cur = city.cost(t, x, y)
    # types moins chers que l'actuel
    for t2 in sorted(TYPE_NAMES, key=lambda q: TYPES[q][2]):
        rad2, cap2, con2, coff2 = TYPES[t2]
        if con2 >= cur:
            break
        # garder les bâtiments à portée de t2 depuis (x,y) dans la capacité, déplacer le reste
        c2 = city.cost(t2, x, y)
        if c2 >= cur:
            continue
        keep, move = [], []
        kl = [0, 0, 0]
        for i in sorted(blds, key=lambda i: (city.x[i] - x) ** 2 + (city.y[i] - y) ** 2):
            d2 = (city.x[i] - x) ** 2 + (city.y[i] - y) ** 2
            if d2 <= rad2 * rad2 and fits(city, kl, i, cap2):
                keep.append(i)
                for q in range(3):
                    kl[q] += city.p[i][q]
            else:
                move.append(i)
        if not move:
            sol.ant[k][0] = t2
            return True
        neigh = [j for j in sol.antennas_near(x, y, 800) if j != k]
        tmpL = {j: list(sol.ant[j][4]) for j in neigh}
        plan = []
        ok = True
        for i in sorted(move, key=lambda i: -max(city.p[i])):
            bx, by = city.x[i], city.y[i]
            best = None
            for j in neigh:
                tj, xj, yj, _, _ = sol.ant[j]
                rad, cap = TYPES[tj][0], TYPES[tj][1]
                if (xj - bx) ** 2 + (yj - by) ** 2 > rad * rad:
                    continue
                if not fits(city, tmpL[j], i, cap):
                    continue
                slack = cap - max(tmpL[j][q] + city.p[i][q] for q in range(3))
                if best is None or slack < best[0]:
                    best = (slack, j)
            if best is None:
                ok = False
                break
            j = best[1]
            for q in range(3):
                tmpL[j][q] += city.p[i][q]
            plan.append((i, j))
        if not ok:
            continue
        a = sol.ant[k]
        a[0] = t2
        for i, j in plan:
            a[3].discard(i)
            for q in range(3):
                a[4][q] -= city.p[i][q]
            sol.ant[j][3].add(i)
            sol.owner[i] = j
            for q in range(3):
                sol.ant[j][4][q] += city.p[i][q]
        return True
    return False


def local_search(sol, time_limit, rng):
    t0 = time.time()
    improved = True
    rounds = 0
    while improved and time.time() - t0 < time_limit:
        improved = False
        rounds += 1
        keys = list(sol.ant)
        rng.shuffle(keys)
        for k in keys:
            if time.time() - t0 > time_limit:
                break
            if k not in sol.ant:
                continue
            if try_remove(sol, k):
                improved = True
                continue
            if try_resite(sol, k):
                improved = True
            if k in sol.ant and try_swap_shift(sol, k):
                improved = True
                try_resite(sol, k)
            if k in sol.ant and try_merge(sol, k):
                improved = True
    return rounds


def solve(name, time_limit=60, seed=0):
    path = os.path.join("datasets", name + ".json")
    txt = open(path).read()
    dataset = json.loads(txt)
    city = City(dataset)
    rng = random.Random(seed)
    t0 = time.time()
    ants = greedy(city)
    sol = Sol(city, ants)
    g_cost = sol.total()
    rounds = local_search(sol, time_limit, rng)
    out = sol.to_json()
    cost, ok, msg = getSolutionScore(json.dumps(out), txt)
    print(f"{name}: glouton {g_cost:,} -> {cost:,} ({len(out['antennas'])} antennes, "
          f"{rounds} passes, {time.time() - t0:.0f}s) {'OK' if ok else msg}", flush=True)
    return cost, ok, out


def main():
    args = sys.argv[1:]
    tl = 60
    if args and args[0].startswith("--time="):
        tl = float(args.pop(0).split("=")[1])
    sel = [DATASETS[int(a) - 1] for a in args] if args else DATASETS
    os.makedirs("solutions", exist_ok=True)
    for name in sel:
        cost, ok, out = solve(name, tl)
        if not ok:
            continue
        best_file = None
        for f in os.listdir("solutions"):
            if f.startswith(name + "_best_"):
                best_file = f
        prev = int(best_file.rsplit("_", 1)[1].split(".")[0]) if best_file else None
        if prev is None or cost < prev:
            if best_file:
                os.remove(os.path.join("solutions", best_file))
            fn = os.path.join("solutions", f"{name}_best_{cost}.json")
            with open(fn, "w") as f:
                json.dump(out, f)
            print(f"  -> nouvelle meilleure solution : {fn}")


if __name__ == "__main__":
    main()
