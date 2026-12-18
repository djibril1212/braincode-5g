"""Suppression exacte d'antennes à emplacements fixes (CP-SAT).

Pour une antenne X : on libère les bâtiments de X et de toutes les antennes à moins de R de X, puis
CP-SAT cherche une affectation de ces bâtiments aux antennes voisines (types inchangés ; avec K > 0,
chaque voisine peut aussi se déplacer sur l'un de K toits à moins de M de sa position)
qui respecte portée et capacité sur les 3 périodes. Si elle existe, X est supprimée. On passe ainsi
en revue toutes les antennes (ordre aléatoire), en relisant solutions/ si un autre programme a trouvé mieux.

Usage : python3 gap_cp.py <ville> [secondes] [R] [secondes par essai] [graine] [K toits alternatifs] [M distance max]
"""
import fcntl
import glob
import json
import os
import random
import sys
import time

import numpy as np
from ortools.sat.python import cp_model
from scipy.spatial import cKDTree

from lns2 import best_file, save_json

SPEC = {'Nano': (50, 200, 5000, 6000), 'Spot': (100, 800, 15000, 20000),
        'Density': (150, 5000, 30000, 50000), 'MaxRange': (400, 3500, 40000, 50000)}


def main(n, total, R, tl, seed, K, M):
    rng = random.Random(seed)
    path = glob.glob(f'datasets/{n}_*.json')[0]
    name = os.path.basename(path)[:-5]
    txt = open(path).read()
    bs = json.loads(txt)['buildings']
    ids = [b['id'] for b in bs]
    idx = {b: i for i, b in enumerate(ids)}
    X = np.array([[b['x'], b['y']] for b in bs], dtype=np.int64)
    P = np.array([[b['populationPeakHours'], b['populationOffPeakHours'], b['populationNight']] for b in bs], dtype=np.int64)
    onb = {tuple(p) for p in X.tolist()}
    btree = cKDTree(X)

    def cost(a):
        return SPEC[a[0]][2 if (a[1], a[2]) in onb else 3]

    def reload():
        cur = json.load(open(os.path.join('solutions', best_file(name))))['antennas']
        return [[a['type'], a['x'], a['y'], [idx[b] for b in a['buildings']]] for a in cur]

    ants = reload()
    cur = sum(cost(a) for a in ants)
    print(f'{name} départ {cur:,}  ({len(ants)} antennes)', flush=True)
    t_end = time.time() + total
    tried = set()
    tries = wins = infeas = unknown = 0
    while time.time() < t_end:
        fc = int(best_file(name).rsplit('_', 1)[1].split('.')[0])
        if fc < cur:
            ants, cur = reload(), fc
            tried.clear()
        A = np.array([[a[1], a[2]] for a in ants])
        tree = cKDTree(A)
        todo = [k for k in range(len(ants)) if (ants[k][1], ants[k][2], len(ants[k][3])) not in tried]
        if not todo:
            print('toutes les antennes ont été essayées, on recommence avec un rayon plus grand', flush=True)
            R = int(R * 1.3)
            tried.clear()
            continue
        k = rng.choice(todo)
        tried.add((ants[k][1], ants[k][2], len(ants[k][3])))
        nb = [a for a in tree.query_ball_point(A[k], R) if a != k]
        if not nb:
            continue
        F = list(ants[k][3]) + [i for a in nb for i in ants[a][3]]
        m = cp_model.CpModel()
        xs = {}
        by_a = {a: [] for a in nb}
        # emplacements possibles de chaque antenne voisine : l'actuel + K toits à moins de M
        sites = {}
        zv = {}
        for a in nb:
            t, x, y, _ = ants[a]
            cand = [(x, y)]
            if K > 0:
                near = btree.query_ball_point([x, y], M)
                rng.shuffle(near)
                for j in near[:K]:
                    p = (int(X[j][0]), int(X[j][1]))
                    if p != (x, y):
                        cand.append(p)
            sites[a] = cand
            zv[a] = [m.NewBoolVar('') for _ in cand]
            m.AddExactlyOne(zv[a])
        ok = True
        for i in F:
            opts = []
            for a in nb:
                t = ants[a][0]
                r = SPEC[t][0]
                if not np.all(P[i] <= SPEC[t][1]):
                    continue
                cov = [zv[a][q] for q, (x, y) in enumerate(sites[a]) if (X[i][0] - x) ** 2 + (X[i][1] - y) ** 2 <= r * r]
                if not cov:
                    continue
                v = m.NewBoolVar('')
                if len(cov) < len(sites[a]):
                    m.AddBoolOr(cov).OnlyEnforceIf(v)
                xs[(i, a)] = v
                opts.append(v)
                by_a[a].append((i, v))
            if not opts:
                ok = False
                break
            m.AddExactlyOne(opts)
        if not ok:
            continue
        for a in nb:
            m.AddHint(zv[a][0], True)
            for q in range(1, len(zv[a])):
                m.AddHint(zv[a][q], False)
        for a, lst in by_a.items():
            cap = SPEC[ants[a][0]][1]
            for d in range(3):
                m.Add(sum(int(P[i][d]) * v for i, v in lst) <= cap)
        for a in nb:
            for i in ants[a][3]:
                if (i, a) in xs:
                    m.AddHint(xs[(i, a)], True)
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = tl
        s.parameters.num_workers = 1
        s.parameters.random_seed = rng.randrange(1 << 30)
        st = s.Solve(m)
        tries += 1
        if st == cp_model.INFEASIBLE:
            infeas += 1
        elif st != cp_model.FEASIBLE and st != cp_model.OPTIMAL:
            unknown += 1
        if tries % 25 == 0:
            print(f'  {tries} essais : {wins} suppressions, {infeas} impossibles, {unknown} sans réponse (R={R})', flush=True)
        if st not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            continue
        new = []
        for a_i, a in enumerate(ants):
            if a_i == k:
                continue
            if a_i in by_a:
                mem = [i for i, v in by_a[a_i] if s.Value(v)]
                q = next(q for q in range(len(zv[a_i])) if s.Value(zv[a_i][q]))
                x, y = sites[a_i][q]
                new.append([a[0], x, y, mem])
            else:
                new.append(a)
        new = [a for a in new if a[3]]
        out = {'antennas': [{'type': a[0], 'x': int(a[1]), 'y': int(a[2]), 'buildings': [ids[i] for i in a[3]]} for a in new]}
        with open(f'logs/.{name}.lock', 'w') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            r = save_json(name, out, txt)
        if r is None:
            print('  solution invalide, ignorée', flush=True)
            continue
        ants, cur = new, sum(cost(a) for a in new)
        wins += 1
        tried.clear()
        print(f'  antenne supprimée ({len(F)} bâtiments, {len(nb)} voisines) : total {cur:,} (vérifié {r:,})', flush=True)
    print(f'{name} fin {cur:,}  essais {tries}  suppressions {wins}', flush=True)


if __name__ == '__main__':
    a = sys.argv
    main(int(a[1]), float(a[2]) if len(a) > 2 else 3600, int(a[3]) if len(a) > 3 else 450,
         float(a[4]) if len(a) > 4 else 10, int(a[5]) if len(a) > 5 else 0,
         int(a[6]) if len(a) > 6 else 0, int(a[7]) if len(a) > 7 else 100)
