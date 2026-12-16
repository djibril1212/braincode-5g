"""Amélioration par grand voisinage (LNS) à partir de la meilleure solution connue.

On détruit les antennes d'une zone aléatoire, on reconstruit la zone
(réaffectation aux antennes restantes + glouton local), on garde si c'est
moins cher ou égal.

Usage : python lns.py <numéro dataset> [secondes] [graine]
"""
import heapq
import json
import math
import os
import random
import sys
import time

from score_function import getSolutionScore
from solver import (City, Sol, TYPES, TYPE_NAMES, DATASETS, solo_cost, fits,
                    try_remove, try_resite, try_merge, try_swap_shift)


def best_file(name):
    """Fichier le moins cher de solutions/ pour cette ville (il peut y en avoir plusieurs après un git pull)."""
    fs = [f for f in os.listdir("solutions") if f.startswith(name + "_best_") and f.endswith(".json")]
    return min(fs, key=lambda f: int(f.rsplit("_", 1)[1].split(".")[0])) if fs else None


def load_best(name, city):
    best = best_file(name)
    data = json.load(open(os.path.join("solutions", best)))
    idx = {bid: i for i, bid in enumerate(city.ids)}
    ants = [[a["type"], a["x"], a["y"], [idx[b] for b in a["buildings"]]]
            for a in data["antennas"]]
    return ants


def save_best(name, sol, txt):
    return save_json(name, sol.to_json(), txt)


def save_json(name, out, txt):
    cost, ok, msg = getSolutionScore(json.dumps(out), txt)
    if not ok:
        print("INVALID", msg, flush=True)
        return None
    prev = best_file(name)
    pc = int(prev.rsplit("_", 1)[1].split(".")[0]) if prev else None
    if pc is None or cost < pc:
        tmp = os.path.join("solutions", f".{name}.tmp")
        with open(tmp, "w") as f:
            json.dump(out, f)
        os.replace(tmp, os.path.join("solutions", f"{name}_best_{cost}.json"))
        for f in os.listdir("solutions"):
            if f.startswith(name + "_best_") and f != f"{name}_best_{cost}.json":
                os.remove(os.path.join("solutions", f))
    return cost


class Snapshot:
    """Sauvegarde/restauration de l'état des antennes touchées."""

    def __init__(self, sol):
        self.sol = sol
        self.saved = {}
        self.created = []

    def touch(self, k):
        if k not in self.saved and k not in self.created:
            a = self.sol.ant[k]
            self.saved[k] = [a[0], a[1], a[2], set(a[3]), list(a[4])]

    def restore(self):
        sol = self.sol
        for k in self.created:
            if k in sol.ant:
                sol.remove(k)
        for k, a in self.saved.items():
            if k in sol.ant:
                sol.remove(k)
            sol.ant[k] = [a[0], a[1], a[2], set(a[3]), list(a[4])]
            sol.agrid[(a[1] // 400, a[2] // 400)].add(k)
            for i in a[3]:
                sol.owner[i] = k


BAL = os.environ.get("PACK") == "bal"


def pack_bal(city, cand, cap, w):
    """Remplissage équilibré : à chaque pas, le bâtiment dont le profil
    (pleines/creuses/nuit) colle le mieux à la capacité restante."""
    R = [cap, cap, cap]
    left = list(cand)
    chosen = []
    gain = 0
    while left:
        best = None
        bs = -1.0
        for i in left:
            p = city.p[i]
            if p[0] > R[0] or p[1] > R[1] or p[2] > R[2]:
                continue
            m = max(p) + 1
            sr = R[0] + R[1] + R[2] + 1
            sc = w[i] * (p[0] * R[0] + p[1] * R[1] + p[2] * R[2]) / (m * sr)
            if sc > bs:
                bs = sc
                best = i
        if best is None:
            break
        p = city.p[best]
        R[0] -= p[0]; R[1] -= p[1]; R[2] -= p[2]
        chosen.append(best)
        gain += w[best]
        left.remove(best)
    return gain, chosen


def repair(sol, freed, region_hosts, rng, noise, w):
    city = sol.city
    free = set(freed)
    created = []
    # 1) glouton local avec antennes neuves
    def evaluate(h, t):
        rad, cap, _, _ = TYPES[t]
        hx, hy = h
        r2 = rad * rad
        cand = [i for i in free if (city.x[i] - hx) ** 2 + (city.y[i] - hy) ** 2 <= r2]
        if not cand:
            return 0, []
        if BAL and len(cand) <= 60:
            return pack_bal(city, cand, cap, w)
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

    # insertion dans les antennes existantes d'abord (ordre aléatoire)
    order = list(free)
    rng.shuffle(order)
    if rng.random() < 0.5:
        order.sort(key=lambda i: -max(city.p[i]))
    for i in order:
        bx, by = city.x[i], city.y[i]
        best = None
        for j in sol.antennas_near(bx, by, 400):
            tj, xj, yj, _, Lj = sol.ant[j]
            rad, cap = TYPES[tj][0], TYPES[tj][1]
            if (xj - bx) ** 2 + (yj - by) ** 2 > rad * rad:
                continue
            if not fits(city, Lj, i, cap):
                continue
            slack = cap - max(Lj[q] + city.p[i][q] for q in range(3))
            if best is None or slack < best[0]:
                best = (slack, j)
        if best is not None and rng.random() < 0.85:
            j = best[1]
            yield_touch(sol, j)
            sol.ant[j][3].add(i)
            sol.owner[i] = j
            for q in range(3):
                sol.ant[j][4][q] += city.p[i][q]
            free.discard(i)

    heap = []
    for h in region_hosts:
        for t in TYPE_NAMES:
            g, _ = evaluate(h, t)
            if g:
                pr = g / city.cost(t, h[0], h[1]) * (1 + noise * rng.random())
                heap.append((-pr, h, t))
    heapq.heapify(heap)
    while free:
        if not heap:
            return None
        negpr, h, t = heapq.heappop(heap)
        g, chosen = evaluate(h, t)
        if not g:
            continue
        pr = g / city.cost(t, h[0], h[1]) * (1 + noise * rng.random())
        if heap and pr < -heap[0][0] - 1e-12:
            heapq.heappush(heap, (-pr, h, t))
            continue
        for i in chosen:
            free.discard(i)
        k = sol.add(t, h[0], h[1], chosen)
        created.append(k)
        heapq.heappush(heap, (-pr, h, t))
    return created


_snap = None


def yield_touch(sol, j):
    if _snap is not None:
        _snap.touch(j)


def run(name, seconds, seed):
    global _snap
    txt = open(os.path.join("datasets", name + ".json")).read()
    city = City(json.loads(txt))
    if os.environ.get("START") == "fresh":
        from solver import greedy, local_search
        sol = Sol(city, greedy(city, random.Random(seed), float(os.environ.get("GNOISE", "0"))))
        local_search(sol, 30, random.Random(seed))
    else:
        sol = Sol(city, load_best(name, city))
    rng = random.Random(seed)
    w = [solo_cost(city.p[i]) for i in range(city.n)]
    cur = sol.total()
    start = cur
    best_cost = cur
    best_json = sol.to_json()
    last_copy = 0
    copy_every = 3 if city.n > 4000 else 0.5
    T0 = float(os.environ.get("T0", "3000"))
    offsite = os.environ.get("OFFSITE", "1") == "1"
    dense = city.n / max(1, (max(city.x) - min(city.x)) * (max(city.y) - min(city.y))) > 1e-4
    T = T0
    t0 = time.time()
    last_save = t0
    it = 0
    acc = 0
    while time.time() - t0 < seconds:
        it += 1
        s = rng.randrange(city.n)
        sx, sy = city.x[s], city.y[s]
        R = rng.choice([200, 300, 400, 500, 700])
        victims = [k for k in sol.antennas_near(sx, sy, R)
                   if (sol.ant[k][1] - sx) ** 2 + (sol.ant[k][2] - sy) ** 2 <= R * R]
        if not victims:
            continue
        if len(victims) > 12:
            victims = rng.sample(victims, 12)
        _snap = Snapshot(sol)
        old_cost = sum(sol.ant_cost(k) for k in victims)
        freed = []
        for k in victims:
            _snap.touch(k)
            freed.extend(sol.ant[k][3])
            sol.remove(k)
        hosts = set()
        for i in freed:
            hosts.update(city.near(city.x[i], city.y[i], 150 if dense else 300))
        for i in rng.sample(freed, min(len(freed), 6 if not dense else 2)):
            hosts.update(city.near(city.x[i], city.y[i], 400))
        if dense and len(hosts) > 600:
            hosts = set(rng.sample(sorted(hosts), 600))
        hosts = {(city.x[h], city.y[h]) for h in hosts}
        # quelques sites hors bâtiment : milieux de paires proches
        if offsite:
            fl = list(freed)
            for _ in range(min(40, len(fl) * 2)):
                a, b = rng.choice(fl), rng.choice(fl)
                if a == b:
                    continue
                d2 = (city.x[a] - city.x[b]) ** 2 + (city.y[a] - city.y[b]) ** 2
                if d2 <= 800 * 800:
                    hosts.add(((city.x[a] + city.x[b]) // 2, (city.y[a] + city.y[b]) // 2))
        created = repair(sol, freed, list(hosts), rng, rng.choice([0, 0.05, 0.15, 0.3]), w)
        if created is None:
            _snap.restore()
            _snap = None
            continue
        _snap.created = created
        # petites améliorations sur les antennes créées
        for k in list(created):
            if k in sol.ant:
                try_resite(sol, k)
        new_cost = sum(sol.ant_cost(k) for k in created if k in sol.ant)
        # les antennes existantes touchées ne changent pas de coût
        delta = new_cost - old_cost
        T = T0 * (1 - (time.time() - t0) / seconds) + 1
        if delta <= 0 or rng.random() < math.exp(-delta / T):
            if delta < 0:
                acc += 1
            cur += delta
            # nettoyage local autour
            for k in list(created):
                if k in sol.ant:
                    _snap = None
                    try_remove(sol, k)
            cur = sol.total() if it % 50 == 0 else cur + 0
            if cur < best_cost - 0 and time.time() - last_copy > copy_every:
                cur = sol.total()
                if cur < best_cost:
                    best_cost = cur
                    best_json = sol.to_json()
                    last_copy = time.time()
        else:
            _snap.restore()
        _snap = None
        if time.time() - last_save > 30:
            cur = sol.total()
            if cur < best_cost:
                best_cost = cur
                best_json = sol.to_json()
            save_json(name, best_json, txt)
            last_save = time.time()
            print(f"{name} it={it} acc={acc} cur={cur:,} best={best_cost:,} T={T:.0f} (début {start:,})", flush=True)
    cur = sol.total()
    if cur < best_cost:
        best_cost = cur
        best_json = sol.to_json()
    save_json(name, best_json, txt)
    print(f"{name} FIN it={it} best={best_cost:,} (début {start:,})", flush=True)


if __name__ == "__main__":
    d = int(sys.argv[1])
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 120
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    run(DATASETS[d - 1], secs, seed)
