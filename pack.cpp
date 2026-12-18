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
#include <cmath>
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
static int nShift = 4;
static double pTarget = 0.4;
static long long repairBudget = 0;
static int repairTries = 5;

static void pushEP(vector<int> &EP, int i) {
    if (pstamp[i] != curStamp) { pstamp[i] = curStamp; pw[i] = 1; }
    EP.push_back(i);
}

static double pUpgrade = 0.3, pPair = 0.3, pTriple = 0.3, pGreedy = 0.5;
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
    // Antenne mobile : on la déplace sur un toit à portée de b ; les bâtiments qui ne sont plus
    // à portée sont éjectés (au plus 4), puis éventuellement 1 ou 2 de plus pour la capacité.
    int shA = -1, shN = 0, shE[6] = {0, 0, 0, 0, 0, 0}, shx = 0, shy = 0;
    double shS = bestS;
    if (nShift > 0) {
        static vector<int> sitesT[4], R;
        bool got[4] = {false, false, false, false};
        for (int a : ca) {
            int t = A[a].t, r = SP[t].r, cap = SP[t].cap;
            if (BP[b][0] > cap || BP[b][1] > cap || BP[b][2] > cap) continue;
            long long r2 = (long long)r * r;
            if (d2(A[a].x, A[a].y, BX[b], BY[b]) > 4LL * r2) continue;
            if (!got[t]) { nearB(BX[b], BY[b], r, sitesT[t]); got[t] = true; }
            auto &st = sitesT[t];
            if (st.empty()) continue;
            for (int q = 0; q < nShift; q++) {
                int sidx = st[rnd((int)st.size())];
                int x = BX[sidx], y = BY[sidx];
                if (x == A[a].x && y == A[a].y) continue;
                int F[4], nF = 0;
                double sF = 0;
                bool bad = false;
                int L[3] = {A[a].L[0], A[a].L[1], A[a].L[2]};
                R.clear();
                for (int i : A[a].mem) {
                    if (d2(x, y, BX[i], BY[i]) > r2) {
                        if (nF == 4) { bad = true; break; }
                        F[nF++] = i;
                        sF += pw[i] + 0.01;
                        for (int d = 0; d < 3; d++) L[d] -= BP[i][d];
                    } else R.push_back(i);
                }
                if (bad) continue;
                double base = sF + urand() * 1e-3;
                if (base >= shS) continue;
                int e[3];
                for (int d = 0; d < 3; d++) e[d] = L[d] + BP[b][d] - cap;
                auto rec = [&](double sc, int nE, int e0, int e1) {
                    shS = sc; shA = a; shx = x; shy = y; shN = 0;
                    for (int u = 0; u < nF; u++) shE[shN++] = F[u];
                    if (nE > 0) shE[shN++] = e0;
                    if (nE > 1) shE[shN++] = e1;
                };
                if (e[0] <= 0 && e[1] <= 0 && e[2] <= 0) { rec(base, 0, 0, 0); continue; }
                int M = (int)R.size();
                for (int p = 0; p < M; p++) {
                    int i = R[p];
                    double sc = base + pw[i] + 0.01;
                    if (sc >= shS) continue;
                    if (BP[i][0] >= e[0] && BP[i][1] >= e[1] && BP[i][2] >= e[2]) rec(sc, 1, i, 0);
                }
                for (int p = 0; p < M; p++)
                    for (int qq = p + 1; qq < M; qq++) {
                        int i = R[p], j = R[qq];
                        double sc = base + pw[i] + pw[j] + 0.02;
                        if (sc >= shS) continue;
                        if (BP[i][0] + BP[j][0] >= e[0] && BP[i][1] + BP[j][1] >= e[1] && BP[i][2] + BP[j][2] >= e[2])
                            rec(sc, 2, i, j);
                    }
            }
        }
    }
    if (shA >= 0 && shS < bestS) {
        reloc(shA, shx, shy);
        for (int q = 0; q < shN; q++) { delM(shA, shE[q]); pushEP(EP, shE[q]); }
        addM(shA, b);
        return true;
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

// Phase « dérive » : déplacements / échanges valides, à coût constant, acceptés s'ils ne diminuent pas
// la somme des carrés des marges (on concentre la capacité libre sur peu d'antennes, plus faciles à supprimer).
static int nDrift = 200;
static double stallSec = 20, backSec = 120;
static int kickN = 3;
static inline double gval(int t, int l0, int l1, int l2) {
    double c = SP[t].cap, s = (c - max(l0, max(l1, l2))) / c;
    return s * s;
}
static long long driftAcc = 0;
static void drift(int M) {
    static vector<int> ca, opts;
    jBegin();
    for (int it = 0; it < M; it++) {
        int i = rnd(n);
        int a1 = asg[i];
        if (a1 < 0) continue;
        nearA(BX[i], BY[i], 400, ca);
        opts.clear();
        for (int a : ca)
            if (a != a1 && inRange(a, i)) opts.push_back(a);
        if (opts.empty()) continue;
        int a2 = opts[rnd((int)opts.size())];
        const int *L1 = A[a1].L, *L2 = A[a2].L;
        int t1 = A[a1].t, t2 = A[a2].t, c1 = SP[t1].cap, c2 = SP[t2].cap;
        double g0 = gval(t1, L1[0], L1[1], L1[2]) + gval(t2, L2[0], L2[1], L2[2]);
        if (fits(a2, i)) {
            double g1 = gval(t1, L1[0] - BP[i][0], L1[1] - BP[i][1], L1[2] - BP[i][2]) +
                        gval(t2, L2[0] + BP[i][0], L2[1] + BP[i][1], L2[2] + BP[i][2]);
            if (g1 >= g0) { delM(a1, i); addM(a2, i); driftAcc++; }
            continue;
        }
        auto &m2 = A[a2].mem;
        if (m2.empty()) continue;
        int j = m2[rnd((int)m2.size())];
        if (!inRange(a1, j)) continue;
        int n1[3], n2[3];
        bool ok = true;
        for (int d = 0; d < 3; d++) {
            n1[d] = L1[d] - BP[i][d] + BP[j][d];
            n2[d] = L2[d] - BP[j][d] + BP[i][d];
            if (n1[d] > c1 || n2[d] > c2) ok = false;
        }
        if (!ok) continue;
        double g1 = gval(t1, n1[0], n1[1], n1[2]) + gval(t2, n2[0], n2[1], n2[2]);
        if (g1 >= g0) { delM(a1, i); delM(a2, j); addM(a2, i); addM(a1, j); driftAcc++; }
    }
    jCommit();
}

// Pose une nouvelle antenne (toit + type) qui prend le plus de charge possible parmi les bâtiments en attente,
// au meilleur rapport charge couverte / coût, pour un coût < room. Retire de EP les bâtiments pris.
static bool placeGreedy(vector<int> &EP, long long room) {
    static vector<int> sites, cov, pick, bestPick;
    if (EP.size() < 2) return false;
    long long cx = 0, cy = 0;
    for (int i : EP) { cx += BX[i]; cy += BY[i]; }
    cx /= (long long)EP.size(); cy /= (long long)EP.size();
    nearB((int)cx, (int)cy, 350, sites);
    for (int q = (int)sites.size() - 1; q > 0; q--) swap(sites[q], sites[rnd(q + 1)]);
    if (sites.size() > 80) sites.resize(80);
    for (int i : EP) sites.push_back(i);
    double bestS = 0;
    int bestT = -1, bx = 0, by = 0;
    for (int s : sites) {
        int x = BX[s], y = BY[s];
        for (int t = 0; t < 4; t++) {
            if (SP[t].con >= room) continue;
            long long r2 = (long long)SP[t].r * SP[t].r;
            cov.clear();
            for (int i : EP)
                if (d2(x, y, BX[i], BY[i]) <= r2) cov.push_back(i);
            if (cov.size() < 2) continue;
            sort(cov.begin(), cov.end(), [](int a, int b) {
                return max(BP[a][0], max(BP[a][1], BP[a][2])) > max(BP[b][0], max(BP[b][1], BP[b][2]));
            });
            int L[3] = {0, 0, 0}, c = SP[t].cap;
            long long got = 0;
            pick.clear();
            for (int i : cov)
                if (L[0] + BP[i][0] <= c && L[1] + BP[i][1] <= c && L[2] + BP[i][2] <= c) {
                    for (int d = 0; d < 3; d++) L[d] += BP[i][d];
                    got += BP[i][0] + BP[i][1] + BP[i][2];
                    pick.push_back(i);
                }
            if (pick.size() < 2) continue;
            double sc = (double)got / SP[t].con * (1 + 0.05 * urand());
            if (sc > bestS) { bestS = sc; bestT = t; bx = x; by = y; bestPick = pick; }
        }
    }
    if (bestT < 0) return false;
    int a = newAnt(bestT, bx, by);
    for (int i : bestPick) addM(a, i);
    vector<int> rest;
    for (int i : EP)
        if (asg[i] < 0) rest.push_back(i);
    EP.swap(rest);
    return true;
}

static bool tryRemove(const vector<int> &ks, bool greedyNew, int maxIter) {
    jBegin();
    curStamp++;
    long long before = curCost;
    vector<int> EP;
    for (int kk : ks) {
        vector<int> mem = A[kk].mem;
        for (int i : mem) { delM(kk, i); pushEP(EP, i); }
        killA(kk);
    }
    if (greedyNew)
        for (size_t q = 1; q < ks.size(); q++)
            if (!placeGreedy(EP, before - curCost)) break;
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

// ---------- secousses (recherche locale itérée) ----------
static void soloAnt(int i) {
    for (int t = 0; t < 4; t++)
        if (BP[i][0] <= SP[t].cap && BP[i][1] <= SP[t].cap && BP[i][2] <= SP[t].cap) {
            int a = newAnt(t, BX[i], BY[i]);
            addM(a, i);
            return;
        }
}
// Démolit nk antennes voisines et reconstruit vite (le coût peut monter).
static void kick(int nk) {
    int k;
    do { k = rnd((int)A.size()); } while (!A[k].alive);
    static vector<int> nb;
    nearA(A[k].x, A[k].y, 800, nb);
    nb.erase(remove(nb.begin(), nb.end(), k), nb.end());
    for (int q = (int)nb.size() - 1; q > 0; q--) swap(nb[q], nb[rnd(q + 1)]);
    vector<int> ks = {k};
    for (int q = 0; q < (int)nb.size() && (int)ks.size() < nk; q++) ks.push_back(nb[q]);
    jBegin();
    curStamp++;
    vector<int> EP, rest;
    for (int kk : ks) {
        vector<int> mem = A[kk].mem;
        for (int i : mem) { delM(kk, i); EP.push_back(i); }
        killA(kk);
    }
    for (int q = (int)EP.size() - 1; q > 0; q--) swap(EP[q], EP[rnd(q + 1)]);
    // d'abord une nouvelle antenne bien placée, puis les voisines, puis le reste
    placeGreedy(EP, 1LL << 40);
    for (int b : EP)
        if (!insertDirect(b, -(1LL << 40))) rest.push_back(b);
    while (rest.size() >= 2 && placeGreedy(rest, 1LL << 40)) {}
    for (int b : rest) soloAnt(b);
    vector<int> ids = jIds;
    for (size_t a = jOrig; a < A.size(); a++) ids.push_back((int)a);
    for (int a : ids) cleanupAnt(a);
    jCommit();
}

static vector<Ant> bestA;
static long long bestCost = 1LL << 60;
static void saveBest() {
    bestA.clear();
    for (auto &a : A)
        if (a.alive && !a.mem.empty()) bestA.push_back(a);
    bestCost = curCost;
}
static void loadState(const vector<Ant> &S) {
    A = S;
    for (auto &v : agrid) v.clear();
    fill(asg.begin(), asg.end(), -1);
    curCost = 0;
    for (int a = 0; a < (int)A.size(); a++) {
        A[a].alive = true;
        for (int i : A[a].mem) asg[i] = a;
        curCost += A[a].cost;
        agAdd(a);
    }
    jFlag.assign(A.size(), 0);
}

// Construction gloutonne aléatoire (si l'entrée n'a aucune antenne) : pour chaque bâtiment non couvert,
// pris dans un ordre aléatoire, on pose l'antenne (toit à portée + type) qui sert le plus de demande par euro.
static void construct() {
    static vector<int> sites, cov, pick, bestPick;
    vector<int> order(n);
    for (int i = 0; i < n; i++) order[i] = i;
    for (int q = n - 1; q > 0; q--) swap(order[q], order[rnd(q + 1)]);
    jBegin();
    for (int b : order) {
        if (asg[b] >= 0) continue;
        double bestS = -1;
        int bt = -1, bx = 0, by = 0;
        for (int t = 0; t < 4; t++) {
            int r = SP[t].r, c = SP[t].cap;
            if (BP[b][0] > c || BP[b][1] > c || BP[b][2] > c) continue;
            nearB(BX[b], BY[b], r, sites);
            for (int q = (int)sites.size() - 1; q > 0; q--) swap(sites[q], sites[rnd(q + 1)]);
            if (sites.size() > 40) sites.resize(40);
            for (int s : sites) {
                int x = BX[s], y = BY[s];
                nearB(x, y, r, cov);
                cov.erase(remove_if(cov.begin(), cov.end(), [&](int i) { return asg[i] >= 0 || i == b; }), cov.end());
                if (urand() < 0.5)
                    sort(cov.begin(), cov.end(), [](int a, int bb) {
                        return max(BP[a][0], max(BP[a][1], BP[a][2])) > max(BP[bb][0], max(BP[bb][1], BP[bb][2]));
                    });
                else
                    for (int q = (int)cov.size() - 1; q > 0; q--) swap(cov[q], cov[rnd(q + 1)]);
                int L[3] = {BP[b][0], BP[b][1], BP[b][2]};
                double got = max(L[0], max(L[1], L[2]));
                pick.clear();
                pick.push_back(b);
                for (int i : cov)
                    if (L[0] + BP[i][0] <= c && L[1] + BP[i][1] <= c && L[2] + BP[i][2] <= c) {
                        for (int d = 0; d < 3; d++) L[d] += BP[i][d];
                        got += max(BP[i][0], max(BP[i][1], BP[i][2]));
                        pick.push_back(i);
                    }
                double sc = got / SP[t].con * (1 + 0.1 * urand());
                if (sc > bestS) { bestS = sc; bt = t; bx = x; by = y; bestPick = pick; }
            }
        }
        int a = newAnt(bt, bx, by);
        for (int i : bestPick) addM(a, i);
    }
    jCommit();
}

// Réparation : place les bâtiments en attente (entrée partielle) par la file d'éjection.
// before = coût à ne pas dépasser à la fin. Renvoie vrai si tout est placé (état validé), sinon annule.
static bool repairEP(vector<int> EP, long long before, int maxIter) {
    jBegin();
    curStamp++;
    for (int i : EP) { pstamp[i] = curStamp; pw[i] = 1; }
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
    fprintf(f, "%lld\n%zu\n", bestCost, bestA.size());
    for (auto &a : bestA) {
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
    if (argc > 9) nDrift = atoi(argv[9]);
    if (argc > 10) pTriple = atof(argv[10]);
    if (argc > 11) pGreedy = atof(argv[11]);
    if (argc > 12) stallSec = atof(argv[12]);
    if (argc > 13) kickN = atoi(argv[13]);
    if (argc > 14) backSec = atof(argv[14]);
    if (argc > 15) nShift = atoi(argv[15]);
    if (argc > 16) pTarget = atof(argv[16]);
    if (argc > 17) repairBudget = atoll(argv[17]);
    if (argc > 18) repairTries = atoi(argv[18]);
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
    if (m == 0) construct();
    {   // entrée partielle (bâtiments non affectés) : on les place d'abord, sinon échec (code 2)
        vector<int> U;
        for (int i = 0; i < n; i++)
            if (asg[i] < 0) U.push_back(i);
        if (!U.empty() && m > 0) {
            long long before = curCost + repairBudget;
            for (int q = (int)U.size() - 1; q > 0; q--) swap(U[q], U[rnd(q + 1)]);
            bool ok = false;
            for (int tr = 0; tr < repairTries && !ok; tr++) ok = repairEP(U, before, maxIter);
            if (!ok) { fprintf(stderr, "réparation impossible (%zu bâtiments en attente)\n", U.size()); return 2; }
            fprintf(stderr, "réparation réussie : %zu bâtiments placés, coût %lld\n", U.size(), curCost);
        }
    }
    long long start = curCost;
    jBegin();
    for (int a = 0; a < m; a++) cleanupAnt(a);
    jCommit();
    fprintf(stderr, "départ %lld, après nettoyage %lld\n", start, curCost);
    long long best = curCost;
    saveBest();
    writeSol(argv[2]);

    auto t0 = chrono::steady_clock::now();
    auto el = [&]() { return chrono::duration<double>(chrono::steady_clock::now() - t0).count(); };
    vector<int> fails(A.size(), 0);
    long long tries = 0, wins = 0, kicks = 0, lastBest = best;
    double lastWinT = 0, lastBestT = 0;
    double lastLog = 0, lastWrite = 0;
    bool dirty = false;
    while (true) {
        double t = el();
        if (t > secs) break;
        if (t - lastLog > 10) {
            fprintf(stderr, "%6.0fs  coût %lld  meilleur %lld  essais %lld  réussites %lld  secousses %lld\n", t, curCost, best, tries, wins, kicks);
            lastLog = t;
        }
        if (dirty && t - lastWrite > 5) { writeSol(argv[2]); dirty = false; lastWrite = t; }
        if (stallSec > 0 && t - lastWinT > stallSec) {
            if (curCost > best && t - lastBestT > backSec) { loadState(bestA); fails.assign(A.size(), 0); lastBestT = t; }
            kick(kickN);
            kicks++;
            fails.assign(A.size(), 0);
            lastWinT = t;
        }
        if (best < lastBest) { lastBest = best; lastBestT = t; }
        if (nDrift > 0) drift(nDrift);
        int k = rnd((int)A.size());
        if (!A[k].alive) continue;
        if (urand() < pTarget) {  // tournoi : l'antenne dont les voisines peuvent le mieux absorber la charge
            static vector<int> nbT;
            double bs = -1;
            for (int q = 0; q < 6; q++) {
                int c = rnd((int)A.size());
                if (!A[c].alive) continue;
                nearA(A[c].x, A[c].y, 2 * SP[A[c].t].r, nbT);
                double S[3] = {0, 0, 0};
                for (int a : nbT)
                    if (a != c)
                        for (int d = 0; d < 3; d++) S[d] += SP[A[a].t].cap - A[a].L[d];
                double v = 1e18;
                for (int d = 0; d < 3; d++) v = min(v, S[d] / max(1, A[c].L[d]));
                v *= 1 + 0.2 * urand();
                if (v > bs) { bs = v; k = c; }
            }
        } else if (urand() < 0.5) {  // tournoi : l'antenne qui a le plus de marge parmi 4 tirées au hasard
            double bs = -1;
            for (int q = 0; q < 4; q++) {
                int c = rnd((int)A.size());
                if (!A[c].alive) continue;
                double s = sqrt(gval(A[c].t, A[c].L[0], A[c].L[1], A[c].L[2]));
                if (s > bs) { bs = s; k = c; }
            }
        }
        if (fails.size() < A.size()) fails.resize(A.size(), 0);
        if (urand() * (1 + fails[k] / 4.0) > 1) continue;
        vector<int> ks = {k};
        bool greedyNew = false;
        if (urand() < pPair) {
            static vector<int> nb;
            nearA(A[k].x, A[k].y, 600, nb);
            nb.erase(remove(nb.begin(), nb.end(), k), nb.end());
            for (int q = (int)nb.size() - 1; q > 0; q--) swap(nb[q], nb[rnd(q + 1)]);
            int extra = urand() < pTriple ? 2 : 1;
            for (int q = 0; q < (int)nb.size() && q < extra; q++) ks.push_back(nb[q]);
            greedyNew = urand() < pGreedy;
        }
        tries++;
        if (tryRemove(ks, greedyNew, maxIter)) {
            wins++;
            if (curCost < best) { best = curCost; saveBest(); dirty = true; }
            lastWinT = el();
            fill(fails.begin(), fails.end(), 0);
        } else {
            fails[k]++;
        }
    }
    writeSol(argv[2]);
    fprintf(stderr, "fin : meilleur %lld  essais %lld  réussites %lld  secousses %lld\n", best, tries, wins, kicks);
    return 0;
}
