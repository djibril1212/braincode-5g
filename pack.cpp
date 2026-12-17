// Suppression d'antennes par file d'éjection (idée de Nagata–Bräysy pour réduire le nombre de tournées).
//
// On part d'une solution valide. À chaque essai on supprime une antenne : ses bâtiments vont dans une file.
// On les réinsère un par un dans des antennes voisines (en déplaçant l'antenne sur un autre toit si besoin) ;
// quand aucune n'a la place, on éjecte 1 à 3 bâtiments « peu coûteux » (poids qui augmentent à chaque
// échec) pour faire de la place. Si la file se vide, l'antenne est économisée ; sinon on annule tout.
// Les antennes touchées sont ensuite rétrogradées si un type moins cher suffit.
//
// Entrée (texte) : n, puis n lignes « x y p0 p1 p2 », puis m, puis m lignes « type x y k i1..ik ».
// Usage : ./pack in.txt out.txt secondes graine [maxIter] [perturbations] [pUpgrade] [pPair]
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <string>
#include <unordered_set>
#include <vector>
using namespace std;

struct Spec { int r, cap, con, coff; };
static const Spec SP[4] = {{50, 200, 5000, 6000}, {100, 800, 15000, 20000},
                           {150, 5000, 30000, 50000}, {400, 3500, 40000, 50000}};

static int n;
static vector<int> BX, BY;
static vector<array<int, 3>> BP;
static unordered_set<long long> ONB;
static inline long long pkey(int x, int y) { return ((long long)x << 32) ^ (unsigned)y; }
static inline bool onsite(int x, int y) { return ONB.count(pkey(x, y)) > 0; }
static inline long long d2(int x1, int y1, int x2, int y2) {
    long long dx = x1 - x2, dy = y1 - y2;
    return dx * dx + dy * dy;
}
static inline int costOf(int t, int x, int y) { return onsite(x, y) ? SP[t].con : SP[t].coff; }

static mt19937_64 rng;
static inline int rnd(int m) { return (int)(rng() % (unsigned long long)m); }
static inline double urand() { return (rng() >> 11) * (1.0 / 9007199254740992.0); }

// ---------- grilles ----------
static int X0, Y0;
static const int BG = 100;
static int BW, BH;
static vector<vector<int>> bgrid;
static const int AGS = 400;
static int AW, AH;
static vector<vector<int>> agrid;
static inline int cellOf(int v, int org, int sz, int cnt) {
    int d = v - org;
    if (d < 0) return 0;
    d /= sz;
    return d >= cnt ? cnt - 1 : d;
}
static void nearB(int x, int y, int R, vector<int> &out) {
    out.clear();
    long long R2 = (long long)R * R;
    int cx0 = cellOf(x - R, X0, BG, BW), cx1 = cellOf(x + R, X0, BG, BW);
    int cy0 = cellOf(y - R, Y0, BG, BH), cy1 = cellOf(y + R, Y0, BG, BH);
    for (int cx = cx0; cx <= cx1; cx++)
        for (int cy = cy0; cy <= cy1; cy++)
            for (int i : bgrid[cx * BH + cy])
                if (d2(x, y, BX[i], BY[i]) <= R2) out.push_back(i);
}

// ---------- antennes ----------
struct Ant {
    int t, x, y, cost;
    bool alive;
    int L[3];
    vector<int> mem;
};
static vector<Ant> A;
static vector<int> asg;
static long long curCost = 0;

static inline int acell(int a) { return cellOf(A[a].x, X0, AGS, AW) * AH + cellOf(A[a].y, Y0, AGS, AH); }
static void agAdd(int a) { agrid[acell(a)].push_back(a); }
static void agDel(int a) {
    auto &v = agrid[acell(a)];
    for (size_t q = 0; q < v.size(); q++)
        if (v[q] == a) { v[q] = v.back(); v.pop_back(); return; }
    fprintf(stderr, "agDel: antenne %d absente\n", a);
    exit(1);
}
static void nearA(int x, int y, int R, vector<int> &out) {
    out.clear();
    long long R2 = (long long)R * R;
    int cx0 = cellOf(x - R, X0, AGS, AW), cx1 = cellOf(x + R, X0, AGS, AW);
    int cy0 = cellOf(y - R, Y0, AGS, AH), cy1 = cellOf(y + R, Y0, AGS, AH);
    for (int cx = cx0; cx <= cx1; cx++)
        for (int cy = cy0; cy <= cy1; cy++)
            for (int a : agrid[cx * AH + cy])
                if (d2(x, y, A[a].x, A[a].y) <= R2) out.push_back(a);
}

// ---------- journal (annulation) ----------
static vector<int> jIds;
static vector<Ant> jSaved;
static vector<char> jFlag;
static vector<pair<int, int>> jAsg;
static size_t jOrig;
static long long jCost;
static void jBegin() { jIds.clear(); jSaved.clear(); jAsg.clear(); jOrig = A.size(); jCost = curCost; }
static void touch(int a) {
    if ((size_t)a >= jOrig || jFlag[a]) return;
    jFlag[a] = 1;
    jIds.push_back(a);
    jSaved.push_back(A[a]);
}
static void setAsg(int i, int a) { jAsg.push_back({i, asg[i]}); asg[i] = a; }
static void jRestore() {
    for (size_t q = jAsg.size(); q-- > 0;) asg[jAsg[q].first] = jAsg[q].second;
    for (size_t a = jOrig; a < A.size(); a++)
        if (A[a].alive) agDel((int)a);
    for (size_t q = 0; q < jIds.size(); q++) {
        int a = jIds[q];
        if (A[a].alive) agDel(a);
        A[a] = jSaved[q];
        if (A[a].alive) agAdd(a);
        jFlag[a] = 0;
    }
    A.resize(jOrig);
    jFlag.resize(jOrig);
    curCost = jCost;
    jIds.clear(); jSaved.clear(); jAsg.clear();
}
static void jCommit() {
    for (int a : jIds) jFlag[a] = 0;
    jIds.clear(); jSaved.clear(); jAsg.clear();
}

// ---------- opérations élémentaires ----------
static void addM(int a, int i) {
    touch(a);
    A[a].mem.push_back(i);
    for (int d = 0; d < 3; d++) A[a].L[d] += BP[i][d];
    setAsg(i, a);
}
static void delM(int a, int i) {
    touch(a);
    auto &m = A[a].mem;
    for (size_t q = 0; q < m.size(); q++)
        if (m[q] == i) { m[q] = m.back(); m.pop_back(); break; }
    for (int d = 0; d < 3; d++) A[a].L[d] -= BP[i][d];
    setAsg(i, -1);
}
static void reloc(int a, int x, int y) {
    touch(a);
    agDel(a);
    curCost -= A[a].cost;
    A[a].x = x; A[a].y = y;
    A[a].cost = costOf(A[a].t, x, y);
    curCost += A[a].cost;
    agAdd(a);
}
static void setType(int a, int t) {
    touch(a);
    curCost -= A[a].cost;
    A[a].t = t;
    A[a].cost = costOf(t, A[a].x, A[a].y);
    curCost += A[a].cost;
}
static void killA(int a) {
    touch(a);
    agDel(a);
    A[a].alive = false;
    curCost -= A[a].cost;
}
static int newAnt(int t, int x, int y) {
    Ant z;
    z.t = t; z.x = x; z.y = y; z.cost = costOf(t, x, y); z.alive = true;
    z.L[0] = z.L[1] = z.L[2] = 0;
    A.push_back(z);
    jFlag.push_back(0);
    int a = (int)A.size() - 1;
    agAdd(a);
    curCost += z.cost;
    return a;
}
static inline bool inRange(int a, int i) {
    long long r = SP[A[a].t].r;
    return d2(A[a].x, A[a].y, BX[i], BY[i]) <= r * r;
}
static inline bool fits(int a, int i) {
    int c = SP[A[a].t].cap;
    return A[a].L[0] + BP[i][0] <= c && A[a].L[1] + BP[i][1] <= c && A[a].L[2] + BP[i][2] <= c;
}

// Un toit à portée de b (ou de mem[0] si b < 0) qui couvre tous les bâtiments de mem pour le type t.
static bool findSite(const vector<int> &mem, int b, int t, int &sx, int &sy) {
    static vector<int> cand;
    int r = SP[t].r;
    long long r2 = (long long)r * r;
    int ref = b >= 0 ? b : mem[0];
    nearB(BX[ref], BY[ref], r, cand);
    int m = (int)cand.size();
    if (!m) return false;
    int off = rnd(m);
    for (int q = 0; q < m; q++) {
        int s = cand[(q + off) % m];
        int x = BX[s], y = BY[s];
        bool ok = true;
        for (int i : mem)
            if (d2(x, y, BX[i], BY[i]) > r2) { ok = false; break; }
        if (ok) { sx = x; sy = y; return true; }
    }
    return false;
}

// Antenne moins chère (type et/ou toit) pour le même groupe ; supprime les antennes vides.
static void cleanupAnt(int a) {
    if (!A[a].alive) return;
    if (A[a].mem.empty()) { killA(a); return; }
    for (int t = 0; t < 4; t++) {
        if (SP[t].con >= A[a].cost) continue;
        int c = SP[t].cap;
        if (A[a].L[0] > c || A[a].L[1] > c || A[a].L[2] > c) continue;
        long long r2 = (long long)SP[t].r * SP[t].r;
        bool allin = true;
        for (int i : A[a].mem)
            if (d2(A[a].x, A[a].y, BX[i], BY[i]) > r2) { allin = false; break; }
        if (allin && costOf(t, A[a].x, A[a].y) < A[a].cost) { setType(a, t); cleanupAnt(a); return; }
        int sx, sy;
        if (findSite(A[a].mem, -1, t, sx, sy)) { setType(a, t); reloc(a, sx, sy); return; }
    }
    if (!onsite(A[a].x, A[a].y)) {
        int sx, sy;
        if (findSite(A[a].mem, -1, A[a].t, sx, sy)) reloc(a, sx, sy);
    }
}

// ---------- file d'éjection ----------
static vector<int> pw, pstamp;
static int curStamp = 0;
static int nPerturb = 6;

static void pushEP(vector<int> &EP, int i) {
    if (pstamp[i] != curStamp) { pstamp[i] = curStamp; pw[i] = 1; }
    EP.push_back(i);
}

static double pUpgrade = 0.3, pPair = 0.3;
static bool insertDirect(int b, long long before) {
    static vector<int> ca;
    nearA(BX[b], BY[b], 400, ca);
    int best = -1;
    double bs = 1e18;
    for (int a : ca) {
        if (!inRange(a, b) || !fits(a, b)) continue;
        double c = SP[A[a].t].cap, s = 0;
        for (int d = 0; d < 3; d++) s += (c - A[a].L[d] - BP[b][d]) / c;
        s += 0.5 * urand();
        if (s < bs) { bs = s; best = a; }
    }
    if (best >= 0) { addM(best, b); return true; }
    nearA(BX[b], BY[b], 800, ca);
    for (int q = (int)ca.size() - 1; q > 0; q--) swap(ca[q], ca[rnd(q + 1)]);
    for (int a : ca) {
        if (inRange(a, b) || !fits(a, b)) continue;
        long long r2 = 4LL * SP[A[a].t].r * SP[A[a].t].r;
        if (d2(A[a].x, A[a].y, BX[b], BY[b]) > r2) continue;
        int sx, sy;
        if (findSite(A[a].mem, b, A[a].t, sx, sy)) { reloc(a, sx, sy); addM(a, b); return true; }
    }
    if (urand() > pUpgrade) return false;
    long long room = before - curCost;
    int bestA = -1, bestT = 0, bx = 0, by = 0;
    long long bestD = room;
    for (int a : ca) {
        for (int t = 0; t < 4; t++) {
            if (t == A[a].t) continue;
            int c = SP[t].cap, r = SP[t].r;
            if (A[a].L[0] + BP[b][0] > c || A[a].L[1] + BP[b][1] > c || A[a].L[2] + BP[b][2] > c) continue;
            if (SP[t].con - A[a].cost >= bestD) continue;
            long long lim = 2LL * max(r, SP[A[a].t].r);
            if (d2(A[a].x, A[a].y, BX[b], BY[b]) > lim * lim) continue;
            long long r2 = (long long)r * r;
            bool allin = d2(A[a].x, A[a].y, BX[b], BY[b]) <= r2;
            for (int i : A[a].mem)
                if (allin && d2(A[a].x, A[a].y, BX[i], BY[i]) > r2) allin = false;
            int sx = A[a].x, sy = A[a].y;
            long long nc;
            if (allin) nc = costOf(t, sx, sy);
            else if (findSite(A[a].mem, b, t, sx, sy)) nc = SP[t].con;
            else continue;
            if (nc - A[a].cost < bestD) { bestD = nc - A[a].cost; bestA = a; bestT = t; bx = sx; by = sy; }
        }
    }
    if (bestA < 0) return false;
    setType(bestA, bestT);
    if (bx != A[bestA].x || by != A[bestA].y) reloc(bestA, bx, by);
    addM(bestA, b);
    return true;
}

static bool insertEject(int b, vector<int> &EP) {
    static vector<int> ca;
    nearA(BX[b], BY[b], 800, ca);
    int bestA = -1, bestN = 0, bestE[3] = {0, 0, 0}, bsx = 0, bsy = 0;
    double bestS = 1e18;
    for (int a : ca) {
        int t = A[a].t, r = SP[t].r, cap = SP[t].cap;
        if (BP[b][0] > cap || BP[b][1] > cap || BP[b][2] > cap) continue;
        int sx = A[a].x, sy = A[a].y;
        if (!inRange(a, b)) {
            if (d2(A[a].x, A[a].y, BX[b], BY[b]) > 4LL * r * r) continue;
            if (!findSite(A[a].mem, b, t, sx, sy)) continue;
        }
        int e[3];
        for (int d = 0; d < 3; d++) e[d] = A[a].L[d] + BP[b][d] - cap;
        const auto &m = A[a].mem;
        int M = (int)m.size();
        auto ok1 = [&](int s0, int s1, int s2) { return s0 >= e[0] && s1 >= e[1] && s2 >= e[2]; };
        if (e[0] <= 0 && e[1] <= 0 && e[2] <= 0) {
            double s = urand() * 1e-3;
            if (s < bestS) { bestS = s; bestA = a; bestN = 0; bsx = sx; bsy = sy; }
            continue;
        }
        for (int p = 0; p < M; p++) {
            int i = m[p];
            double s = pw[i] + 0.01 + urand() * 1e-3;
            if (s >= bestS) continue;
            if (ok1(BP[i][0], BP[i][1], BP[i][2])) { bestS = s; bestA = a; bestN = 1; bestE[0] = i; bsx = sx; bsy = sy; }
        }
        for (int p = 0; p < M; p++)
            for (int q = p + 1; q < M; q++) {
                int i = m[p], j = m[q];
                double s = pw[i] + pw[j] + 0.02 + urand() * 1e-3;
                if (s >= bestS) continue;
                if (ok1(BP[i][0] + BP[j][0], BP[i][1] + BP[j][1], BP[i][2] + BP[j][2])) {
                    bestS = s; bestA = a; bestN = 2; bestE[0] = i; bestE[1] = j; bsx = sx; bsy = sy;
                }
            }
        if (M <= 40)
            for (int p = 0; p < M; p++)
                for (int q = p + 1; q < M; q++) {
                    int i = m[p], j = m[q];
                    if (pw[i] + pw[j] + 1 + 0.03 >= bestS) continue;
                    for (int u = q + 1; u < M; u++) {
                        int k = m[u];
                        double s = pw[i] + pw[j] + pw[k] + 0.03 + urand() * 1e-3;
                        if (s >= bestS) continue;
                        if (ok1(BP[i][0] + BP[j][0] + BP[k][0], BP[i][1] + BP[j][1] + BP[k][1],
                                BP[i][2] + BP[j][2] + BP[k][2])) {
                            bestS = s; bestA = a; bestN = 3; bestE[0] = i; bestE[1] = j; bestE[2] = k; bsx = sx; bsy = sy;
                        }
                    }
                }
    }
    if (bestA < 0) return false;
    if (bsx != A[bestA].x || bsy != A[bestA].y) reloc(bestA, bsx, bsy);
    for (int q = 0; q < bestN; q++) { delM(bestA, bestE[q]); pushEP(EP, bestE[q]); }
    addM(bestA, b);
    return true;
}

// Mouvements aléatoires valides autour de b (déplacement ou échange de bâtiments entre antennes).
static void perturb(int b) {
    static vector<int> pl, ca, opts;
    nearB(BX[b], BY[b], 300, pl);
    if (pl.empty()) return;
    for (int it = 0; it < nPerturb; it++) {
        int i = pl[rnd((int)pl.size())];
        int a1 = asg[i];
        if (a1 < 0) continue;
        nearA(BX[i], BY[i], 400, ca);
        opts.clear();
        for (int a : ca)
            if (a != a1 && inRange(a, i)) opts.push_back(a);
        if (opts.empty()) continue;
        int a2 = opts[rnd((int)opts.size())];
        if (fits(a2, i)) { delM(a1, i); addM(a2, i); continue; }
        auto &m2 = A[a2].mem;
        if (m2.empty()) continue;
        int c1 = SP[A[a1].t].cap, c2 = SP[A[a2].t].cap;
        for (int tr = 0; tr < 3; tr++) {
            int j = m2[rnd((int)m2.size())];
            if (!inRange(a1, j)) continue;
            bool ok = true;
            for (int d = 0; d < 3 && ok; d++) {
                if (A[a1].L[d] - BP[i][d] + BP[j][d] > c1) ok = false;
                if (A[a2].L[d] - BP[j][d] + BP[i][d] > c2) ok = false;
            }
            if (ok) { delM(a1, i); delM(a2, j); addM(a2, i); addM(a1, j); break; }
        }
    }
}

// Si les bâtiments en attente tiennent dans une seule antenne moins chère que ce qu'on a économisé, on la pose.
static bool tryNewAnt(const vector<int> &EP, long long budget) {
    int L[3] = {0, 0, 0};
    for (int i : EP)
        for (int d = 0; d < 3; d++) L[d] += BP[i][d];
    for (int t = 0; t < 4; t++) {
        int c = SP[t].cap;
        if (L[0] > c || L[1] > c || L[2] > c) continue;
        int sx, sy;
        if (SP[t].con < budget && findSite(EP, -1, t, sx, sy)) {
            int a = newAnt(t, sx, sy);
            for (int i : EP) addM(a, i);
            return true;
        }
        if (SP[t].coff < budget) {
            int mnx = 1 << 30, mxx = -1, mny = 1 << 30, mxy = -1;
            for (int i : EP) { mnx = min(mnx, BX[i]); mxx = max(mxx, BX[i]); mny = min(mny, BY[i]); mxy = max(mxy, BY[i]); }
            int cx = (mnx + mxx) / 2, cy = (mny + mxy) / 2;
            long long r2 = (long long)SP[t].r * SP[t].r;
            for (int dx = 0; dx <= 1; dx++)
                for (int dy = 0; dy <= 1; dy++) {
                    int x = cx + dx, y = cy + dy;
                    bool ok = costOf(t, x, y) < budget;
                    for (int i : EP)
                        if (ok && d2(x, y, BX[i], BY[i]) > r2) ok = false;
                    if (ok) {
                        int a = newAnt(t, x, y);
                        for (int i : EP) addM(a, i);
                        return true;
                    }
                }
        }
    }
    return false;
}

static bool tryRemove(int k, int k2, int maxIter) {
    jBegin();
    curStamp++;
    long long before = curCost;
    vector<int> EP;
    for (int kk : {k, k2}) {
        if (kk < 0) continue;
        vector<int> mem = A[kk].mem;
        for (int i : mem) { delM(kk, i); pushEP(EP, i); }
        killA(kk);
    }
    for (int q = (int)EP.size() - 1; q > 0; q--) swap(EP[q], EP[rnd(q + 1)]);
    int it = 0;
    while (!EP.empty()) {
        if (++it > maxIter) { jRestore(); return false; }
        if (EP.size() <= 12 && tryNewAnt(EP, before - curCost)) { EP.clear(); break; }
        int b = EP.back();
        EP.pop_back();
        if (insertDirect(b, before)) { perturb(b); continue; }
        pw[b]++;
        if (!insertEject(b, EP)) { jRestore(); return false; }
        perturb(b);
    }
    vector<int> ids = jIds;
    for (size_t a = jOrig; a < A.size(); a++) ids.push_back((int)a);
    for (int a : ids) cleanupAnt(a);
    if (curCost >= before) { jRestore(); return false; }
    jCommit();
    return true;
}

// ---------- E/S ----------
static void writeSol(const char *path) {
    string tmp = string(path) + ".tmp";
    FILE *f = fopen(tmp.c_str(), "w");
    int m = 0;
    for (auto &a : A)
        if (a.alive && !a.mem.empty()) m++;
    fprintf(f, "%lld\n%d\n", curCost, m);
    for (auto &a : A) {
        if (!a.alive || a.mem.empty()) continue;
        fprintf(f, "%d %d %d %zu", a.t, a.x, a.y, a.mem.size());
        for (int i : a.mem) fprintf(f, " %d", i);
        fprintf(f, "\n");
    }
    fclose(f);
    rename(tmp.c_str(), path);
}

int main(int argc, char **argv) {
    if (argc < 5) { fprintf(stderr, "usage: pack in out secondes graine [maxIter] [perturb] [pUpgrade] [pPair]\n"); return 1; }
    double secs = atof(argv[3]);
    rng.seed(atoll(argv[4]));
    int maxIter = argc > 5 ? atoi(argv[5]) : 300;
    if (argc > 6) nPerturb = atoi(argv[6]);
    if (argc > 7) pUpgrade = atof(argv[7]);
    if (argc > 8) pPair = atof(argv[8]);
    FILE *f = fopen(argv[1], "r");
    if (fscanf(f, "%d", &n) != 1) return 1;
    BX.resize(n); BY.resize(n); BP.resize(n);
    for (int i = 0; i < n; i++) {
        if (fscanf(f, "%d %d %d %d %d", &BX[i], &BY[i], &BP[i][0], &BP[i][1], &BP[i][2]) != 5) return 1;
        ONB.insert(pkey(BX[i], BY[i]));
    }
    int m;
    if (fscanf(f, "%d", &m) != 1) return 1;
    A.resize(m);
    for (int a = 0; a < m; a++) {
        int k;
        if (fscanf(f, "%d %d %d %d", &A[a].t, &A[a].x, &A[a].y, &k) != 4) return 1;
        A[a].mem.resize(k);
        for (int q = 0; q < k; q++)
            if (fscanf(f, "%d", &A[a].mem[q]) != 1) return 1;
    }
    fclose(f);

    int mnx = BX[0], mxx = BX[0], mny = BY[0], mxy = BY[0];
    for (int i = 0; i < n; i++) { mnx = min(mnx, BX[i]); mxx = max(mxx, BX[i]); mny = min(mny, BY[i]); mxy = max(mxy, BY[i]); }
    X0 = mnx; Y0 = mny;
    BW = (mxx - mnx) / BG + 1; BH = (mxy - mny) / BG + 1;
    AW = (mxx - mnx) / AGS + 1; AH = (mxy - mny) / AGS + 1;
    bgrid.assign((size_t)BW * BH, {});
    for (int i = 0; i < n; i++) bgrid[cellOf(BX[i], X0, BG, BW) * BH + cellOf(BY[i], Y0, BG, BH)].push_back(i);
    agrid.assign((size_t)AW * AH, {});
    asg.assign(n, -1);
    pw.assign(n, 1);
    pstamp.assign(n, 0);
    jFlag.assign(m, 0);
    for (int a = 0; a < m; a++) {
        A[a].alive = true;
        A[a].cost = costOf(A[a].t, A[a].x, A[a].y);
        curCost += A[a].cost;
        A[a].L[0] = A[a].L[1] = A[a].L[2] = 0;
        for (int i : A[a].mem) {
            asg[i] = a;
            for (int d = 0; d < 3; d++) A[a].L[d] += BP[i][d];
        }
        agAdd(a);
    }
    long long start = curCost;
    jBegin();
    for (int a = 0; a < m; a++) cleanupAnt(a);
    jCommit();
    fprintf(stderr, "départ %lld, après nettoyage %lld\n", start, curCost);
    long long best = curCost;
    writeSol(argv[2]);

    auto t0 = chrono::steady_clock::now();
    auto el = [&]() { return chrono::duration<double>(chrono::steady_clock::now() - t0).count(); };
    vector<int> fails(A.size(), 0);
    long long tries = 0, wins = 0;
    double lastLog = 0, lastWrite = 0;
    bool dirty = false;
    while (true) {
        double t = el();
        if (t > secs) break;
        if (t - lastLog > 10) {
            fprintf(stderr, "%6.0fs  coût %lld  essais %lld  réussites %lld\n", t, curCost, tries, wins);
            lastLog = t;
        }
        if (dirty && t - lastWrite > 5) { writeSol(argv[2]); dirty = false; lastWrite = t; }
        int k = rnd((int)A.size());
        if (!A[k].alive) continue;
        if (fails.size() < A.size()) fails.resize(A.size(), 0);
        if (urand() * (1 + fails[k] / 4.0) > 1) continue;
        int k2 = -1;
        if (urand() < pPair) {
            static vector<int> nb;
            nearA(A[k].x, A[k].y, 600, nb);
            nb.erase(remove(nb.begin(), nb.end(), k), nb.end());
            if (!nb.empty()) k2 = nb[rnd((int)nb.size())];
        }
        tries++;
        if (tryRemove(k, k2, maxIter)) {
            wins++;
            if (curCost < best) { best = curCost; dirty = true; }
            fill(fails.begin(), fails.end(), 0);
        } else {
            fails[k]++;
        }
    }
    writeSol(argv[2]);
    fprintf(stderr, "fin : coût %lld  essais %lld  réussites %lld\n", curCost, tries, wins);
    return 0;
}
