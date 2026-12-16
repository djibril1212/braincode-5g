"""Couverture exacte par quartiers, pour les villes denses (3, 4, 6, 7).

À chaque tour : on prend un grand quartier (quelques centaines de bâtiments),
on libère les antennes qui ne couvrent que des bâtiments du quartier, puis on
génère beaucoup de groupes possibles (colonnes) par remplissages aléatoires
autour de chaque toit, et CP-SAT choisit la meilleure combinaison.
On garde le résultat seulement s'il est moins cher.

Usage : python3 region_sc.py <ville> [secondes au total] [bâtiments par quartier] [graine]
"""
import json
import os
import random
import sys
import time

import numpy as np
from ortools.sat.python import cp_model
from scipy.spatial import cKDTree

from lns2 import best_file, save_json
from setcover import SPEC, load

ORDER = ('Nano', 'Spot', 'Density', 'MaxRange')


def solo(Pi):
    m = Pi.max()
    for t in ORDER:
        if m <= SPEC[t][1]:
            return t
    return None


def gen_columns(F, Fset, X, P, tree, onb, hosts, rng, K):
    """Colonnes pour les bâtiments libérés F, autour des positions hosts."""
    cols = {}

    def add(S, cost, typ, x, y):
        key = frozenset(S)
        if key not in cols or cols[key][0] > cost:
            cols[key] = (cost, typ, x, y)

    for i in F:
        t = solo(P[i])
        add([i], SPEC[t][2], t, int(X[i][0]), int(X[i][1]))
    for (hx, hy) in hosts:
        on = (hx, hy) in onb
        for typ in ('Spot', 'Density', 'MaxRange'):
            r, cap, con, coff = SPEC[typ]
            cost = con if on else coff
            c = [j for j in tree.query_ball_point([hx, hy], r) if j in Fset
                 and (X[j][0] - hx) ** 2 + (X[j][1] - hy) ** 2 <= r * r]
            if len(c) < 2:
                continue
            for k in range(K):
                if k == 0:
                    order = sorted(c, key=lambda j: -P[j].max())
                elif k == 1:
                    order = sorted(c, key=lambda j: (X[j][0] - hx) ** 2 + (X[j][1] - hy) ** 2)
                else:
                    order = c[:]
                    rng.shuffle(order)
                load = np.zeros(3, dtype=np.int64)
                S = []
                for j in order:
                    nl = load + P[j]
                    if np.all(nl <= cap):
                        S.append(j)
                        load = nl
                if len(S) >= 2:
                    add(S, cost, typ, hx, hy)
    return cols


def run(n, total, size, seed):
    path, ids, X, P = load(n)
    name = os.path.basename(path)[:-5]
    txt = open(path).read()
    rng = random.Random(seed)
    tree = cKDTree(X)
    onb = {tuple(p) for p in X.tolist()}
    idx = {b: i for i, b in enumerate(ids)}
    cur = json.load(open(os.path.join('solutions', best_file(name))))['antennas']
    ants = [(a['type'], a['x'], a['y'], [idx[b] for b in a['buildings']]) for a in cur]

    def cost_of(a):
        return SPEC[a[0]][2 if (a[1], a[2]) in onb else 3]

    total_cost = sum(cost_of(a) for a in ants)
    print(f'départ {total_cost:,}', flush=True)
    t_end = time.time() + total
    it = 0
    while time.time() < t_end:
        it += 1
        c = X[rng.randrange(len(X))]
        _, near = tree.query(c, k=min(size, len(X)))
        region = set(near.tolist())
        victims = [k for k, a in enumerate(ants) if all(i in region for i in a[3])]
        F = [i for k in victims for i in ants[k][3]]
        Fset = set(F)
        old = sum(cost_of(ants[k]) for k in victims)
        hosts = {(int(X[i][0]), int(X[i][1])) for i in region}
        hosts |= {(ants[k][1], ants[k][2]) for k in victims}
        cols = gen_columns(F, Fset, X, P, tree, onb, sorted(hosts), rng, K=12)
        # colonnes actuelles (pour l'indice)
        cur_keys = []
        for k in victims:
            key = frozenset(ants[k][3])
            if key not in cols or cols[key][0] > cost_of(ants[k]):
                cols[key] = (cost_of(ants[k]), ants[k][0], ants[k][1], ants[k][2])
            cur_keys.append(key)
        keys = list(cols)
        m = cp_model.CpModel()
        v = [m.NewBoolVar('') for _ in keys]
        cover = {i: [] for i in F}
        for k, S in enumerate(keys):
            for i in S:
                cover[i].append(v[k])
        for i in F:
            m.AddBoolOr(cover[i])
        m.Minimize(sum(cols[S][0] // 1000 * v[k] for k, S in enumerate(keys)))
        ck = set(cur_keys)
        for k, S in enumerate(keys):
            m.AddHint(v[k], S in ck)
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = min(60, max(5, t_end - time.time()))
        s.parameters.num_workers = 8
        st = s.Solve(m)
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            continue
        new = int(s.ObjectiveValue()) * 1000
        print(f'tour {it}: {len(F)} bât, {len(keys)} colonnes, {old:,} -> {new:,} ({s.StatusName(st)})', flush=True)
        if new < old:
            chosen = sorted((keys[k] for k in range(len(keys)) if s.Value(v[k])), key=len, reverse=True)
            done = set()
            newants = []
            for S in chosen:
                mem = [i for i in S if i not in done]
                if not mem:
                    continue
                done.update(mem)
                cst, typ, x, y = cols[S]
                if len(mem) < len(S):  # groupe réduit : antenne solo moins chère possible
                    if len(mem) == 1 and SPEC[solo(P[mem[0]])][2] < cst:
                        i = mem[0]
                        typ, x, y = solo(P[i]), int(X[i][0]), int(X[i][1])
                newants.append((typ, int(x), int(y), mem))
            vs = set(victims)
            ants = [a for k, a in enumerate(ants) if k not in vs] + newants
            total_cost = sum(cost_of(a) for a in ants)
            out = {'antennas': [{'type': a[0], 'x': a[1], 'y': a[2], 'buildings': [ids[i] for i in a[3]]} for a in ants]}
            r = save_json(name, out, txt)
            print(f'   => total {total_cost:,} (vérifié {r:,})' if r else '   => INVALIDE', flush=True)


if __name__ == '__main__':
    n = int(sys.argv[1])
    run(n, float(sys.argv[2]) if len(sys.argv) > 2 else 600,
        int(sys.argv[3]) if len(sys.argv) > 3 else 400,
        int(sys.argv[4]) if len(sys.argv) > 4 else 0)
