"""Réoptimisation exacte de quartiers avec CP-SAT (LNS).

À chaque tour : on libère les K antennes les plus proches d'un point tiré au hasard. CP-SAT choisit
en même temps les toits (et quelques points hors bâtiment), les types d'antenne et le rattachement
de chaque bâtiment libéré, qui peut aussi aller dans la capacité restante d'une antenne voisine
conservée. La solution actuelle sert d'indice ; on remplace le quartier seulement si c'est moins cher.
Chaque tour relit solutions/ si un autre programme a trouvé mieux.

Usage : python3 region_cp.py <ville> [secondes] [K antennes] [secondes par quartier] [workers] [graine]
"""
import fcntl
import glob
import json
import math
import os
import random
import sys
import time

import numpy as np
from ortools.sat.python import cp_model
from scipy.spatial import cKDTree

from lns2 import best_file, save_json

# nom, portée, capacité, coût sur bâtiment, coût hors bâtiment
SPEC = [('Nano', 50, 200, 5000, 6000), ('Spot', 100, 800, 15000, 20000),
        ('Density', 150, 5000, 30000, 50000), ('MaxRange', 400, 3500, 40000, 50000)]
TN = [s[0] for s in SPEC]


def main(n, total, K, tl, workers, seed):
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

    def cost(t, x, y):
        return SPEC[t][3] if (x, y) in onb else SPEC[t][4]

    def reload():
        f = best_file(name)
        cur = json.load(open(os.path.join('solutions', f)))['antennas']
        return [[TN.index(a['type']), a['x'], a['y'], [idx[b] for b in a['buildings']]] for a in cur]

    def total_cost(ants):
        return sum(cost(a[0], a[1], a[2]) for a in ants)

    ants = reload()
    cur = total_cost(ants)
    print(f'{name} départ {cur:,}', flush=True)
    t_end = time.time() + total
    it = wins = 0
    while time.time() < t_end:
        it += 1
        f = best_file(name)
        fc = int(f.rsplit('_', 1)[1].split('.')[0])
        if fc < cur:
            ants, cur = reload(), fc
        A = np.array([[a[1], a[2]] for a in ants], dtype=np.int64)
        atree = cKDTree(A)
        c0 = X[rng.randrange(len(X))]
        _, near = atree.query(c0, k=min(K, len(ants)))
        region = set(np.atleast_1d(near).tolist())
        F = [i for k in region for i in ants[k][3]]
        if len(F) < 2:
            continue
        old = sum(cost(*ants[k][:3]) for k in region)
        Fa = X[F]
        ftree = cKDTree(Fa)

        # antennes voisines conservées : capacité restante
        load = {}
        fixed_opts = {}  # antenne -> bâtiments libérés à portée
        for k in set(sum((atree.query_ball_point(X[i], 400) for i in F), [])):
            if k in region:
                continue
            t, x, y, mem = ants[k]
            r = SPEC[t][1]
            cand = [i for i in ftree.query_ball_point([x, y], r)]
            cand = [F[j] for j in cand if (X[F[j]][0] - x) ** 2 + (X[F[j]][1] - y) ** 2 <= r * r]
            if cand:
                fixed_opts[k] = cand
                load[k] = P[mem].sum(axis=0) if mem else np.zeros(3, dtype=np.int64)

        # sites candidats : toits proches, positions actuelles, quelques points hors bâtiment
        sites = set()
        for j in btree.query_ball_point(Fa, 150):
            for s in j:
                sites.add((int(X[s][0]), int(X[s][1])))
        for k in region:
            sites.add((ants[k][1], ants[k][2]))
        for _ in range(min(150, len(F) * 2)):
            a, b = rng.sample(range(len(F)), 2)
            pa, pb = Fa[a].astype(float), Fa[b].astype(float)
            d = float(np.hypot(*(pb - pa)))
            for t in (2, 3):
                r = SPEC[t][1]
                if d == 0 or d > 2 * r - 2:
                    continue
                h = math.sqrt(max(0.0, (r - 1.5) ** 2 - (d / 2) ** 2))
                u = (pb - pa) / d
                for sgn in (-1, 1):
                    c = (pa + pb) / 2 + sgn * h * np.array([-u[1], u[0]])
                    sites.add((int(round(c[0])), int(round(c[1]))))
        opts = {}  # (t, membres couverts) -> (coût, x, y), on garde le moins cher
        for (x, y) in sites:
            for t in range(4):
                r = SPEC[t][1]
                cov = [F[j] for j in ftree.query_ball_point([x, y], r)
                       if (X[F[j]][0] - x) ** 2 + (X[F[j]][1] - y) ** 2 <= r * r]
                if not cov:
                    continue
                key = (t, frozenset(cov))
                c = cost(t, x, y)
                if key not in opts or opts[key][0] > c:
                    opts[key] = (c, x, y)
        keys = list(opts)

        m = cp_model.CpModel()
        cover = {i: [] for i in F}
        yv, xv = [], []
        for o, (t, cov) in enumerate(keys):
            y = m.NewBoolVar('')
            yv.append(y)
            xs = {}
            for i in cov:
                v = m.NewBoolVar('')
                m.AddImplication(v, y)
                xs[i] = v
                cover[i].append(v)
            xv.append(xs)
            cap = SPEC[t][2]
            for d in range(3):
                if sum(int(P[i][d]) for i in cov) > cap:
                    m.Add(sum(int(P[i][d]) * v for i, v in xs.items()) <= cap * y)
        zv = {}
        for k, cand in fixed_opts.items():
            cap = SPEC[ants[k][0]][2]
            zs = {}
            for i in cand:
                if np.all(load[k] + P[i] <= cap):
                    v = m.NewBoolVar('')
                    zs[i] = v
                    cover[i].append(v)
            if not zs:
                continue
            zv[k] = zs
            for d in range(3):
                rest = int(cap - load[k][d])
                if sum(int(P[i][d]) for i in zs) > rest:
                    m.Add(sum(int(P[i][d]) * v for i, v in zs.items()) <= rest)
        for i in F:
            m.AddExactlyOne(cover[i])
        m.Minimize(sum(opts[keys[o]][0] // 1000 * yv[o] for o in range(len(keys))))

        # indice : la solution actuelle du quartier
        hint_y, hint_x = set(), set()
        for k in region:
            t, x, y, mem = ants[k]
            r = SPEC[t][1]
            cov = frozenset(F[j] for j in ftree.query_ball_point([x, y], r)
                            if (X[F[j]][0] - x) ** 2 + (X[F[j]][1] - y) ** 2 <= r * r)
            o = keys.index((t, cov))
            hint_y.add(o)
            for i in mem:
                hint_x.add((o, i))
        for o in range(len(keys)):
            m.AddHint(yv[o], o in hint_y)
            for i, v in xv[o].items():
                m.AddHint(v, (o, i) in hint_x)
        for k, zs in zv.items():
            for v in zs.values():
                m.AddHint(v, False)

        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = tl
        s.parameters.num_workers = workers
        s.parameters.random_seed = rng.randrange(1 << 30)
        st = s.Solve(m)
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            continue
        new = int(s.ObjectiveValue()) * 1000
        if new >= old:
            if it % 10 == 0:
                print(f'  tour {it}: {len(F)} bât, {len(keys)} options, rien ({old:,}, borne {int(s.BestObjectiveBound()) * 1000:,})', flush=True)
            continue
        newants = []
        for o, (t, cov) in enumerate(keys):
            if s.Value(yv[o]):
                mem = [i for i, v in xv[o].items() if s.Value(v)]
                if mem:
                    c, x, y = opts[(t, cov)]
                    newants.append([t, x, y, mem])
        extra = {k: [i for i, v in zs.items() if s.Value(v)] for k, zs in zv.items()}
        kept = []
        for k, a in enumerate(ants):
            if k in region:
                continue
            if extra.get(k):
                a = [a[0], a[1], a[2], a[3] + extra[k]]
            kept.append(a)
        cand_ants = kept + newants
        out = {'antennas': [{'type': TN[a[0]], 'x': a[1], 'y': a[2], 'buildings': [ids[i] for i in a[3]]}
                            for a in cand_ants]}
        with open(f'logs/.{name}.lock', 'w') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            r = save_json(name, out, txt)
        if r is None:
            print('  solution invalide, ignorée', flush=True)
            continue
        ants, cur = cand_ants, total_cost(cand_ants)
        wins += 1
        print(f'  tour {it}: {len(F)} bât, quartier {old:,} -> {new:,}  total {cur:,} (vérifié {r:,})', flush=True)
    print(f'{name} fin {cur:,}  tours {it}  gains {wins}', flush=True)


if __name__ == '__main__':
    a = sys.argv
    main(int(a[1]), float(a[2]) if len(a) > 2 else 600, int(a[3]) if len(a) > 3 else 20,
         float(a[4]) if len(a) > 4 else 20, int(a[5]) if len(a) > 5 else 4, int(a[6]) if len(a) > 6 else 0)
