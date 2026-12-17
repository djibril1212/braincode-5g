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

from ortools.sat.python import cp_model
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
        m = cp_model.CpModel()
        v = [m.NewBoolVar('') for _ in keys]
        cover = {i: [] for i in F}
        for k, S in enumerate(keys):
            for i in S:
                cover[i].append(v[k])
        for i in F:
            m.AddBoolOr(cover[i])
        m.Minimize(sum(cols[S][0] // 1000 * v[k] for k, S in enumerate(keys)))
        hs = set(hint)
        for k, S in enumerate(keys):
            m.AddHint(v[k], S in hs)
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = 30
        s.parameters.num_workers = 2
        st = s.Solve(m)
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            continue
        new = int(s.ObjectiveValue()) * 1000
        if new >= old:
            if it % 5 == 0:
                print(f'tour {it}: {len(F)} bât, {len(keys)} groupes, rien ({s.StatusName(st)})', flush=True)
            continue
        chosen = sorted((keys[k] for k in range(len(keys)) if s.Value(v[k])), key=len, reverse=True)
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
