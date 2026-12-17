"""Génération de colonnes sur toute la ville (villes denses).

1. Colonnes de départ : antennes de la meilleure solution + antennes seules.
2. Boucle : on résout le problème relâché (LP) de couverture, on lit le « prix »
   de chaque bâtiment (variables duales), et pour chaque toit / type d'antenne
   on cherche un groupe de bâtiments dont la somme des prix dépasse le coût de
   l'antenne (sac à dos à 3 périodes, résolu en glouton avec plusieurs ordres).
   Ces groupes rentables deviennent de nouvelles colonnes.
3. À la fin, CP-SAT choisit la meilleure combinaison entière (indice = solution actuelle).

Usage : python3 colgen.py <ville> [tours LP] [secondes CP-SAT]
"""
import json
import os
import sys
import time

import numpy as np
import highspy
from ortools.sat.python import cp_model
from scipy.spatial import cKDTree

from lns2 import best_file, save_json
from setcover import SPEC, load
from region_sc import solo


def main(n, rounds=30, secs=600):
    path, ids, X, P = load(n)
    name = os.path.basename(path)[:-5]
    txt = open(path).read()
    N = len(X)
    tree = cKDTree(X)
    onb = {tuple(p) for p in X.tolist()}
    idx = {b: i for i, b in enumerate(ids)}
    cur = json.load(open(os.path.join('solutions', best_file(name))))['antennas']
    t0 = time.time()

    cols = {}

    def add(S, cost, typ, x, y):
        key = frozenset(S)
        if key not in cols or cols[key][0] > cost:
            cols[key] = (cost, typ, int(x), int(y))
            return True
        return False

    hint = set()
    for a in cur:
        S = frozenset(idx[b] for b in a['buildings'])
        add(S, SPEC[a['type']][2 if (a['x'], a['y']) in onb else 3], a['type'], a['x'], a['y'])
        hint.add(S)
    for i in range(N):
        t = solo(P[i])
        add([i], SPEC[t][2], t, X[i][0], X[i][1])

    # hôtes : toits + positions hors toit déjà utilisées
    hosts = [(int(x), int(y)) for x, y in X.tolist()]
    hosts += sorted({(a['x'], a['y']) for a in cur if (a['x'], a['y']) not in onb})
    nb = {}
    for typ in ('Spot', 'Density', 'MaxRange'):
        r = SPEC[typ][0]
        H = np.array(hosts)
        lists = tree.query_ball_point(H, r)
        nb[typ] = [[j for j in L if (X[j][0] - hx) ** 2 + (X[j][1] - hy) ** 2 <= r * r]
                   for (hx, hy), L in zip(hosts, lists)]
    Pmax = P.max(1).astype(float)
    Psum = P.sum(1).astype(float)

    for rd in range(rounds):
        keys = list(cols)
        h = highspy.Highs()
        h.setOptionValue('output_flag', False)
        h.setOptionValue('solver', 'ipm')
        h.setOptionValue('run_crossover', 'off')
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
        lpval = h.getInfo().objective_function_value * 1000
        pi = np.array(h.getSolution().row_dual)
        added = 0
        for h, (hx, hy) in enumerate(hosts):
            on = (hx, hy) in onb
            for typ in ('Spot', 'Density', 'MaxRange'):
                r, cap, con, coff = SPEC[typ]
                cost = (con if on else coff) / 1000.0
                c = [j for j in nb[typ][h] if pi[j] > 1e-6]
                if len(c) < 2 or pi[c].sum() <= cost + 1e-6:
                    continue
                best, bestS = cost + 1e-6, None
                for key in (pi[c] / Pmax[c], pi[c] / Psum[c], pi[c]):
                    order = [c[k] for k in np.argsort(-key)]
                    acc = np.zeros(3, dtype=np.int64)
                    S, val = [], 0.0
                    for j in order:
                        nl = acc + P[j]
                        if np.all(nl <= cap):
                            S.append(j)
                            acc = nl
                            val += pi[j]
                    if val > best:
                        best, bestS = val, S
                if bestS and len(bestS) >= 2:
                    added += add(bestS, cost * 1000, typ, hx, hy)
        print(f'tour {rd}: LP {lpval:,.0f}  colonnes {len(cols)}  +{added}  ({time.time() - t0:.0f}s)', flush=True)
        import pickle
        pickle.dump((cols, hint), open(f'/tmp/cols_{n}.tmp', 'wb'))
        os.replace(f'/tmp/cols_{n}.tmp', f'/tmp/cols_{n}.pkl')
        if added == 0:
            break

    import pickle
    pickle.dump((cols, hint), open(f'/tmp/cols_{n}.pkl', 'wb'))
    if os.environ.get('NOMIP'):
        return
    keys = list(cols)
    m = cp_model.CpModel()
    v = [m.NewBoolVar('') for _ in keys]
    cover = [[] for _ in range(N)]
    for k, S in enumerate(keys):
        for i in S:
            cover[i].append(v[k])
    for i in range(N):
        m.AddBoolOr(cover[i])
    m.Minimize(sum(cols[S][0] // 1000 * v[k] for k, S in enumerate(keys)))
    for k, S in enumerate(keys):
        m.AddHint(v[k], S in hint)
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = secs
    s.parameters.num_workers = 8

    class CB(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            print(f'  {time.time() - t0:6.0f}s  coût {int(self.ObjectiveValue()) * 1000:,}  borne {int(self.BestObjectiveBound()) * 1000:,}', flush=True)

    st = s.Solve(m, CB())
    print(s.StatusName(st), f'{int(s.ObjectiveValue()) * 1000:,}')
    chosen = sorted((keys[k] for k in range(len(keys)) if s.Value(v[k])), key=len, reverse=True)
    done, ants = set(), []
    for S in chosen:
        mem = [i for i in S if i not in done]
        if not mem:
            continue
        done.update(mem)
        cst, typ, x, y = cols[S]
        if len(mem) == 1 and SPEC[solo(P[mem[0]])][2] < cst:
            i = mem[0]
            typ, x, y = solo(P[i]), int(X[i][0]), int(X[i][1])
        ants.append({'type': typ, 'x': int(x), 'y': int(y), 'buildings': [ids[i] for i in mem]})
    r = save_json(name, {'antennas': ants}, txt)
    print('sauvé' if r else 'pas mieux / invalide', r)


if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 30,
         int(sys.argv[3]) if len(sys.argv) > 3 else 600)
