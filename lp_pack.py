"""Suppression d'antennes : LP ville entière (gros œuvre) + file d'éjection de pack (finitions).

Pour une antenne X : la LP d'affectation sans X (bâtiments fractionnables, emplacements fixes) trouve
les longs transports de charge en déplaçant le moins de bâtiments possible. On applique ses
affectations entières ; les bâtiments fractionnés vont dans leur antenne principale s'il reste la place,
sinon ils restent en attente. pack place ensuite ceux en attente par éjections (budget = coût de X),
puis continue d'optimiser quelques secondes. Si ça marche : vérifié par score_function et enregistré.

Usage : python3 lp_pack.py <ville> [secondes] [graine] [secondes de pack par essai]
"""
import fcntl
import glob
import json
import os
import random
import subprocess
import sys
import time

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix

from lns2 import best_file, save_json

SPEC = {'Nano': (50, 200, 5000, 6000), 'Spot': (100, 800, 15000, 20000),
        'Density': (150, 5000, 30000, 50000), 'MaxRange': (400, 3500, 40000, 50000)}
TYPES = ['Nano', 'Spot', 'Density', 'MaxRange']


def main(nc, total, seed, psecs):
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
    head = f'{n}\n' + ''.join(f"{b['x']} {b['y']} {b['populationPeakHours']} {b['populationOffPeakHours']} {b['populationNight']}\n" for b in bs)
    os.makedirs('logs', exist_ok=True)
    fin, fout = f'logs/lppack_{name}_{seed}.in', f'logs/lppack_{name}_{seed}.out'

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
    print(f'{name} départ {cur:,}', flush=True)
    t_end = time.time() + total
    tried = set()
    st = {'lp_impossible': 0, 'repar_echec': 0, 'gagne': 0}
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
            print('toutes les antennes ont été essayées, on recommence', flush=True)
            tried.clear()
            continue
        k = rng.choice(todo)
        tried.add((ants[k]['x'], ants[k]['y'], len(ants[k]['mem'])))
        pr = pairs[pairs[:, 1] != k]
        v = len(pr)
        Aeq = csr_matrix((np.ones(v), (pr[:, 0], np.arange(v))), shape=(n, v))
        rows = np.concatenate([pr[:, 1] * 3 + d for d in range(3)])
        cols = np.concatenate([np.arange(v)] * 3)
        vals = np.concatenate([P[pr[:, 0], d] for d in range(3)]).astype(float)
        Aub = csr_matrix((vals, (rows, cols)), shape=(3 * m, v))
        bub = np.array([SPEC[a['type']][1] for a in ants for _ in range(3)], float)
        c = (asg[pr[:, 0]] != pr[:, 1]).astype(float) + 1e-3 * np.array([rng.random() for _ in range(v)])
        r = linprog(c, A_ub=Aub, b_ub=bub, A_eq=Aeq, b_eq=np.ones(n), bounds=(0, 1), method='highs-ds')
        if r.status != 0:
            st['lp_impossible'] += 1
            continue
        xv = r.x
        new_asg = np.full(n, -1)
        res = np.array([[SPEC[a['type']][1]] * 3 for a in ants], dtype=np.int64)
        full = xv > 1 - 1e-6
        for (i, a) in pr[full]:
            new_asg[i] = a
            res[a] -= P[i]
        frac = [(xv[j], int(pr[j][0]), int(pr[j][1])) for j in np.nonzero((xv > 1e-6) & ~full)[0]]
        frac.sort(reverse=True)
        for share, i, a in frac:
            if new_asg[i] < 0 and np.all(res[a] >= P[i]):
                new_asg[i] = a
                res[a] -= P[i]
        waiting = int(np.sum(new_asg < 0))
        moved = int(np.sum((new_asg >= 0) & (new_asg != asg)))
        with open(fin, 'w') as f:
            f.write(head)
            keep = [a for a in range(m) if a != k]
            f.write(f'{len(keep)}\n')
            for a in keep:
                mem = np.nonzero(new_asg == a)[0]
                f.write(f"{TYPES.index(ants[a]['type'])} {ants[a]['x']} {ants[a]['y']} {len(mem)} " + ' '.join(map(str, mem)) + '\n')
        if os.path.exists(fout):
            os.remove(fout)
        budget = cost(ants[k])
        p = subprocess.run(['./pack', fin, fout, str(psecs), str(rng.randrange(1 << 30)), '20000', '6', '0.5', '0.6', '200',
                            '0.4', '0.7', '20', '3', '120', '4', '0.4', str(budget), '8'], capture_output=True, text=True)
        if p.returncode == 2 or not os.path.exists(fout):
            st['repar_echec'] += 1
            print(f'  antenne {k} : LP ok ({moved} déplacés, {waiting} en attente), réparation impossible', flush=True)
            continue
        lines = open(fout).read().split('\n')
        out = []
        for line in lines[2:]:
            if line.strip():
                q = list(map(int, line.split()))
                out.append({'type': TYPES[q[0]], 'x': q[1], 'y': q[2], 'buildings': [ids[i] for i in q[4:]]})
        with open(f'logs/.{name}.lock', 'w') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            rc = save_json(name, {'antennas': out}, txt)
        if rc is None:
            print('  sortie invalide, ignorée', flush=True)
            continue
        st['gagne'] += 1
        print(f'  antenne {k} supprimée ({moved} déplacés, {waiting} réparés) : {rc:,}  {st}', flush=True)
        ants, pairs, cur = load_state()
        tried.clear()
    print(f'{name} fin {cur:,}  {st}', flush=True)


if __name__ == '__main__':
    a = sys.argv
    main(int(a[1]), float(a[2]) if len(a) > 2 else 3600, int(a[3]) if len(a) > 3 else 0,
         int(a[4]) if len(a) > 4 else 30)
