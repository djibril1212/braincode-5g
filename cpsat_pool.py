"""Résout toute la ville avec CP-SAT sur le stock de groupes de colgen.py (indice = solution actuelle).

Usage : python3 cpsat_pool.py <ville> [secondes] [threads]
"""
import json
import os
import pickle
import sys
import time

from ortools.sat.python import cp_model

from lns2 import best_file, save_json
from region_sc import solo
from setcover import SPEC, load


def main(n, secs, workers):
    path, ids, X, P = load(n)
    name = os.path.basename(path)[:-5]
    cols, _ = pickle.load(open(f'/tmp/cols_{n}.pkl', 'rb'))
    onb = {tuple(p) for p in X.tolist()}
    idx = {b: i for i, b in enumerate(ids)}
    cur = json.load(open(os.path.join('solutions', best_file(name))))['antennas']
    hint = set()
    for a in cur:
        S = frozenset(idx[b] for b in a['buildings'])
        c = SPEC[a['type']][2 if (a['x'], a['y']) in onb else 3]
        if S not in cols or cols[S][0] > c:
            cols[S] = (c, a['type'], a['x'], a['y'])
        hint.add(S)
    keys = list(cols)
    t0 = time.time()
    m = cp_model.CpModel()
    v = [m.NewBoolVar('') for _ in keys]
    cover = [[] for _ in range(len(X))]
    for k, S in enumerate(keys):
        for i in S:
            cover[i].append(v[k])
    for c in cover:
        m.AddBoolOr(c)
    m.Minimize(sum(cols[S][0] // 1000 * v[k] for k, S in enumerate(keys)))
    for k, S in enumerate(keys):
        m.AddHint(v[k], S in hint)
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = secs
    s.parameters.num_workers = workers

    class CB(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            print(f'  {time.time() - t0:6.0f}s  coût {int(self.ObjectiveValue()) * 1000:,}  borne {int(self.BestObjectiveBound()) * 1000:,}', flush=True)

    st = s.Solve(m, CB())
    print(s.StatusName(st), f'{int(s.ObjectiveValue()) * 1000:,}', flush=True)
    chosen = sorted((keys[k] for k in range(len(keys)) if s.Value(v[k])), key=len, reverse=True)
    done, ants = set(), []
    for S in chosen:
        mem = [i for i in S if i not in done]
        if not mem:
            continue
        done.update(mem)
        c, typ, x, y = cols[S]
        if len(mem) == 1 and SPEC[solo(P[mem[0]])][2] < c:
            i = mem[0]
            typ, x, y = solo(P[i]), int(X[i][0]), int(X[i][1])
        ants.append({'type': typ, 'x': int(x), 'y': int(y), 'buildings': [ids[i] for i in mem]})
    print('résultat', save_json(name, {'antennas': ants}, open(path).read()), flush=True)


if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 1800,
         int(sys.argv[3]) if len(sys.argv) > 3 else 8)
