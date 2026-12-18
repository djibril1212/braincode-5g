"""Tableau de bord web en direct du concours : http://localhost:8765

Lit seulement solutions/, logs/ et la liste des processus : ne touche à aucun calcul.
Le classement des autres équipes vient du dernier tableau collé dans la page
(gardé dans logs/dashboard_state.json).

Usage : python3 dashboard.py [port]
"""
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
US = 12
END = time.mktime((2026, 12, 18, 11, 59, 0, 0, 0, -1))
START_T = time.mktime((2026, 12, 17, 20, 14, 0, 0, 0, -1))
# nos coûts au début de la nuit (17/12 20h14), point de départ de la courbe
START = {1: 21_000, 2: 45_000, 3: 26_815_000, 4: 29_360_000,
         5: 164_290_000, 6: 24_880_000, 7: 140_100_000}
STATE_FILE = 'logs/dashboard_state.json'
# réponse JSON de la page du concours (classement + historique), enregistrée à la main
LB_FILES = ['text', 'leaderboard.json']
HIST_FILE = 'logs/dashboard_history.json'

DEFAULT_LB = """
1	10	7000000	17/12/26 22:19	1: 21 000 2: 45 000 3: 26 585 000 4: 28 660 000 5: 163 990 000 6: 24 165 000 7: 137 729 000
2	2	6996623	17/12/26 22:50	1: 21 000 2: 45 000 3: 26 625 000 4: 28 695 000 5: 163 990 000 6: 24 165 000 7: 137 819 000
3	4	6986684	17/12/26 21:21	1: 21 000 2: 45 000 3: 26 635 000 4: 28 760 000 5: 164 015 000 6: 24 295 000 7: 138 068 000
4	3	6959348	17/12/26 11:43	1: 21 000 2: 45 000 3: 26 705 000 4: 28 880 000 5: 164 380 000 6: 24 555 000 7: 139 160 000
5	12	6958058	17/12/26 23:27	1: 21 000 2: 45 000 3: 26 775 000 4: 28 980 000 5: 164 290 000 6: 24 460 000 7: 139 108 000
6	14	6956249	17/12/26 20:22	1: 21 000 2: 45 000 3: 26 800 000 4: 28 945 000 5: 164 205 000 6: 24 365 000 7: 140 020 000
7	8	6951736	17/12/26 19:05	1: 21 000 2: 45 000 3: 26 710 000 4: 28 895 000 5: 164 950 000 6: 24 335 000 7: 140 920 000
8	11	6923789	17/12/26 14:19	1: 21 000 2: 45 000 3: 27 010 000 4: 29 285 000 5: 164 090 000 6: 24 370 000 7: 142 005 000
9	6	6887068	17/12/26 17:44	1: 21 000 2: 45 000 3: 26 835 000 4: 29 180 000 5: 166 740 000 6: 25 320 000 7: 141 070 000
10	7	6831093	17/12/26 14:58	1: 21 000 2: 45 000 3: 27 925 000 4: 28 795 000 5: 165 260 000 6: 25 140 000 7: 148 058 000
11	1	6822487	16/12/26 16:08	1: 21 000 2: 45 000 3: 27 205 000 4: 29 740 000 5: 167 265 000 6: 25 345 000 7: 145 325 000
12	9	6728942	17/12/26 22:45	1: 21 000 2: 45 000 3: 26 905 000 4: 29 430 000 5: 164 430 000 6: 27 165 000 7: 156 490 000
13	13	6665501	17/12/26 13:14	1: 21 000 2: 45 000 3: 28 106 000 4: 31 425 000 5: 168 370 000 6: 26 535 000 7: 149 229 000
"""

ROW = re.compile(r'^\s*(\d+)[\t ]+(\d+)[\t ]+(\d+)[\t ]+(\d\d/\d\d/\d\d \d\d:\d\d)', re.M)
NUM = re.compile(r'([1-7]):\s*(\d{1,3}(?:[ \u00a0\u202f]\d{3})*)')
LINE = re.compile(r'^\s*(\d+)s\s+coût (\d+)\s+meilleur (\d+)\s+essais (\d+)\s+réussites (\d+)\s+secousses (\d+)')

lock = threading.Lock()
history = {}   # ville -> [[t, coût], ...] (points où le meilleur coût baisse)
live = {}      # échantillons pris en direct, gardés dans HIST_FILE


def parse_leaderboard(text):
    ms = list(ROW.finditer(text))
    teams = []
    for i, m in enumerate(ms):
        seg = text[m.end():ms[i + 1].start() if i + 1 < len(ms) else len(text)]
        seg = seg.split('HISTORIQUE')[0]
        costs = {int(k): int(re.sub(r'\D', '', v)) for k, v in NUM.findall(seg)}
        if len(costs) == 7:
            teams.append({'rank': int(m[1]), 'team': int(m[2]), 'score': int(m[3]),
                          'last': m[4], 'costs': costs})
    return teams


def clean_html(h):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h)).strip()


def parse_api_json(text):
    """Réponse JSON de la page du concours : classement complet et notre rang officiel."""
    d = json.loads(text)
    teams = []
    for r in d['leaderboard']['rows']:
        cols = [clean_html(c['html']) for c in r['columns']]
        costs = {int(k): int(re.sub(r'\D', '', v)) for k, v in NUM.findall(cols[4])}
        if len(costs) == 7:
            teams.append({'rank': int(cols[0]), 'team': int(cols[1]), 'score': int(cols[2]),
                          'last': cols[3], 'costs': costs})
    return teams, d.get('individual_ranking') or {}


def apply_teams(st, teams, when):
    st['teams'] = teams
    st['lbTime'] = when
    ours = next((t for t in teams if t['team'] == US), None)
    if ours:
        st['submitted'] = dict(ours['costs'])


def import_lb_files():
    """Relit le fichier collé depuis la page du concours quand il change."""
    st = load_state()
    for f in LB_FILES:
        try:
            m = os.path.getmtime(f)
            if m <= st.get('fileMtime', 0):
                continue
            teams, ind = parse_api_json(open(f).read())
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if len(teams) >= 2:
            when = time.strftime('%d/%m', time.localtime(m)) + ' ' + ind.get('tim', time.strftime('%H:%M', time.localtime(m)))
            apply_teams(st, teams, when)
            st['fileMtime'] = m
            save_state(st)
            print(f'classement importé depuis {f} ({len(teams)} équipes, {when})', flush=True)


def load_state():
    try:
        st = json.load(open(STATE_FILE))
        for t in st['teams']:
            t['costs'] = {int(k): v for k, v in t['costs'].items()}
        st['submitted'] = {int(k): v for k, v in st['submitted'].items()}
        return st
    except (OSError, ValueError, KeyError):
        teams = parse_leaderboard(DEFAULT_LB)
        ours = next(t for t in teams if t['team'] == US)
        return {'teams': teams, 'lbTime': '17/12 23:27', 'submitted': dict(ours['costs'])}


def save_state(st):
    tmp = STATE_FILE + '.tmp'
    json.dump(st, open(tmp, 'w'))
    os.replace(tmp, STATE_FILE)


def best_costs():
    out = {}
    for f in os.listdir('solutions'):
        m = re.match(r'(\d)_(.*)_best_(\d+)\.json$', f)
        if m:
            k, c = int(m[1]), int(m[3])
            if k not in out or c < out[k]['cost']:
                out[k] = {'cost': c, 'name': m[2], 'mtime': os.path.getmtime(os.path.join('solutions', f))}
    return out


def first_int(path):
    try:
        with open(path) as f:
            return int(f.readline())
    except (OSError, ValueError):
        return None


def rebuild_history():
    """Courbe depuis 20h14 : départ, fin de chaque passe de pack (fichiers .out), échantillons en direct."""
    b = best_costs()
    pts = {k: [(START_T, START.get(k, v['cost']))] for k, v in b.items()}
    for f in glob.glob('logs/pack_*.out'):
        m = re.match(r'logs/pack_(\d)_.*_\d+\.out$', f)
        if not m or int(m[1]) not in pts:
            continue
        t = os.path.getmtime(f)
        c = first_int(f)
        if t >= START_T and c:
            pts[int(m[1])].append((t, c))
    for k, v in b.items():
        pts[k].append((v['mtime'], v['cost']))
        pts[k] += [tuple(p) for p in live.get(k, [])]
    out = {}
    for k, ps in pts.items():
        ps.sort()
        cur, line = None, []
        for t, c in ps:
            c = max(c, b[k]['cost'])
            if cur is None or c < cur:
                cur = c
                line.append([t, c])
        out[k] = line
    return out


def sampler():
    global history
    while True:
        try:
            b = best_costs()
            changed = False
            with lock:
                for k, v in b.items():
                    h = live.setdefault(k, [])
                    if not h or v['cost'] < h[-1][1]:
                        h.append([time.time(), v['cost']])
                        changed = True
                if changed:
                    tmp = HIST_FILE + '.tmp'
                    json.dump(live, open(tmp, 'w'))
                    os.replace(tmp, HIST_FILE)
                history = rebuild_history()
            import_lb_files()
        except Exception as e:  # le tableau de bord ne doit jamais tomber
            print('échantillon raté :', e, flush=True)
        time.sleep(5)


def etime(s):
    d = 0
    if '-' in s:
        d, s = s.split('-')
    parts = [int(x) for x in s.split(':')]
    while len(parts) < 3:
        parts.insert(0, 0)
    return int(d) * 86400 + parts[0] * 3600 + parts[1] * 60 + parts[2]


def log_lines(k):
    now = time.time()
    lines = []
    for f in glob.glob(f'logs/pack_ville_{k}.log') + glob.glob(f'logs/sweep_ville_{k}_*.log'):
        try:
            if now - os.path.getmtime(f) > 90:
                continue
            size = os.path.getsize(f)
            with open(f, 'rb') as fh:
                fh.seek(max(0, size - 8000))
                data = fh.read().decode('utf-8', 'replace')
        except OSError:
            continue
        for ln in data.splitlines()[-48:]:
            m = LINE.match(ln)
            if m:
                lines.append({'t': int(m[1]), 'cur': int(m[2]), 'best': int(m[3]), 'tries': int(m[4]),
                              'ok': int(m[5]), 'kicks': int(m[6]), 'src': os.path.basename(f)})
    return lines


def runs():
    try:
        ps = subprocess.run(['ps', '-axo', 'pid=,etime=,%cpu=,args='], capture_output=True, text=True,
                            timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    res = []
    for line in ps.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        a = parts[3].split()
        if len(a) < 5 or not a[0].endswith('/pack'):
            continue
        m = re.match(r'logs/pack_(\d)_(.+)_(\d+)\.out$', a[2])
        if not m:
            continue
        res.append({'pid': int(parts[0]), 'elapsed': etime(parts[1]), 'cpu': float(parts[2]),
                    'city': int(m[1]), 'seed': int(a[4]), 'secs': float(a[3]), 'params': a[5:],
                    'best': first_int(a[2])})
    # chaque binaire écrit une ligne toutes les 10 s dans le journal de sa ville : on rattache
    # la plus récente à son run (même temps écoulé, même meilleur coût)
    for k in {r['city'] for r in res}:
        rs = [r for r in res if r['city'] == k]
        lines = log_lines(k)
        cand = []
        for i, r in enumerate(rs):
            for j, l in enumerate(lines):
                if l['t'] <= r['elapsed'] + 5:
                    cand.append((r['elapsed'] - l['t'] + (0 if l['best'] == r['best'] else 300), i, j, l))
        cand.sort(key=lambda x: x[:3])
        used_r, used_l = set(), set()
        for sc, i, j, l in cand:
            if sc > 400 or i in used_r or j in used_l:
                continue
            used_r.add(i)
            used_l.add(j)
            rs[i]['log'] = l
    res.sort(key=lambda r: (r['city'], r['seed']))
    return res


def state():
    b = best_costs()
    st = load_state()
    with lock:
        hist = {k: list(v) for k, v in history.items()}
    load = os.getloadavg()
    return {
        'now': time.time(), 'end': END, 'start': START_T, 'us': US,
        'cities': [{'k': k, 'name': v['name'], 'best': v['cost'], 'mtime': v['mtime'],
                    'start': START.get(k, v['cost']), 'submitted': st['submitted'].get(k)}
                   for k, v in sorted(b.items())],
        'teams': st['teams'], 'lbTime': st['lbTime'],
        'runs': runs(), 'load': load[0], 'cores': os.cpu_count(),
        'history': hist,
    }


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype='application/json; charset=utf-8'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ('/', '/index.html'):
            self.send(200, open('dashboard.html', 'rb').read(), 'text/html; charset=utf-8')
        elif self.path == '/api/state':
            self.send(200, state())
        else:
            self.send(404, {'error': 'introuvable'})

    def do_POST(self):
        n = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(min(n, 1_000_000)).decode('utf-8', 'replace')
        st = load_state()
        if self.path == '/api/leaderboard':
            try:
                teams, ind = parse_api_json(body)
            except (ValueError, KeyError, TypeError):
                teams, ind = parse_leaderboard(body), {}
            if len(teams) < 2:
                return self.send(400, {'error': "Aucune ligne d'équipe reconnue. Copie tout le tableau "
                                                "de la page Classement (du # jusqu'à la dernière équipe)."})
            apply_teams(st, teams, time.strftime('%d/%m ') + ind.get('tim', time.strftime('%H:%M')))
            save_state(st)
            return self.send(200, {'ok': True, 'teams': len(teams)})
        if self.path == '/api/submitted':
            try:
                k = int(json.loads(body)['k'])
                st['submitted'][k] = best_costs()[k]['cost']
            except (ValueError, KeyError, TypeError):
                return self.send(400, {'error': 'ville inconnue'})
            save_state(st)
            return self.send(200, {'ok': True})
        self.send(404, {'error': 'introuvable'})

    def log_message(self, *args):
        pass


def main():
    global history, live
    try:
        live = {int(k): v for k, v in json.load(open(HIST_FILE)).items()}
    except (OSError, ValueError):
        live = {}
    history = rebuild_history()
    threading.Thread(target=sampler, daemon=True).start()
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    print(f'Tableau de bord : http://localhost:{PORT}', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
