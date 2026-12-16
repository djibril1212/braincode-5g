"""Ville entière en couverture d'ensembles (set covering) résolue par MIP.

Idée : on énumère des « colonnes » = (antenne, position, groupe de bâtiments faisable),
on garde seulement les groupes maximaux (si un groupe tient, tout sous-groupe tient aussi),
puis on choisit au moindre coût un ensemble de colonnes qui couvre chaque bâtiment
au moins une fois. Les doublons sont retirés à la fin.

Usage : python3 setcover.py <ville> [secondes] [--offsite]
"""
import itertools
import json
import math
import sys
import time

import numpy as np
from scipy.spatial import cKDTree

import os
from lns2 import save_json

SPEC = {
    'Nano': (50, 200, 5000, 6000),
    'Spot': (100, 800, 15000, 20000),
    'Density': (150, 5000, 30000, 50000),
    'MaxRange': (400, 3500, 40000, 50000),
}


def load(n):
    import glob
    path = glob.glob(f'datasets/{n}_*.json')[0]
    bs = json.load(open(path))['buildings']
    X = np.array([[b['x'], b['y']] for b in bs], dtype=np.int64)
    P = np.array([[b['populationPeakHours'], b['populationOffPeakHours'], b['populationNight']] for b in bs], dtype=np.int64)
    ids = [b['id'] for b in bs]
    return path, ids, X, P


def maximal_subsets(cands, P, cap, limit=4000):
    """Sous-ensembles maximaux de cands dont la charge tient sur les 3 périodes."""
    cands = sorted(cands, key=lambda i: -P[i].max())
    out = []

    def rec(k, cur, load):
        if len(out) >= limit:
            return
        if k == len(cands):
            # maximal ? aucun candidat exclu ne peut être ajouté
            for j in cands:
                if j not in cur and np.all(load + P[j] <= cap):
                    return
            out.append(tuple(sorted(cur)))
            return
        j = cands[k]
        nl = load + P[j]
        if np.all(nl <= cap):
            cur.append(j)
            rec(k + 1, cur, nl)
            cur.pop()
        rec(k + 1, cur, load)

    rec(0, [], np.zeros(3, dtype=np.int64))
    return out


def build_columns(X, P, offsite=False):
    n = len(X)
    tree = cKDTree(X)
    onb = {tuple(p) for p in X.tolist()}
    cols = {}  # frozenset -> (cost, type, x, y)

    def add(members, cost, typ, x, y):
        key = frozenset(members)
        if key not in cols or cols[key][0] > cost:
            cols[key] = (cost, typ, int(x), int(y))

    # 1) seul sur son toit : l'antenne la moins chère qui tient
    for i in range(n):
        m = P[i].max()
        for typ in ('Nano', 'Spot', 'Density', 'MaxRange'):
            r, cap, con, coff = SPEC[typ]
            if m <= cap:
                add([i], con, typ, X[i][0], X[i][1])
                break
    # 2) antenne sur le toit d'un bâtiment h, qui couvre ses voisins
    for typ in ('MaxRange', 'Density', 'Spot'):
        r, cap, con, coff = SPEC[typ]
        nb = tree.query_ball_point(X, r)
        for h in range(n):
            c = [j for j in nb[h]]
            if len(c) < 2:
                continue
            for S in maximal_subsets(c, P, cap):
                if len(S) >= 2:
                    add(S, con, typ, X[h][0], X[h][1])
    # 3) hors bâtiment : centres des cercles passant par deux bâtiments
    if offsite:
        for typ in ('MaxRange', 'Density', 'Spot'):
            r, cap, con, coff = SPEC[typ]
            pairs = tree.query_pairs(2 * r - 1, output_type='ndarray')
            seen = set()
            for a, b in pairs:
                pa, pb = X[a].astype(float), X[b].astype(float)
                mid = (pa + pb) / 2
                d = np.linalg.norm(pb - pa)
                h = math.sqrt(max(0.0, (r - 1.5) ** 2 - (d / 2) ** 2))
                u = (pb - pa) / d
                perp = np.array([-u[1], u[0]])
                for s in (-1, 0, 1):
                    c = mid + s * h * perp
                    cx, cy = int(round(c[0])), int(round(c[1]))
                    if cx < 0 or cy < 0 or (cx, cy) in onb:
                        continue
                    mem = tree.query_ball_point([cx, cy], r)
                    mem = [j for j in mem if (X[j][0] - cx) ** 2 + (X[j][1] - cy) ** 2 <= r * r]
                    if len(mem) < 2:
                        continue
                    key = tuple(sorted(mem))
                    if key in seen:
                        continue
                    seen.add(key)
                    for S in maximal_subsets(mem, P, cap):
                        if len(S) >= 2:
                            add(S, coff, typ, cx, cy)
    return cols


def solve(n, secs=300, offsite=False, hint=True):
    path, ids, X, P = load(n)
    t0 = time.time()
    cols = build_columns(X, P, offsite)
    keys = list(cols)
    print(f'{len(keys)} colonnes en {time.time() - t0:.0f}s', flush=True)

    from ortools.sat.python import cp_model
    m = cp_model.CpModel()
    v = [m.NewBoolVar('') for _ in keys]
    cover = [[] for _ in range(len(X))]
    for k, S in enumerate(keys):
        for i in S:
            cover[i].append(v[k])
    for i in range(len(X)):
        m.AddBoolOr(cover[i])
    m.Minimize(sum(cols[S][0] // 1000 * v[k] for k, S in enumerate(keys)))

    name = os.path.basename(path)[:-5]
    best = sorted(f for f in os.listdir('solutions') if f.startswith(name + '_best_'))
    if hint and best:
        cur = json.load(open(os.path.join('solutions', best[-1])))
        idx = {b: i for i, b in enumerate(ids)}
        onb = {tuple(p) for p in X.tolist()}
        bymem = {}
        for k, S in enumerate(keys):
            for i in S:
                bymem.setdefault(i, []).append(k)
        used = set()
        for a in cur['antennas']:
            S = frozenset(idx[b] for b in a['buildings'])
            c0 = SPEC[a['type']][2 if (a['x'], a['y']) in onb else 3]
            i0 = next(iter(S))
            ok = [k for k in bymem[i0] if S <= keys[k] and cols[keys[k]][0] <= c0]
            if ok:
                used.add(min(ok, key=lambda k: cols[keys[k]][0]))
        for k in range(len(keys)):
            m.AddHint(v[k], k in used)
        print(f'indice : {len(used)}/{len(cur["antennas"])} antennes retrouvées, coût {sum(cols[keys[k]][0] for k in used):,}', flush=True)

    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = secs
    s.parameters.num_workers = 8
    s.parameters.log_search_progress = False

    class CB(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            print(f'  {time.time() - t0:6.0f}s  coût {int(self.ObjectiveValue()) * 1000:,}  borne {int(self.BestObjectiveBound()) * 1000:,}', flush=True)

    st = s.Solve(m, CB())
    print(s.StatusName(st), f'coût {int(s.ObjectiveValue()) * 1000:,}', f'borne {int(s.BestObjectiveBound()) * 1000:,}')
    chosen = [keys[k] for k in range(len(keys)) if s.Value(v[k])]
    done = set()
    ants = []
    for S in sorted(chosen, key=lambda S: -len(S)):
        mem = [i for i in S if i not in done]
        if not mem:
            continue
        done.update(mem)
        cost, typ, x, y = cols[S]
        ants.append({'type': typ, 'x': x, 'y': y, 'buildings': [ids[i] for i in mem]})
    sol = {'antennas': ants}
    save_json(name, sol, open(path).read())
    return sol


if __name__ == '__main__':
    n = int(sys.argv[1])
    secs = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    solve(n, secs, offsite='--offsite' in sys.argv)
