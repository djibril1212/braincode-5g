"""Suppression d'antennes guidée par LP, ville entière, emplacements fixes.

Pour une antenne X : la LP d'affectation (bâtiments fractionnables) sans X cherche la redistribution
qui déplace le moins de bâtiments possible ; elle trouve les longues chaînes de déplacements qui font
glisser la charge vers les antennes qui ont de la place. Les bâtiments affectés entièrement par la LP
sont fixés ; ceux qui restent fractionnés (peu nombreux) sont affectés par CP-SAT dans la capacité
restante. Si ça marche, X est supprimée (vérifiée par score_function, puis enregistrée).

Usage : python3 lp_gap.py <ville> [secondes] [graine] [secondes CP-SAT]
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
from scipy.optimize import linprog
from scipy.sparse import csr_matrix

from lns2 import best_file, save_json

SPEC = {'Nano': (50, 200, 5000, 6000), 'Spot': (100, 800, 15000, 20000),
        'Density': (150, 5000, 30000, 50000), 'MaxRange': (400, 3500, 40000, 50000)}


def main(nc, total, seed, tl):
    rng = random.Random(seed)
    path = glob.glob(f'datasets/{nc}_*.json')[0]
    name = os.path.basename(path)[:-5]
    txt = open(path).read()
    bs = json.loads(txt)['buildings']
    ids = [b['id'] for b in bs]
    idx = {b: i for i, b in enumerate(ids)}
    X = np.array([[b['x'], b['y']] for b in bs], dtype=np.int64)
    P = np.array([[b['populationPeakHours'], b['populationOffPeakHours'], b['populationNight']] for b in bs], dtype=np.int64)
    n = len(X)
    onb = {tuple(p) for p in X.tolist()}

    def cost(a):
        return SPEC[a['type']][2 if (a['x'], a['y']) in onb else 3]

    def load_state():
        ants = json.load(open(os.path.join('solutions', best_file(name))))['antennas']
        ants = [{'type': a['type'], 'x': a['x'], 'y': a['y'], 'mem': [idx[b] for b in a['buildings']]} for a in ants]
        pairs = []
        for a, A in enumerate(ants):
            r, cap = SPEC[A['type']][0], SPEC[A['type']][1]
            d2 = (X[:, 0] - A['x']) ** 2 + (X[:, 1] - A['y']) ** 2
            for i in np.nonzero(d2 <= r * r)[0]:
                if P[i].max() <= cap:
                    pairs.append((int(i), a))
        return ants, np.array(pairs, dtype=np.int64), sum(cost(a) for a in ants)

    ants, pairs, cur = load_state()
    print(f'{name} départ {cur:,}  ({len(ants)} antennes, {len(pairs)} liaisons)', flush=True)
    t_end = time.time() + total
    tried = set()
    stats = {'lp_impossible': 0, 'cp_echec': 0, 'gagne': 0}
    while time.time() < t_end:
        fc = int(best_file(name).rsplit('_', 1)[1].split('.')[0])
        if fc < cur:
            ants, pairs, cur = load_state()
            tried.clear()
        m = len(ants)
        asg = np.full(n, -1)
        for a, A in enumerate(ants):
            asg[A['mem']] = a
        todo = [a for a in range(m) if (ants[a]['x'], ants[a]['y'], len(ants[a]['mem'])) not in tried]
        if not todo:
            print('toutes les antennes ont été essayées', flush=True)
            break
        k = rng.choice(todo)
        tried.add((ants[k]['x'], ants[k]['y'], len(ants[k]['mem'])))
        keep = pairs[:, 1] != k
        pr = pairs[keep]
        v = len(pr)
        # LP : chaque bâtiment exactement une fois, capacités sur 3 périodes, coût 1 par bâtiment déplacé
        Aeq = csr_matrix((np.ones(v), (pr[:, 0], np.arange(v))), shape=(n, v))
        rows = np.concatenate([pr[:, 1] * 3 + d for d in range(3)])
        cols = np.concatenate([np.arange(v)] * 3)
        vals = np.concatenate([P[pr[:, 0], d] for d in range(3)]).astype(float)
        Aub = csr_matrix((vals, (rows, cols)), shape=(3 * m, v))
        bub = np.array([SPEC[a['type']][1] for a in ants for _ in range(3)], float)
        c = (asg[pr[:, 0]] != pr[:, 1]).astype(float)
        r = linprog(c, A_ub=Aub, b_ub=bub, A_eq=Aeq, b_eq=np.ones(n), bounds=(0, 1), method='highs-ds')
        if r.status != 0:
            stats['lp_impossible'] += 1
            continue
        xv = r.x
        # bâtiments affectés entièrement → fixés ; les autres → CP-SAT
        fixed = np.full(n, -1)
        full = xv > 1 - 1e-6
        fixed[pr[full, 0]] = pr[full, 1]
        F = [i for i in range(n) if fixed[i] < 0]
        moved = int(np.sum((fixed >= 0) & (fixed != asg)))
        ok = False
        for grow in range(3):
            res = np.array([[SPEC[a['type']][1]] * 3 for a in ants], dtype=np.int64)
            for i in range(n):
                if fixed[i] >= 0:
                    res[fixed[i]] -= P[i]
            if np.any(res < 0):
                break
            md = cp_model.CpModel()
            opts = {i: [] for i in F}
            by_a = {}
            for (i, a) in pr:
                if i in opts:
                    vv = md.NewBoolVar('')
                    opts[i].append((a, vv))
                    by_a.setdefault(a, []).append((i, vv))
            if any(not o for o in opts.values()):
                break
            for i, o in opts.items():
                md.AddExactlyOne([vv for _, vv in o])
                # indice : la plus grosse part LP
            for a, lst in by_a.items():
                for d in range(3):
                    md.Add(sum(int(P[i][d]) * vv for i, vv in lst) <= int(res[a][d]))
            s = cp_model.CpSolver()
            s.parameters.max_time_in_seconds = tl
            s.parameters.num_workers = 2
            st = s.Solve(md)
            if st in (cp_model.FEASIBLE, cp_model.OPTIMAL):
                for i, o in opts.items():
                    for a, vv in o:
                        if s.Value(vv):
                            fixed[i] = a
                ok = True
                break
            # échec : on libère aussi les bâtiments des antennes concernées
            touched = set(a for a in by_a)
            for i in range(n):
                if fixed[i] in touched and fixed[i] != k:
                    fixed[i] = -1
            F = [i for i in range(n) if fixed[i] < 0]
            if len(F) > 3000:
                break
        if not ok:
            stats['cp_echec'] += 1
            print(f'  antenne {k} : LP faisable ({moved} déplacés) mais pas d\'affectation entière trouvée', flush=True)
            continue
        new = []
        for a, A in enumerate(ants):
            if a == k:
                continue
            mem = [int(i) for i in np.nonzero(fixed == a)[0]]
            if mem:
                new.append({'type': A['type'], 'x': int(A['x']), 'y': int(A['y']), 'buildings': [ids[i] for i in mem]})
        with open(f'logs/.{name}.lock', 'w') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            rc = save_json(name, {'antennas': new}, txt)
        if rc is None:
            print('  solution invalide, ignorée', flush=True)
            continue
        stats['gagne'] += 1
        ants, pairs, cur = load_state()
        tried.clear()
        print(f'  antenne {k} supprimée ({moved} bâtiments déplacés) : total {rc:,}  [{stats}]', flush=True)
    print(f'{name} fin {cur:,}  {stats}', flush=True)


if __name__ == '__main__':
    a = sys.argv
    main(int(a[1]), float(a[2]) if len(a) > 2 else 3600, int(a[3]) if len(a) > 3 else 0,
         float(a[4]) if len(a) > 4 else 20)
