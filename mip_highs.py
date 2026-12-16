"""Résout la couverture sur les colonnes sauvées par colgen.py avec HiGHS (MIP).

Usage : python3 mip_highs.py <ville> [secondes]
Dépendance : pip install highspy
"""
import os
import pickle
import sys

import highspy
import numpy as np

from lns2 import save_json
from region_sc import solo
from setcover import SPEC, load


def support(keys, cols, hint, N):
    """Garde les colonnes utilisées par la relaxation LP (et la solution actuelle)."""
    h = highspy.Highs()
    h.setOptionValue('output_flag', False)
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
    x = h.getSolution().col_value
    keep = [S for k, S in enumerate(keys) if x[k] > 1e-6 or S in hint or len(S) == 1]
    return keep


def main(n, secs):
    path, ids, X, P = load(n)
    name = os.path.basename(path)[:-5]
    cols, hint = pickle.load(open(f'/tmp/cols_{n}.pkl', 'rb'))
    keys = list(cols)
    N = len(X)
    if os.environ.get('SUPPORT'):
        keys = support(keys, cols, hint, N)
        print('colonnes gardées', len(keys))
    h = highspy.Highs()
    h.setOptionValue('time_limit', float(secs))
    h.setOptionValue('mip_rel_gap', 0.0)
    h.setOptionValue('threads', 4)
    inf = highspy.kHighsInf
    nc = len(keys)
    cost = np.array([cols[S][0] / 1000.0 for S in keys])
    h.addVars(nc, np.zeros(nc), np.ones(nc))
    h.changeColsCost(nc, np.arange(nc, dtype=np.int32), cost)
    h.changeColsIntegrality(nc, np.arange(nc, dtype=np.int32), np.array([highspy.HighsVarType.kInteger] * nc))
    rows = [[] for _ in range(N)]
    for k, S in enumerate(keys):
        for i in S:
            rows[i].append(k)
    for i in range(N):
        r = np.array(rows[i], dtype=np.int32)
        h.addRow(1.0, inf, len(r), r, np.ones(len(r)))
    sol = highspy.HighsSolution()
    sol.col_value = [1.0 if S in hint else 0.0 for S in keys]
    sol.value_valid = True
    h.setSolution(sol)
    h.run()
    x = h.getSolution().col_value
    print('objectif', h.getInfo().objective_function_value * 1000, 'borne', h.getInfo().mip_dual_bound * 1000)
    chosen = sorted((keys[k] for k in range(nc) if x[k] > 0.5), key=len, reverse=True)
    done, ants = set(), []
    for S in chosen:
        mem = [i for i in S if i not in done]
        if not mem:
            continue
        done.update(mem)
        cst, typ, cx, cy = cols[S]
        if len(mem) == 1 and SPEC[solo(P[mem[0]])][2] < cst:
            i = mem[0]
            typ, cx, cy = solo(P[i]), int(X[i][0]), int(X[i][1])
        ants.append({'type': typ, 'x': int(cx), 'y': int(cy), 'buildings': [ids[i] for i in mem]})
    print('résultat', save_json(name, {'antennas': ants}, open(path).read()))


if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 600)
