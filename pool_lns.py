"""LNS sur un stock de groupes (colonnes) produit par colgen.py.

À chaque tour : on choisit un quartier, on libère les antennes qui n'y couvrent
que des bâtiments du quartier, puis CP-SAT choisit la meilleure combinaison de
groupes du stock (restreints aux bâtiments libérés : un sous-groupe d'un groupe
faisable reste faisable, au même coût). On garde seulement si c'est moins cher.

Usage : NOMIP=1 python3 colgen.py <ville> 30 0   (crée /tmp/cols_<ville>.pkl)
        python3 pool_lns.py <ville> [secondes] [bâtiments par quartier] [graine]
"""
import json
import os
import pickle
import random
import sys
import time

import highspy
import numpy as np
from scipy.spatial import cKDTree

from lns2 import best_file, save_json
from region_sc import solo
from setcover import SPEC, load


def main(n, total, size, seed):
    path, ids, X, P = load(n)
    name = os.path.basename(path)[:-5]
    txt = open(path).read()
    rng = random.Random(seed)
    tree = cKDTree(X)
    onb = {tuple(p) for p in X.tolist()}
    idx = {b: i for i, b in enumerate(ids)}
    pool, _ = pickle.load(open(f'/tmp/cols_{n}.pkl', 'rb'))
    pool = [(tuple(S), c) for S, c in pool.items() if len(S) >= 2]
    by_b = {}
    for k, (S, c) in enumerate(pool):
        for i in S:
            by_b.setdefault(i, []).append(k)
    print(f'stock : {len(pool)} groupes', flush=True)

    def cost_of(a):
        return SPEC[a[0]][2 if (a[1], a[2]) in onb else 3]

    def reload():
        cur = json.load(open(os.path.join('solutions', best_file(name))))['antennas']
        return [(a['type'], a['x'], a['y'], [idx[b] for b in a['buildings']]) for a in cur]

    ants = reload()
    total_cost = sum(cost_of(a) for a in ants)
    print(f'départ {total_cost:,}', flush=True)
    t_end = time.time() + total
    it = 0
    while time.time() < t_end:
        it += 1
        if it % 20 == 0:  # un autre programme a peut-être trouvé mieux
            fresh = reload()
            fc = sum(cost_of(a) for a in fresh)
            if fc < total_cost:
                ants, total_cost = fresh, fc
        _, near = tree.query(X[rng.randrange(len(X))], k=min(size, len(X)))
        region = set(near.tolist())
        victims = [k for k, a in enumerate(ants) if all(i in region for i in a[3])]
        F = [i for k in victims for i in ants[k][3]]
        Fset = set(F)
        old = sum(cost_of(ants[k]) for k in victims)
        cols = {}

        def add(S, c):
            key = frozenset(S)
            if key not in cols or cols[key][0] > c[0]:
                cols[key] = c

        for i in F:
            t = solo(P[i])
            add([i], (SPEC[t][2], t, int(X[i][0]), int(X[i][1])))
        cand = set()
        for i in F:
            cand.update(by_b.get(i, ()))
        for k in cand:
            S, c = pool[k]
            T = [i for i in S if i in Fset]
            if len(T) >= 2:
                add(T, c)
        hint = []
        for k in victims:
            a = ants[k]
            add(a[3], (cost_of(a), a[0], a[1], a[2]))
            hint.append(frozenset(a[3]))
        keys = list(cols)
        hs = set(hint)
        h = highspy.Highs()
        h.setOptionValue('output_flag', False)
        h.setOptionValue('time_limit', float(os.environ.get('TL', 40)))
        h.setOptionValue('threads', 4)
        nc = len(keys)
        h.addVars(nc, np.zeros(nc), np.ones(nc))
        h.changeColsCost(nc, np.arange(nc, dtype=np.int32), np.array([cols[S][0] / 1000.0 for S in keys]))
        h.changeColsIntegrality(nc, np.arange(nc, dtype=np.int32), np.array([highspy.HighsVarType.kInteger] * nc))
        pos = {i: r for r, i in enumerate(F)}
        rows = [[] for _ in F]
        for k, S in enumerate(keys):
            for i in S:
                rows[pos[i]].append(k)
        for r in rows:
            r = np.array(r, dtype=np.int32)
            h.addRow(1.0, highspy.kHighsInf, len(r), r, np.ones(len(r)))
        sol = highspy.HighsSolution()
        sol.col_value = [1.0 if S in hs else 0.0 for S in keys]
        sol.value_valid = True
        h.setSolution(sol)
        h.run()
        xv = h.getSolution().col_value
        new = int(round(h.getInfo().objective_function_value)) * 1000
        if new >= old:
            if True:
                print(f'tour {it}: {len(F)} bât, {len(keys)} groupes, rien (borne {h.getInfo().mip_dual_bound * 1000:,.0f}, avant {old:,})', flush=True)
            continue
        sel = [k for k in range(nc) if xv[k] > 0.5]
        chosen = sorted((keys[k] for k in sel), key=len, reverse=True)
        done, newants = set(), []
        for S in chosen:
            mem = [i for i in S if i not in done]
            if not mem:
                continue
            done.update(mem)
            c, typ, x, y = cols[S]
            if len(mem) == 1 and SPEC[solo(P[mem[0]])][2] < c:
                i = mem[0]
                typ, x, y = solo(P[i]), int(X[i][0]), int(X[i][1])
            newants.append((typ, int(x), int(y), mem))
        vs = set(victims)
        ants = [a for k, a in enumerate(ants) if k not in vs] + newants
        total_cost = sum(cost_of(a) for a in ants)
        out = {'antennas': [{'type': a[0], 'x': a[1], 'y': a[2], 'buildings': [ids[i] for i in a[3]]} for a in ants]}
        r = save_json(name, out, txt)
        print(f'tour {it}: {old:,} -> {new:,}  total {total_cost:,} (vérifié {r})', flush=True)


if __name__ == '__main__':
    main(int(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else 1800,
         int(sys.argv[3]) if len(sys.argv) > 3 else 600,
         int(sys.argv[4]) if len(sys.argv) > 4 else 0)
