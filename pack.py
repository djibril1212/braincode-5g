"""Lance pack.cpp (suppression d'antennes par file d'éjection) sur la meilleure solution d'une ville.

Recompile le binaire si besoin, part de solutions/<ville>_best_*.json, et toutes les 20 s
vérifie la sortie avec score_function puis l'enregistre dans solutions/ si elle est moins chère.

Usage : python3 pack.py <ville> [secondes] [graine] [paramètres de pack...]
"""
import fcntl
import glob
import json
import os
import subprocess
import sys
import time

from lns2 import best_file, save_json

TYPES = ['Nano', 'Spot', 'Density', 'MaxRange']


def main():
    n = int(sys.argv[1])
    secs = int(sys.argv[2]) if len(sys.argv) > 2 else 600
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    extra = sys.argv[4:]
    here = os.path.dirname(os.path.abspath(__file__))
    os.chdir(here)
    exe = os.path.join(here, 'pack')
    if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime('pack.cpp'):
        subprocess.run(['clang++', '-O2', '-std=c++17', '-o', exe, 'pack.cpp'], check=True)

    path = glob.glob(f'datasets/{n}_*.json')[0]
    name = os.path.basename(path)[:-5]
    txt = open(path).read()
    bs = json.loads(txt)['buildings']
    ids = [b['id'] for b in bs]
    idx = {b: i for i, b in enumerate(ids)}
    cur = json.load(open(os.path.join('solutions', best_file(name))))

    os.makedirs('logs', exist_ok=True)
    fin = f'logs/pack_{name}_{seed}.in'
    fout = f'logs/pack_{name}_{seed}.out'
    with open(fin, 'w') as f:
        f.write(f'{len(bs)}\n')
        for b in bs:
            f.write(f"{b['x']} {b['y']} {b['populationPeakHours']} {b['populationOffPeakHours']} {b['populationNight']}\n")
        f.write(f"{len(cur['antennas'])}\n")
        for a in cur['antennas']:
            mem = ' '.join(str(idx[b]) for b in a['buildings'])
            f.write(f"{TYPES.index(a['type'])} {a['x']} {a['y']} {len(a['buildings'])} {mem}\n")
    if os.path.exists(fout):
        os.remove(fout)

    proc = subprocess.Popen([exe, fin, fout, str(secs), str(seed), *extra])
    last = 0

    def harvest():
        nonlocal last
        if not os.path.exists(fout) or os.path.getmtime(fout) == last:
            return
        last = os.path.getmtime(fout)
        lines = open(fout).read().split('\n')
        ants = []
        for line in lines[2:]:
            if not line.strip():
                continue
            v = list(map(int, line.split()))
            ants.append({'type': TYPES[v[0]], 'x': v[1], 'y': v[2], 'buildings': [ids[i] for i in v[4:]]})
        # verrou : plusieurs pack.py peuvent tourner sur la même ville sans s'effacer leurs fichiers
        with open(f'logs/.{name}.lock', 'w') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            cost = save_json(name, {'antennas': ants}, txt)
        print(f'[pack {name}] vérifié : {cost:,}' if cost else f'[pack {name}] SORTIE INVALIDE', flush=True)

    try:
        while proc.poll() is None:
            time.sleep(20)
            harvest()
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
        harvest()


if __name__ == '__main__':
    main()
