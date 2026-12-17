"""Arrondi de la relaxation LP sur le stock de groupes (colgen.py), puis CP-SAT sur le reste.

1. LP de couverture sur tout le stock (HiGHS).
2. On fixe les groupes dont la valeur LP dépasse un seuil (ils sont presque sûrs).
3. Les bâtiments restants forment un petit problème : CP-SAT le résout,
   avec les groupes du stock réduits aux bâtiments restants.
4. On essaie plusieurs seuils et on garde le meilleur résultat.

Usage : python3 lp_dive.py <ville> [secondes CP-SAT par seuil]
"""
import os
import pickle
import sys

import highspy
import numpy as np
from ortools.sat.python import cp_model

from lns2 import save_json
from region_sc import solo
from setcover import SPEC, load


def lp(keys, cols, N):
    h = highspy.Highs()
    h.setOptionValue('output_flag', False)
    h.setOptionValue('solver', 'ipm')
    h.setOptionValue('run_crossover', 'on')
    nc = len(keys)
    h.addVars(nc, np.zeros(nc), np.ones(nc))
    h.changeColsCost(nc, np.arange(nc, dtype=np.int32), np.array([cols[S][0] / 1000.0 for S in keys]))
    rows = [[] for _ in range(N)]
    for k, S in enumerate(keys):
        for i in S:
            rows[i].append(k)
    for i in range(N):
        r = np.array(rows[i], dtype=np.int32)
        h.addRow(1.0, highspy.kHighsInf, len(r), r, np.ones(len(r)))
    h.run()
    return np.array(h.getSolution().col_value), h.getInfo().objective_function_value * 1000


def main(n, secs):
    path, ids, X, P = load(n)
    name = os.path.basename(path)[:-5]
    N = len(X)
    cols, hint = pickle.load(open(f'/tmp/cols_{n}.pkl', 'rb'))
    keys = list(cols)
    x, val = lp(keys, cols, N)
    print(f'LP {val:,.0f}', flush=True)
    for thr in (0.99, 0.9, 0.75, 0.6):
        fixed = [keys[k] for k in range(len(keys)) if x[k] >= thr]
        covered = set()
        base = 0
        for S in fixed:
            covered |= S
            base += cols[S][0]
        R = [i for i in range(N) if i not in covered]
        Rs = set(R)
        sub = {}
        for S in keys:
            T = frozenset(i for i in S if i in Rs)
            if T and (T not in sub or sub[T][0] > cols[S][0]):
                sub[T] = cols[S]
        for i in R:
            t = solo(P[i])
            T = frozenset([i])
            if T not in sub or sub[T][0] > SPEC[t][2]:
                sub[T] = (SPEC[t][2], t, int(X[i][0]), int(X[i][1]))
        sk = list(sub)
        m = cp_model.CpModel()
        v = [m.NewBoolVar('') for _ in sk]
        cover = {i: [] for i in R}
        for k, S in enumerate(sk):
            for i in S:
                cover[i].append(v[k])
        for i in R:
            m.AddBoolOr(cover[i])
        m.Minimize(sum(sub[S][0] // 1000 * v[k] for k, S in enumerate(sk)))
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = secs
        s.parameters.num_workers = 4
        st = s.Solve(m)
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            print(f'seuil {thr}: {len(fixed)} fixés, {len(R)} restants, pas de solution', flush=True)
            continue
        tot = base + int(s.ObjectiveValue()) * 1000
        print(f'seuil {thr}: {len(fixed)} fixés, {len(R)} restants, {len(sk)} groupes -> total {tot:,} ({s.StatusName(st)})', flush=True)
        chosen = fixed + [sk[k] for k in range(len(sk)) if s.Value(v[k])]
        info = {S: cols[S] for S in fixed}
        info.update({S: sub[S] for S in sk})
        done, ants = set(), []
        for S in sorted(chosen, key=len, reverse=True):
            mem = [i for i in S if i not in done]
            if not mem:
                continue
            done.update(mem)
            c, typ, cx, cy = info[S]
            if len(mem) == 1 and SPEC[solo(P[mem[0]])][2] < c:
                i = mem[0]
                typ, cx, cy = solo(P[i]), int(X[i][0]), int(X[i][1])
            ants.append({'type': typ, 'x': int(cx), 'y': int(cy), 'buildings': [ids[i] for i in mem]})
        print('   enregistré :', save_json(name, {'antennas': ants}, open(path).read()), flush=True)


if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 300)
