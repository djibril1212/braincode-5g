"""LNS avec réoptimisation exacte locale (CP-SAT d'OR-Tools).

À chaque itération : on retire les antennes d'une petite zone, puis on
résout exactement le placement optimal pour les bâtiments libérés
(sites candidats = bâtiments de la zone + positions des antennes retirées
+ quelques points hors bâtiment), en autorisant aussi l'ajout de
bâtiments aux antennes voisines conservées dans leur capacité restante.

Usage : python ilp_lns.py <numéro dataset> [secondes] [graine]
Dépendance : pip install ortools
"""
import json
import os
import random
import sys
import time

from ortools.sat.python import cp_model

from solver import City, Sol, TYPES, TYPE_NAMES, DATASETS
from lns2 import load_best, save_json


def region_problem(sol, victims, rng, max_sites=120, offsite=True):
    city = sol.city
    freed = []
    for k in victims:
        freed.extend(sol.ant[k][3])
    fset = set(freed)
    # sites candidats
    sites = set()
    for k in victims:
        sites.add((sol.ant[k][1], sol.ant[k][2]))
    near_b = set()
    for i in freed:
        near_b.update(city.near(city.x[i], city.y[i], 150))
    near_b = sorted(near_b)
    if len(near_b) > max_sites:
        near_b = rng.sample(near_b, max_sites)
    for h in near_b:
        sites.add((city.x[h], city.y[h]))
    if offsite and len(freed) > 1:
        for _ in range(min(30, len(freed) * 2)):
            a, b = rng.sample(freed, 2)
            if (city.x[a] - city.x[b]) ** 2 + (city.y[a] - city.y[b]) ** 2 <= 300 * 300:
                p = ((city.x[a] + city.x[b]) // 2, (city.y[a] + city.y[b]) // 2)
                sites.add(p)
    # options (site, type) -> bâtiments couverts
    opts = []
    for (sx, sy) in sites:
        for t in TYPE_NAMES:
            rad = TYPES[t][0]
            r2 = rad * rad
            cov = [i for i in freed if (city.x[i] - sx) ** 2 + (city.y[i] - sy) ** 2 <= r2]
            if cov:
                opts.append((sx, sy, t, cov, city.cost(t, sx, sy)))
    # antennes voisines conservées, avec capacité restante
    neigh = {}
    vset = set(victims)
    for i in freed:
        for j in sol.antennas_near(city.x[i], city.y[i], 400):
            if j in vset:
                continue
            tj, xj, yj, _, Lj = sol.ant[j]
            rad, cap = TYPES[tj][0], TYPES[tj][1]
            if (xj - city.x[i]) ** 2 + (yj - city.y[i]) ** 2 <= rad * rad:
                neigh.setdefault(j, []).append(i)
    return freed, opts, neigh


def solve_region(sol, freed, opts, neigh, old_cost, time_limit, victims):
    city = sol.city
    m = cp_model.CpModel()
    y = [m.NewBoolVar("") for _ in opts]
    xs = {i: [] for i in freed}
    caps = []
    for o, (sx, sy, t, cov, c) in enumerate(opts):
        cap = TYPES[t][1]
        vs = []
        for i in cov:
            v = m.NewBoolVar("")
            m.AddImplication(v, y[o])
            xs[i].append((v, ("new", o)))
            vs.append((v, i))
        for q in range(3):
            m.Add(sum(city.p[i][q] * v for v, i in vs) <= cap * y[o])
    for j, blds in neigh.items():
        tj = sol.ant[j][0]
        cap = TYPES[tj][1]
        L = sol.ant[j][4]
        vs = []
        for i in blds:
            v = m.NewBoolVar("")
            xs[i].append((v, ("old", j)))
            vs.append((v, i))
        for q in range(3):
            m.Add(sum(city.p[i][q] * v for v, i in vs) <= cap - L[q])
    for i in freed:
        if not xs[i]:
            return None
        m.AddExactlyOne(v for v, _ in xs[i])
    m.Add(sum(c * y[o] for o, (_, _, _, _, c) in enumerate(opts)) <= old_cost)
    m.Minimize(sum(c * y[o] for o, (_, _, _, _, c) in enumerate(opts)))
    # indice : la solution actuelle
    cur = {}
    for k in victims:
        t, x, yy, b, _ = sol.ant[k]
        cur[(x, yy, t)] = set(b)
    for o, (sx, sy, t, cov, c) in enumerate(opts):
        m.AddHint(y[o], 1 if (sx, sy, t) in cur else 0)
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = time_limit
    s.parameters.num_workers = 1
    st = s.Solve(m)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    obj = int(round(s.ObjectiveValue()))
    if obj >= old_cost:
        return None
    new = {}
    add_old = {}
    for i in freed:
        for v, (kind, ref) in xs[i]:
            if s.Value(v):
                if kind == "new":
                    new.setdefault(ref, []).append(i)
                else:
                    add_old.setdefault(ref, []).append(i)
                break
    return obj, new, add_old


def run(name, seconds, seed):
    txt = open(os.path.join("datasets", name + ".json")).read()
    city = City(json.loads(txt))
    sol = Sol(city, load_best(name, city))
    rng = random.Random(seed)
    start = sol.total()
    cur = start
    t0 = time.time()
    last = t0
    it = acc = 0
    target = int(os.environ.get("TARGET", "35"))
    while time.time() - t0 < seconds:
        it += 1
        s = rng.randrange(city.n)
        sx, sy = city.x[s], city.y[s]
        cand = sorted(sol.antennas_near(sx, sy, 800),
                      key=lambda k: (sol.ant[k][1] - sx) ** 2 + (sol.ant[k][2] - sy) ** 2)
        victims = []
        nb = 0
        for k in cand:
            if nb >= target:
                break
            victims.append(k)
            nb += len(sol.ant[k][3])
        if not victims:
            continue
        old_cost = sum(sol.ant_cost(k) for k in victims)
        freed, opts, neigh = region_problem(sol, victims, rng)
        res = solve_region(sol, freed, opts, neigh, old_cost,
                           float(os.environ.get("TL", "3")), victims)
        if res is None:
            continue
        obj, new, add_old = res
        for k in victims:
            sol.remove(k)
        for o, blds in new.items():
            sx2, sy2, t, _, _ = opts[o]
            sol.add(t, sx2, sy2, blds)
        for j, blds in add_old.items():
            a = sol.ant[j]
            for i in blds:
                a[3].add(i)
                sol.owner[i] = j
                for q in range(3):
                    a[4][q] += city.p[i][q]
        cur -= old_cost - obj
        acc += 1
        if time.time() - last > 30:
            cur = sol.total()
            save_json(name, sol.to_json(), txt)
            last = time.time()
            print(f"{name} it={it} acc={acc} cost={cur:,} (début {start:,})", flush=True)
    cur = sol.total()
    save_json(name, sol.to_json(), txt)
    print(f"{name} FIN it={it} acc={acc} cost={cur:,} (début {start:,})", flush=True)


if __name__ == "__main__":
    d = int(sys.argv[1])
    run(DATASETS[d - 1], float(sys.argv[2]) if len(sys.argv) > 2 else 120,
        int(sys.argv[3]) if len(sys.argv) > 3 else 0)
