// Adapted from lajci g10-v11, commit 46e483c751bdad9ffd5fdb9e8b3797bb5fdf107e.
// Copyright the original authors; MIT license in LICENSE-LAJCI.
// Single-threaded search with independently audited incremental evaluation.
#include <bits/stdc++.h>
#include "json.hpp"
using namespace std;
using json = nlohmann::json;

struct Inst {
  int D, S, R, T, U, N, P, O, PP, A, SH;
  vector<string> shiftNames, roomId, otId, nurseId, pid;
  long long wAge, wSkill, wCont, wExc, wOpen, wTr, wDelay, wUns;
  vector<int> cap;
  vector<char> mand, isOcc;
  vector<int> gender, age, los, rel, last, dur, surg, fixRoom;
  vector<vector<char>> incompat;
  vector<vector<int>> wl, sk;
  vector<int> nskill;
  vector<int> maxload;  // N*S, -1 not working
  vector<vector<int>> working; // per shift
  vector<int> surMax, otAvail; // U*D, T*D
};
Inst I;

static long long HW = 1000;      // per hard unit (raised if soft weights are large)
static long long HMAND = 20000;  // per unscheduled mandatory

void readInst(const string& fn) {
  ifstream is(fn); json j; is >> j;
  I.D = j["days"]; I.SH = (int)j["shift_types"].size(); I.S = I.D * I.SH;
  for (auto& s : j["shift_types"]) I.shiftNames.push_back(s);
  map<string,int> ageMap; int ai = 0;
  for (auto& a : j["age_groups"]) ageMap[a] = ai++;
  I.A = ai;
  auto& w = j["weights"];
  I.wAge = w["room_mixed_age"]; I.wSkill = w["room_nurse_skill"]; I.wCont = w["continuity_of_care"];
  I.wExc = w["nurse_eccessive_workload"]; I.wOpen = w["open_operating_theater"]; I.wTr = w["surgeon_transfer"];
  I.wDelay = w["patient_delay"]; I.wUns = w["unscheduled_optional"];
  map<string,int> roomMap, otMap, surMap;
  for (auto& r : j["rooms"]) { roomMap[r["id"]] = I.roomId.size(); I.roomId.push_back(r["id"]); I.cap.push_back(r["capacity"]); }
  I.R = I.roomId.size();
  for (auto& t : j["operating_theaters"]) { otMap[t["id"]] = I.otId.size(); I.otId.push_back(t["id"]); for (auto& x : t["availability"]) I.otAvail.push_back(x); }
  I.T = I.otId.size();
  int u = 0;
  for (auto& s : j["surgeons"]) { surMap[s["id"]] = u++; for (auto& x : s["max_surgery_time"]) I.surMax.push_back(x); }
  I.U = u;
  I.P = j["patients"].size(); I.O = j["occupants"].size(); I.PP = I.P + I.O;
  auto addCommon = [&](json& p) {
    I.pid.push_back(p["id"]);
    I.gender.push_back(p["gender"] == "A" ? 0 : 1);
    I.age.push_back(ageMap[p["age_group"]]);
    I.los.push_back(p["length_of_stay"]);
    vector<int> a, b;
    for (auto& x : p["workload_produced"]) a.push_back(x);
    for (auto& x : p["skill_level_required"]) b.push_back(x);
    I.wl.push_back(a); I.sk.push_back(b);
  };
  for (auto& p : j["patients"]) {
    addCommon(p);
    I.mand.push_back(p["mandatory"] ? 1 : 0); I.isOcc.push_back(0);
    I.rel.push_back(p["surgery_release_day"]);
    I.last.push_back(p.contains("surgery_due_day") && !p["surgery_due_day"].is_null() ? (int)p["surgery_due_day"] : I.D - 1);
    I.dur.push_back(p["surgery_duration"]); I.surg.push_back(surMap[p["surgeon_id"]]);
    vector<char> inc(I.R, 0);
    for (auto& x : p["incompatible_room_ids"]) inc[roomMap[x]] = 1;
    I.incompat.push_back(inc); I.fixRoom.push_back(-1);
  }
  for (auto& p : j["occupants"]) {
    addCommon(p);
    I.mand.push_back(1); I.isOcc.push_back(1); I.rel.push_back(0); I.last.push_back(0);
    I.dur.push_back(0); I.surg.push_back(-1); I.incompat.push_back(vector<char>(I.R, 0));
    I.fixRoom.push_back(roomMap[p["room_id"]]);
  }
  for (int p = 0; p < I.P; p++) {
    if (I.rel[p] < 0 || I.last[p] >= I.D || I.last[p] < I.rel[p])
      throw runtime_error("invalid patient admission window");
  }
  I.N = j["nurses"].size();
  I.maxload.assign(I.N * I.S, -1); I.working.assign(I.S, {});
  map<string,int> shMap; for (int k = 0; k < (int)I.shiftNames.size(); k++) shMap[I.shiftNames[k]] = k;
  int n = 0;
  for (auto& nu : j["nurses"]) {
    I.nurseId.push_back(nu["id"]); I.nskill.push_back(nu["skill_level"]);
    for (auto& ws : nu["working_shifts"]) {
      int s = (int)ws["day"] * I.SH + shMap[ws["shift"]];
      I.maxload[n * I.S + s] = ws["max_load"]; I.working[s].push_back(n);
    }
    n++;
  }
}

struct Xoshiro {
  using result_type = uint64_t;
  uint64_t s[4];
  static constexpr uint64_t min() { return 0; }
  static constexpr uint64_t max() { return ~0ULL; }
  static inline uint64_t rotl(uint64_t x, int k) { return (x << k) | (x >> (64 - k)); }
  void seed(uint64_t v) { for (int i = 0; i < 4; i++) { v += 0x9e3779b97f4a7c15ULL; uint64_t z = v; z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL; z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL; s[i] = z ^ (z >> 31); } }
  inline uint64_t operator()() {
    uint64_t r = rotl(s[1] * 5, 7) * 9, t = s[1] << 17;
    s[2] ^= s[0]; s[3] ^= s[1]; s[1] ^= s[2]; s[0] ^= s[3]; s[2] ^= t; s[3] = rotl(s[3], 45);
    return r;
  }
};

struct State {
  int D, S, R, T, N;
  vector<int> adm, room, ot;
  vector<vector<int>> rd; // room-day lists
  vector<int> rdCnt, rdG; // rdG: 2 per key
  vector<int> rdAge;      // A per key
  vector<int> rdMn, rdMx;
  vector<int> nurse;      // R*S
  vector<int> load;       // N*S
  vector<int> pcnt;       // PP*N
  vector<int> pdist;
  vector<int> otLoad, otCnt, surLoad, surOt, surDist;
  long long soft = 0, hard = 0;
  Xoshiro rng;

  void init(uint64_t seed) {
    D = I.D; S = I.S; R = I.R; T = I.T; N = I.N;
    rng.seed(seed);
    adm.assign(I.PP, -1); room.assign(I.PP, -1); ot.assign(I.PP, -1);
    rd.assign(R * D, {}); rdCnt.assign(R * D, 0); rdG.assign(R * D * 2, 0); rdAge.assign(R * D * I.A, 0); rdMn.assign(R * D, -1); rdMx.assign(R * D, -1);
    nurse.assign(R * S, -1); load.assign(N * S, 0);
    pcnt.assign(I.PP * N, 0); pdist.assign(I.PP, 0);
    otLoad.assign(T * D, 0); otCnt.assign(T * D, 0); surLoad.assign(I.U * D, 0); surOt.assign(I.U * D * T, 0); surDist.assign(I.U * D, 0);
    soft = 0; hard = 0;
    for (int p = 0; p < I.P; p++) { if (I.mand[p]) hard += HMAND; else soft += I.wUns; }
    for (int r = 0; r < R; r++) for (int s = 0; s < S; s++) {
      auto& w = I.working[s];
      nurse[r * S + s] = w.empty() ? -1 : w[rng() % w.size()];
    }
    for (int p = I.P; p < I.PP; p++) insert(p, 0, I.fixRoom[p], -1);
  }
  inline long long rdSoft(int key) {
    const int* a = &rdAge[key * I.A]; int mn = -1, mx = -1;
    for (int g = 0; g < I.A; g++) if (a[g]) { if (mn < 0) mn = g; mx = g; }
    return mn < 0 ? 0 : (mx - mn) * I.wAge;
  }
  inline long long rdHard(int key, int r) {
    long long h = 0;
    if (rdCnt[key] > I.cap[r]) h += (rdCnt[key] - I.cap[r]) * HW;
    if (rdG[2 * key] > 0 && rdG[2 * key + 1] > 0) h += HW;
    return h;
  }
  inline long long excess(int n, int s) {
    int e = load[n * S + s] - I.maxload[n * S + s];
    return e > 0 ? e * I.wExc : 0;
  }
  inline long long otCost(int key, int t, int d) {
    long long c = otCnt[key] > 0 ? I.wOpen : 0;
    // hard
    return c;
  }
  void addNurseLoad(int n, int s, int w) {
    soft -= excess(n, s); load[n * S + s] += w; soft += excess(n, s);
  }
  inline void ageRange(int key, int& mn, int& mx) {
    const int* a = &rdAge[key * I.A]; mn = -1; mx = -1;
    for (int g = 0; g < I.A; g++) if (a[g]) { if (mn < 0) mn = g; mx = g; }
  }
  void insert(int p, int d, int r, int t) {
    adm[p] = d; room[p] = r; ot[p] = t;
    const int SH = I.SH, A = I.A;
    int los = I.los[p], e = min(D, d + los);
    const int* wl = I.wl[p].data(); const int* sk = I.sk[p].data();
    int* pc = &pcnt[p * N];
    int g = I.gender[p], ag = I.age[p], cap = I.cap[r];
    long long ds = 0, dh = 0; int pd = 0;
    const long long wAge = I.wAge, wExc = I.wExc, wSkill = I.wSkill;
    for (int dd = d; dd < e; dd++) {
      int key = r * D + dd;
      int* ac = &rdAge[key * A];
      if (rdCnt[key] == 0) { rdMn[key] = rdMx[key] = ag; }
      else {
        int mn = rdMn[key], mx = rdMx[key];
        if (ag < mn) { ds += (mn - ag) * wAge; rdMn[key] = ag; }
        else if (ag > mx) { ds += (ag - mx) * wAge; rdMx[key] = ag; }
      }
      ac[ag]++;
      if (rdCnt[key]++ >= cap) dh += HW;
      if (rdG[2 * key + g]++ == 0 && rdG[2 * key + 1 - g] > 0) dh += HW;
      rd[key].push_back(p);
      int base = (dd - d) * SH, sb = dd * SH;
      for (int k = 0; k < SH; k++) {
        int s = sb + k, n = nurse[r * S + s], i = base + k;
        if (n < 0) { dh += HW; continue; }
        int idx = n * S + s, ml = I.maxload[idx];
        int L0 = load[idx], L1 = L0 + wl[i];
        load[idx] = L1;
        ds += (max(0, L1 - ml) - max(0, L0 - ml)) * wExc;
        int dif = sk[i] - I.nskill[n]; if (dif > 0) ds += dif * wSkill;
        if (pc[n]++ == 0) pd++;
      }
    }
    pdist[p] += pd;
    ds += pdist[p] * I.wCont;
    soft += ds; hard += dh;
    if (I.isOcc[p]) return;
    int key = t * D + d, du = I.dur[p];
    if (otCnt[key]++ == 0) soft += I.wOpen;
    { int a = I.otAvail[key]; long long b = max(0, otLoad[key] - a); otLoad[key] += du; hard += (max(0, otLoad[key] - a) - b) * HW; }
    int u = I.surg[p], sk2 = u * D + d;
    { int a = I.surMax[sk2]; long long b = max(0, surLoad[sk2] - a); surLoad[sk2] += du; hard += (max(0, surLoad[sk2] - a) - b) * HW; }
    if (surOt[sk2 * T + t]++ == 0) { if (surDist[sk2] >= 1) soft += I.wTr; surDist[sk2]++; }
    soft += (d - I.rel[p]) * I.wDelay;
    if (I.mand[p]) hard -= HMAND; else soft -= I.wUns;
  }
  void remove(int p) {
    int d = adm[p], r = room[p], t = ot[p];
    const int SH = I.SH, A = I.A;
    int los = I.los[p], e = min(D, d + los);
    const int* wl = I.wl[p].data(); const int* sk = I.sk[p].data();
    int* pc = &pcnt[p * N];
    int g = I.gender[p], ag = I.age[p], cap = I.cap[r];
    long long ds = 0, dh = 0;
    const long long wAge = I.wAge, wExc = I.wExc, wSkill = I.wSkill;
    ds -= pdist[p] * I.wCont;
    for (int dd = d; dd < e; dd++) {
      int key = r * D + dd;
      int* ac = &rdAge[key * A];
      if (--ac[ag] == 0 && (ag == rdMn[key] || ag == rdMx[key])) {
        int mn0 = rdMn[key], mx0 = rdMx[key], mn, mx;
        ageRange(key, mn, mx);
        int o = mx0 - mn0, nw = mn < 0 ? 0 : mx - mn;
        ds += (nw - o) * wAge; rdMn[key] = mn; rdMx[key] = mx;
      }
      if (--rdCnt[key] >= cap) dh -= HW;
      if (--rdG[2 * key + g] == 0 && rdG[2 * key + 1 - g] > 0) dh -= HW;
      auto& v = rd[key];
      for (size_t i = 0; i < v.size(); i++) if (v[i] == p) { v[i] = v.back(); v.pop_back(); break; }
      int base = (dd - d) * SH, sb = dd * SH;
      for (int k = 0; k < SH; k++) {
        int s = sb + k, n = nurse[r * S + s], i = base + k;
        if (n < 0) { dh -= HW; continue; }
        int idx = n * S + s, ml = I.maxload[idx];
        int L0 = load[idx], L1 = L0 - wl[i];
        load[idx] = L1;
        ds += (max(0, L1 - ml) - max(0, L0 - ml)) * wExc;
        int dif = sk[i] - I.nskill[n]; if (dif > 0) ds -= dif * wSkill;
        if (--pc[n] == 0) pdist[p]--;
      }
    }
    soft += ds; hard += dh;
    adm[p] = -1; room[p] = -1; ot[p] = -1;
    if (I.isOcc[p]) return;
    int key = t * D + d, du = I.dur[p];
    if (--otCnt[key] == 0) soft -= I.wOpen;
    { int a = I.otAvail[key]; long long b = max(0, otLoad[key] - a); otLoad[key] -= du; hard += (max(0, otLoad[key] - a) - b) * HW; }
    int u = I.surg[p], sk2 = u * D + d;
    { int a = I.surMax[sk2]; long long b = max(0, surLoad[sk2] - a); surLoad[sk2] -= du; hard += (max(0, surLoad[sk2] - a) - b) * HW; }
    if (--surOt[sk2 * T + t] == 0) { surDist[sk2]--; if (surDist[sk2] >= 1) soft -= I.wTr; }
    soft -= (d - I.rel[p]) * I.wDelay;
    if (I.mand[p]) hard += HMAND; else soft += I.wUns;
  }
  void setNurse(int r, int s, int n2) {
    int key = r * S + s, n1 = nurse[key];
    if (n1 == n2) return;
    int d = s / I.SH, sum = 0;
    for (int q : rd[r * D + d]) {
      int i = s - adm[q] * I.SH, w = I.wl[q][i], rq = I.sk[q][i];
      sum += w;
      int* pc = &pcnt[q * N];
      if (n1 >= 0) {
        int dif = rq - I.nskill[n1]; if (dif > 0) soft -= dif * I.wSkill;
        if (--pc[n1] == 0) { pdist[q]--; soft -= I.wCont; }
      } else hard -= HW;
      if (n2 >= 0) {
        int dif = rq - I.nskill[n2]; if (dif > 0) soft += dif * I.wSkill;
        if (pc[n2]++ == 0) { pdist[q]++; soft += I.wCont; }
      } else hard += HW;
    }
    if (n1 >= 0) addNurseLoad(n1, s, -sum);
    if (n2 >= 0) addNurseLoad(n2, s, sum);
    nurse[key] = n2;
  }
  long long obj() const { return soft + hard; }
  void loadFrom(const vector<int>& a, const vector<int>& rm, const vector<int>& o, const vector<int>& nu) {
    for (int p = 0; p < I.P; p++) if (adm[p] >= 0) remove(p);
    for (int r = 0; r < R; r++) for (int s = 0; s < S; s++) setNurse(r, s, nu[r * S + s]);
    for (int p = 0; p < I.P; p++) if (a[p] >= 0) insert(p, a[p], rm[p], o[p]);
  }
};

#include "recount.h"
#include "warm_start.h"

static uint64_t evaluatedMoves = 0, auditedMoves = 0, requiredAudit = 0;
static string outputPath, startPath;
static double initialTemperature = 200;
static void audit(const State& st) { if (requiredAudit) recount(st); }

struct Best { long long cost = LLONG_MAX; vector<int> adm, room, ot, nurse;
};
Best gbest;
chrono::steady_clock::time_point T0;
double elapsed() { return chrono::duration<double>(chrono::steady_clock::now() - T0).count(); }

void writeSol(const string& fn) {
  struct Serialization {
    vector<string> patient, room, theater, nurse, assignment;
    vector<vector<int>> working, rooms;
    string buffer;
    Serialization() : working(I.N), rooms(I.N * I.S) {
      for (const auto& id : I.pid) patient.push_back("{\"id\":" + json(id).dump() + ",\"admission_day\":");
      for (const auto& id : I.roomId) room.push_back(json(id).dump());
      for (const auto& id : I.otId) theater.push_back(json(id).dump());
      for (const auto& id : I.nurseId) nurse.push_back("{\"id\":" + json(id).dump() + ",\"assignments\":[");
      for (int s = 0; s < I.S; ++s)
        assignment.push_back("{\"day\":" + to_string(s / I.SH) + ",\"shift\":" + json(I.shiftNames[s % I.SH]).dump() + ",\"rooms\":[");
      for (int n = 0; n < I.N; ++n) for (int s = 0; s < I.S; ++s)
        if (I.maxload[n * I.S + s] >= 0) working[n].push_back(s);
      buffer.reserve(4096 + I.P * 100 + I.R * I.S * 16 + I.N * I.S * 40);
    }
  };
  static Serialization cache;
  for (auto& rooms : cache.rooms) rooms.clear();
  for (int r = 0; r < I.R; ++r) for (int s = 0; s < I.S; ++s) {
    int n = gbest.nurse[r * I.S + s];
    if (n >= 0) cache.rooms[n * I.S + s].push_back(r);
  }
  string& buffer = cache.buffer;
  buffer.clear(); buffer += "{\"patients\":[";
  for (int p = 0; p < I.P; p++) {
    if (p) buffer += ',';
    buffer += cache.patient[p];
    if (gbest.adm[p] < 0) buffer += "\"none\"";
    else {
      buffer += to_string(gbest.adm[p]); buffer += ",\"room\":";
      buffer += cache.room[gbest.room[p]]; buffer += ",\"operating_theater\":";
      buffer += cache.theater[gbest.ot[p]];
    }
    buffer += '}';
  }
  buffer += "],\"nurses\":[";
  for (int n = 0; n < I.N; n++) {
    if (n) buffer += ',';
    buffer += cache.nurse[n];
    bool first = true;
    for (int s : cache.working[n]) {
      if (!first) buffer += ',';
      first = false; buffer += cache.assignment[s];
      const auto& rooms = cache.rooms[n * I.S + s];
      for (size_t k = 0; k < rooms.size(); ++k) {
        if (k) buffer += ',';
        buffer += cache.room[rooms[k]];
      }
      buffer += "]}";
    }
    buffer += "]}";
  }
  buffer += "]}\n";
  string temporary = fn + ".tmp";
  { ofstream os(temporary); if (!os) throw runtime_error("cannot open solution temporary file");
    os.write(buffer.data(), static_cast<streamsize>(buffer.size())); os.flush();
    if (!os) throw runtime_error("cannot write solution temporary file"); }
  if (std::rename(temporary.c_str(), fn.c_str()) != 0)
    throw runtime_error("cannot atomically publish solution");
}

void saveState(const State& st) {
  if (st.hard == 0 && st.soft < gbest.cost) {
    recount(st);
    gbest.cost = st.soft; gbest.adm = st.adm; gbest.room = st.room;
    gbest.ot = st.ot; gbest.nurse = st.nurse;
    writeSol(outputPath);
  }
}

void worker(uint64_t seed, double tlim) {
  State st; st.init(seed * 7919 + 1);
  if (startPath != "-") loadPublished(st, startPath);
  audit(st);
  saveState(st);
  auto& rng = st.rng;
  auto rnd = [&](int n) { return (int)(((rng() >> 32) * (uint64_t)n) >> 32); };
  auto rf = [&]() { return (rng() >> 11) * (1.0 / 9007199254740992.0); };
  int P = I.P, D = I.D, R = I.R, T = I.T, S = I.S;
  vector<vector<int>> compRooms(P), bySurg(I.U);
  for (int p = 0; p < P; p++) bySurg[I.surg[p]].push_back(p);
  for (int p = 0; p < P; p++) for (int r = 0; r < R; r++) if (!I.incompat[p][r]) compRooms[p].push_back(r);
  // An empty compatible-room set means the patient cannot be admitted (H2).
  double Tstart = initialTemperature, Tend = 0.5;
  double start = elapsed(), dur = tlim - start;
  vector<pair<int,int>> undoN; // (key, old nurse)
  long long it = 0; double temp = Tstart;
  bool filterMode = false;
  const int rrRate = 300;
  const int cum[6] = {15, 17, 22, 50, 60, 100};
  int MVR = cum[5];
  vector<double> syncPts = {0.2, 0.35, 0.5, 0.6, 0.7, 0.8, 0.87, 0.93, 0.97}; int syncIdx = 0;

  int nSync = syncPts.size();
  dur = max(0.001, (nSync ? tlim * syncPts[0] : tlim) - start);

  struct PS { int p, d, r, t; };
  vector<PS> undoP;
    auto movePat = [&](int p, int d, int r, int t) {
      if (st.adm[p] == d && (d < 0 || (st.room[p] == r && st.ot[p] == t))) return;
      undoP.push_back({p, st.adm[p], st.room[p], st.ot[p]});
      if (st.adm[p] >= 0) st.remove(p);
      if (d >= 0) st.insert(p, d, r, t);
    };
  auto roomFits = [&](int p, int d, int r) {
    if (I.incompat[p][r]) return false;
    int e = min(D, d + I.los[p]), og = 1 - I.gender[p];
    for (int dd = d; dd < e; dd++) { int key = r * D + dd; if (st.rdCnt[key] >= I.cap[r] || st.rdG[2 * key + og] > 0) return false; }
    return true;
  };
  vector<int> cand; cand.reserve(64);
  // p must be currently unscheduled
  auto fitsAll = [&](int p, int d, int r, int t) {
    int du = I.dur[p], u = I.surg[p];
    if (st.surLoad[u * D + d] + du > I.surMax[u * D + d]) return false;
    if (st.otLoad[t * D + d] + du > I.otAvail[t * D + d]) return false;
    return roomFits(p, d, r);
  };
  auto undoAll = [&]() {
    for (int i = (int)undoN.size() - 1; i >= 0; i--) st.setNurse(undoN[i].first / S, undoN[i].first % S, undoN[i].second);
    for (int i = (int)undoP.size() - 1; i >= 0; i--) {
      auto& u = undoP[i];
      if (st.adm[u.p] >= 0) st.remove(u.p);
      if (u.d >= 0) st.insert(u.p, u.d, u.r, u.t);
    }
    undoP.clear(); undoN.clear();
    audit(st);
  };
  // feasibility of placing p at (d,r,t) given its current placement is removed (self-aware)
  auto feasMove = [&](int p, int d, int r, int t) {
    if (I.incompat[p][r]) return false;
    int a = st.adm[p], du = I.dur[p], u = I.surg[p];
    int su = st.surLoad[u * D + d] - (a == d ? du : 0);
    if (su + du > I.surMax[u * D + d]) return false;
    int ol = st.otLoad[t * D + d] - (a == d && st.ot[p] == t ? du : 0);
    if (ol + du > I.otAvail[t * D + d]) return false;
    int e = min(D, d + I.los[p]), og = 1 - I.gender[p];
    int ae = a >= 0 ? min(D, a + I.los[p]) : -1;
    bool same = (a >= 0 && st.room[p] == r);
    for (int dd = d; dd < e; dd++) {
      int key = r * D + dd;
      int c = st.rdCnt[key] - ((same && dd >= a && dd < ae) ? 1 : 0);
      if (c >= I.cap[r] || st.rdG[2 * key + og] > 0) return false;
    }
    return true;
  };
  auto pickOT = [&](int p, int d) {
    int du = I.dur[p], u = I.surg[p];
    int best = -1, bs = -1;
    uint64_t bits = rng();
    for (int t = 0; t < T; t++) {
      int key = t * D + d;
      if (st.otLoad[key] + du > I.otAvail[key]) continue;
      int sc = (st.surOt[(u * D + d) * T + t] > 0 ? 4 : 0) + (st.otCnt[key] > 0 ? 2 : 0) + (int)((bits >> (t & 63)) & 1);
      if (sc > bs) { bs = sc; best = t; }
    }
    return best;
  };
  auto pickDay = [&](int p) {
    int w = I.last[p] - I.rel[p] + 1;
    int x = rnd(3);
    if (x == 0) return I.rel[p] + rnd(w);
    if (x == 1 && st.adm[p] >= 0) { int d = st.adm[p] + rnd(7) - 3; return max(I.rel[p], min(I.last[p], d)); }
    return I.rel[p] + rnd(min(w, 1 + rnd(7)));
  };
  // smart relocate: p currently anywhere; tries feasible placement; returns success
  auto smartPlace = [&](int p, int tries) {
    int u = I.surg[p], du = I.dur[p];
    int a0 = st.adm[p], r0 = st.room[p], t0 = st.ot[p];
    if (a0 >= 0) st.remove(p);
    for (int k = 0; k < tries; k++) {
      int d = pickDay(p);
      if (st.surLoad[u * D + d] + du > I.surMax[u * D + d]) continue;
      int t = pickOT(p, d); if (t < 0) continue;
      cand.clear();
      for (int r = 0; r < R; r++) if (roomFits(p, d, r)) cand.push_back(r);
      if (cand.empty()) continue;
      int r = cand[rnd(cand.size())];
      if (d == a0 && r == r0 && t == t0) continue;
      undoP.push_back({p, a0, r0, t0});
      st.insert(p, d, r, t);
      return true;
    }
    if (a0 >= 0) st.insert(p, a0, r0, t0);
    audit(st);
    return false;
  };
  auto ejectInsert = [&](int p) {
    if (compRooms[p].empty()) return false;
    int u = I.surg[p], du = I.dur[p];
    int d = pickDay(p);
    int a0 = st.adm[p];
    if (a0 >= 0) movePat(p, -1, 0, 0);
    vector<int> ej;
    if (st.surLoad[u * D + d] + du > I.surMax[u * D + d] || rf() < 0.1) {
      if (du > I.surMax[u * D + d]) return false;
      cand.clear();
      for (int q : bySurg[u]) if (st.adm[q] == d) cand.push_back(q);
      shuffle(cand.begin(), cand.end(), rng);
      vector<int> c2 = cand;
      for (int q : c2) { if (st.surLoad[u * D + d] + du <= I.surMax[u * D + d]) break; movePat(q, -1, 0, 0); ej.push_back(q); }
    }
    int t = pickOT(p, d);
    if (t < 0) {
      t = rnd(T);
      if (du > I.otAvail[t * D + d]) return false;
      cand.clear();
      for (int q = 0; q < P; q++) if (st.adm[q] == d && st.ot[q] == t) cand.push_back(q);
      shuffle(cand.begin(), cand.end(), rng);
      vector<int> c2 = cand;
      for (int q : c2) { if (st.otLoad[t * D + d] + du <= I.otAvail[t * D + d]) break; movePat(q, -1, 0, 0); ej.push_back(q); }
    }
    int r = compRooms[p][rnd(compRooms[p].size())];
    movePat(p, d, r, t);
    int e = min(D, d + I.los[p]), og = 1 - I.gender[p];
    for (int dd = d; dd < e; dd++) {
      int key = r * D + dd;
      while (st.rdCnt[key] > I.cap[r] || st.rdG[2 * key + og] > 0) {
        auto& v = st.rd[key];
        cand.clear();
        bool gmix = st.rdG[2 * key + og] > 0;
        for (int q : v) if (q != p && (!gmix || I.gender[q] == og)) cand.push_back(q);
        if (cand.empty()) return false;
        int q = cand[rnd(cand.size())];
        if (I.isOcc[q]) return false;
        movePat(q, -1, 0, 0);
        ej.push_back(q);
      }
    }
    for (int q : ej) { if (!smartPlace(q, 3) && I.mand[q]) return false; }
    return true;
  };
  // Ruin & recreate: remove a few related patients, then greedily best-insert them plus some unscheduled ones.
  vector<int> rrRem, rrIns;
  vector<char> rrMark(P, 0);
  const int RRK = 5;
  auto bestInsert = [&](int q, int dlo, int dhi) {
    long long base = st.obj();
    long long bestc = LLONG_MAX; int bd = -1, br = -1, bt = -1;
    int u = I.surg[q], du = I.dur[q];
    for (int d = dlo; d <= dhi && elapsed() < tlim; d++) {
      if (st.surLoad[u * D + d] + du > I.surMax[u * D + d]) continue;
      int t = pickOT(q, d); if (t < 0) continue;
      for (int r : compRooms[q]) {
        if (!roomFits(q, d, r)) continue;
        st.insert(q, d, r, t);
        audit(st);
        long long c = st.obj() - base;
        st.remove(q);
        audit(st);
        if (c < bestc) { bestc = c; bd = d; br = r; bt = t; }
      }
    }
    if (bd < 0) return false;
    if (!I.mand[q] && bestc >= 0) return false;
    movePat(q, bd, br, bt);
    return true;
  };
  auto ruinRecreate = [&]() -> bool {
    int p0 = rnd(P); if (st.adm[p0] < 0) return false;
    int d0 = st.adm[p0], u0 = I.surg[p0], r0 = st.room[p0];
    int K = 2 + rnd(max(1, RRK - 1));
    rrRem.clear();
    if (rnd(2) == 0) { for (int q : bySurg[u0]) if (st.adm[q] >= 0 && abs(st.adm[q] - d0) <= 2) rrRem.push_back(q); }
    else {
      for (int dd = max(0, d0 - 2); dd <= min(D - 1, d0 + 2); dd++) for (int q : st.rd[r0 * D + dd]) if (q < P && !rrMark[q]) { rrMark[q] = 1; rrRem.push_back(q); }
      for (int q : rrRem) rrMark[q] = 0;
    }
    shuffle(rrRem.begin(), rrRem.end(), rng);
    if ((int)rrRem.size() > K) rrRem.resize(K);
    for (int q : rrRem) movePat(q, -1, 0, 0);
    rrIns = rrRem;
    int lo = max(0, d0 - 3), hi = min(D - 1, d0 + 3);
    for (int tries = 0, added = 0; tries < 4 * K && added < K; tries++) {
      int q = (rnd(2) == 0) ? bySurg[u0][rnd(bySurg[u0].size())] : rnd(P);
      if (st.adm[q] >= 0 || I.last[q] < lo || I.rel[q] > hi) continue;
      bool dup = false; for (int x : rrIns) if (x == q) { dup = true; break; }
      if (dup) continue;
      rrIns.push_back(q); added++;
    }
    shuffle(rrIns.begin(), rrIns.end(), rng);
    stable_sort(rrIns.begin(), rrIns.end(), [&](int a, int b) { return I.mand[a] > I.mand[b]; });
    for (int q : rrIns) {
      int a = max(I.rel[q], lo), b = min(I.last[q], hi);
      if (a > b) { a = I.rel[q]; b = I.last[q]; }
      if (!bestInsert(q, a, b) && I.mand[q]) {
        if (!bestInsert(q, I.rel[q], I.last[q])) return true;  // leaves hard violation -> rejected
      }
    }
    return true;
  };
  while (true) {
    if ((it & 255) == 0) {
      double el = elapsed(); if (el >= tlim) break;
      if (syncIdx < nSync && el / max(0.001, tlim) >= syncPts[syncIdx]) {
        syncIdx++;
        if (gbest.cost < LLONG_MAX && st.obj() > gbest.cost) {
          st.loadFrom(gbest.adm, gbest.room, gbest.ot, gbest.nurse);
          audit(st);
        }
        // Reheat on each scheduled return to the best state.
        start = el;
        double cycleEnd = syncIdx < nSync ? tlim * syncPts[syncIdx] : tlim;
        dur = max(0.001, cycleEnd - el);

      }
      temp = Tstart * pow(Tend / Tstart, max(0.0, min(1.0, (el - start) / max(0.001, dur))));
      filterMode = temp < 100.0;
    }
    it++;
    long long before = st.obj();
    undoP.clear(); undoN.clear();
    int mv = rnd(MVR);
    if (rrRate > 0 && filterMode && st.hard == 0 && (int)(rng() % 100000) < rrRate) {
      if (!ruinRecreate()) continue;
      goto evaluate;
    }
    {
    auto chNurse = [&](int r, int s, int n) {
      int key = r * S + s; if (st.nurse[key] == n) return;
      undoN.push_back({key, st.nurse[key]}); st.setNurse(r, s, n);
    };
    if (mv < cum[0]) {
      int p = rnd(P);
      if (!smartPlace(p, 5)) continue;
    } else if (mv < cum[1]) {
      // close an OT-day: move its patients to other open OTs on same day
      int p = rnd(P); if (st.adm[p] < 0) continue;
      int d = st.adm[p], t = st.ot[p];
      cand.clear();
      for (int q = 0; q < P; q++) if (st.adm[q] == d && st.ot[q] == t) cand.push_back(q);
      vector<int> qs = cand;
      bool ok = true;
      for (int q : qs) {
        int du = I.dur[q], bt = -1, bs = -1;
        for (int t2 = 0; t2 < T; t2++) {
          if (t2 == t) continue;
          int key = t2 * D + d;
          if (st.otCnt[key] == 0 || st.otLoad[key] + du > I.otAvail[key]) continue;
          int sc = (st.surOt[(I.surg[q] * D + d) * T + t2] > 0 ? 2 : 0) + rnd(2);
          if (sc > bs) { bs = sc; bt = t2; }
        }
        if (bt < 0) { ok = false; break; }
        movePat(q, d, st.room[q], bt);
      }
      if (!ok && undoP.empty()) continue;
    } else if (mv < cum[2]) {
      int p = rnd(P);
      if (st.hard >= HMAND && rf() < 0.5) { for (int q = 0; q < P; q++) if (I.mand[q] && st.adm[q] < 0) { p = q; break; } }
      if (st.adm[p] >= 0 && rf() < 0.5) continue;
      ejectInsert(p);
    } else if (mv < cum[3]) {
      int p = rnd(P);
      if (compRooms[p].empty()) continue;
      int a = st.adm[p];
      int nd, nr, nt;
      if (a < 0) {
        nd = I.rel[p] + rnd(I.last[p] - I.rel[p] + 1);
        if (rf() < 0.5) nd = I.rel[p] + rnd(min(3, I.last[p] - I.rel[p] + 1));
        nr = compRooms[p][rnd(compRooms[p].size())]; nt = rnd(T);
      } else {
        int k = rnd(10);
        if (k == 0 && !I.mand[p]) { nd = -1; nr = 0; nt = 0; }
        else if (k < 3) { nd = a; nr = compRooms[p][rnd(compRooms[p].size())]; nt = st.ot[p]; }
        else if (k < 5) { nd = a; nr = st.room[p]; nt = rnd(T); }
        else if (k < 8) {
          int d = I.rel[p] + rnd(I.last[p] - I.rel[p] + 1);
          if (rf() < 0.5) { d = a + rnd(5) - 2; d = max(I.rel[p], min(I.last[p], d)); }
          nd = d; nr = st.room[p]; nt = rf() < 0.5 ? st.ot[p] : rnd(T);
        } else {
          nd = I.rel[p] + rnd(I.last[p] - I.rel[p] + 1);
          nr = compRooms[p][rnd(compRooms[p].size())]; nt = rnd(T);
        }
      }
      if (nd >= 0 && nd == a && nr == st.room[p] && nt == st.ot[p]) continue;
      if (filterMode && st.hard == 0 && nd >= 0 && !feasMove(p, nd, nr, nt)) continue;
      movePat(p, nd, nr, nt);
    } else if (mv < cum[4]) {
      // swap two patients' rooms or days
      int p1 = rnd(P), p2 = rnd(P);
      if (st.adm[p1] < 0) continue;
      if (rf() < 0.5) { auto& L = bySurg[I.surg[p1]]; p2 = L[rnd(L.size())]; }
      if (p1 == p2) continue;
      bool filt = filterMode && st.hard == 0;
      if (st.adm[p2] < 0) {
        // replace scheduled optional p1 by unscheduled p2
        if (I.mand[p1]) continue;
        int d1 = st.adm[p1], r1 = st.room[p1], t1 = st.ot[p1];
        if (I.incompat[p2][r1]) continue;
        movePat(p1, -1, 0, 0);
        if (d1 >= I.rel[p2] && d1 <= I.last[p2] && rf() < 0.7 && (!filt || fitsAll(p2, d1, r1, t1))) movePat(p2, d1, r1, t1);
        else if (!smartPlace(p2, 5)) {
          int d = max(I.rel[p2], min(I.last[p2], d1));
          if (filt && !fitsAll(p2, d, r1, t1)) { undoAll(); continue; }
          movePat(p2, d, r1, t1);
        }
      } else {
        int r1 = st.room[p1], r2 = st.room[p2];
        if (rf() < 0.6) {
          if (r1 == r2 || I.incompat[p1][r2] || I.incompat[p2][r1]) continue;
          int d1 = st.adm[p1], t1 = st.ot[p1], d2 = st.adm[p2], t2 = st.ot[p2];
          if (filt) {
            movePat(p1, -1, 0, 0); movePat(p2, -1, 0, 0);
            if (!fitsAll(p1, d1, r2, t1)) { undoAll(); continue; }
            movePat(p1, d1, r2, t1);
            if (!fitsAll(p2, d2, r1, t2)) { undoAll(); continue; }
            movePat(p2, d2, r1, t2);
          } else { movePat(p1, d1, r2, t1); movePat(p2, d2, r1, t2); }
        } else {
          int d1 = st.adm[p1], t1 = st.ot[p1], d2 = st.adm[p2], t2 = st.ot[p2];
          if (d1 == d2) continue;
          if (d2 < I.rel[p1] || d2 > I.last[p1] || d1 < I.rel[p2] || d1 > I.last[p2]) continue;
          if (I.incompat[p1][r2] || I.incompat[p2][r1]) continue;
          movePat(p1, -1, 0, 0); movePat(p2, -1, 0, 0);
          if (filt && !fitsAll(p1, d2, r2, t2)) { undoAll(); continue; }
          movePat(p1, d2, r2, t2);
          if (filt && !fitsAll(p2, d1, r1, t1)) { undoAll(); continue; }
          movePat(p2, d1, r1, t1);
        }
      }
    } else {
      // nurse moves, focus on occupied room-shifts
      int q = rnd(I.PP);
      if (st.adm[q] < 0) continue;
      int r = st.room[q];
      int e = min(D, st.adm[q] + I.los[q]);
      int dd = st.adm[q] + rnd(e - st.adm[q]);
      int s = dd * I.SH + rnd(I.SH);
      auto& w = I.working[s]; if (w.size() < 2) continue;
      int k = rnd(15);
      if (k >= 13) {
        // swap room sets of two nurses over a block of same-type shifts
        int n1 = st.nurse[r * S + s], n2 = w[rnd(w.size())];
        if (n1 == n2 || n1 < 0) continue;
        int span = rnd(6), sh = s % I.SH;
        for (int x = max(0, dd - span); x <= min(D - 1, dd + span); x++) {
          int s2 = x * I.SH + sh;
          if (I.maxload[n1 * S + s2] < 0 || I.maxload[n2 * S + s2] < 0) continue;
          for (int r2 = 0; r2 < R; r2++) {
            int cur = st.nurse[r2 * S + s2];
            if (cur == n1) chNurse(r2, s2, n2); else if (cur == n2) chNurse(r2, s2, n1);
          }
        }
        if (undoN.empty()) continue;
      } else if (k >= 10) {
        // patient-centric: pick nurse already serving q, assign it on shift type of s over q's stay
        cand.clear();
        for (int n = 0; n < I.N; n++) if (st.pcnt[q * I.N + n] > 0 && I.maxload[n * S + s] >= 0) cand.push_back(n);
        int n = cand.empty() ? w[rnd(w.size())] : cand[rnd(cand.size())];
        int sh = s % I.SH;
        for (int x = st.adm[q]; x < e; x++) { int s2 = x * I.SH + sh; if (I.maxload[n * S + s2] >= 0) chNurse(r, s2, n); }
        if (undoN.empty()) continue;
      } else if (k < 4) {
        chNurse(r, s, w[rnd(w.size())]);
      } else if (k < 6) {
        int r2 = rnd(R); if (r2 == r) continue;
        int n1 = st.nurse[r * S + s], n2 = st.nurse[r2 * S + s];
        if (n1 == n2 || n1 < 0 || n2 < 0) continue;
        chNurse(r, s, n2); chNurse(r2, s, n1);
      } else {
        // block: assign nurse n to room r for consecutive shifts covering the patient's stay
        int n = (rf() < 0.5) ? st.nurse[r * S + s] : w[rnd(w.size())];
        int span = 1 + rnd(8);
        int sh = s % I.SH;
        bool allTypes = rf() < 0.3;
        for (int x = dd - span; x <= dd + span; x++) {
          if (x < 0 || x >= D) continue;
          for (int y = 0; y < I.SH; y++) {
            if (!allTypes && y != sh) continue;
            int s2 = x * I.SH + y;
            if (I.maxload[n * S + s2] >= 0) chNurse(r, s2, n);
          }
        }
        if (undoN.empty()) continue;
      }
    }
    }
    evaluate:;
    bool changed = false;
    for (size_t i = 0; i < undoP.size() && !changed; ++i) {
      bool first = true;
      for (size_t k = 0; k < i; ++k) if (undoP[k].p == undoP[i].p) { first = false; break; }
      const auto& u = undoP[i];
      if (first && (st.adm[u.p] != u.d || st.room[u.p] != u.r || st.ot[u.p] != u.t)) changed = true;
    }
    for (size_t i = 0; i < undoN.size() && !changed; ++i) {
      bool first = true;
      for (size_t k = 0; k < i; ++k) if (undoN[k].first == undoN[i].first) { first = false; break; }
      if (first && st.nurse[undoN[i].first] != undoN[i].second) changed = true;
    }
    if (!changed) { audit(st); continue; }
    evaluatedMoves++;
    if (requiredAudit) { recount(st); auditedMoves++; }
    long long after = st.obj();
    long long delta = after - before;
    if (delta <= 0 || rf() < exp(-delta / temp)) {
      if (delta < 0 || st.hard == 0) saveState(st);
    } else {
      undoAll();
    }
  }
  recount(st);

}

// Final deterministic descent on the global best: nurse best-improvement + patient best-reinsertion.
void finalDescent(double tEnd, uint64_t seed) {
  if (gbest.adm.empty()) return;
  State st; st.init(seed);
  st.loadFrom(gbest.adm, gbest.room, gbest.ot, gbest.nurse);
  recount(st);
  if (st.hard != 0) throw runtime_error("invalid descent start");
  long long start = st.soft;
  int P = I.P, D = I.D, R = I.R, T = I.T, S = I.S;
  vector<int> order(P); iota(order.begin(), order.end(), 0);
  for (int pass = 0; pass < 20; pass++) {
    bool imp = false;
    // nurses
    for (int r = 0; r < R; r++) for (int s = 0; s < S && elapsed() < tEnd; s++) {
      if (st.rdCnt[r * D + s / I.SH] == 0) continue;
      long long cur = st.obj(); int bn = st.nurse[r * S + s];
      for (int n : I.working[s]) { st.setNurse(r, s, n); audit(st); saveState(st); if (st.hard == 0 && st.obj() < cur) { cur = st.obj(); bn = n; imp = true; } }
      st.setNurse(r, s, bn);
      audit(st);
      saveState(st);
    }
    if (elapsed() > tEnd) break;
    // patients
    shuffle(order.begin(), order.end(), st.rng);
    for (int p : order) {
      if (elapsed() > tEnd) break;
      int a0 = st.adm[p], r0 = st.room[p], t0 = st.ot[p];
      long long cur = st.obj();
      int bd = a0, br = r0, bt = t0;
      if (a0 >= 0) st.remove(p);
      if (!I.mand[p] && st.hard == 0 && st.obj() < cur) { cur = st.obj(); bd = -1; }
      for (int d = I.rel[p]; d <= I.last[p] && d < D && elapsed() < tEnd; d++) {
        if (st.surLoad[I.surg[p] * D + d] + I.dur[p] > I.surMax[I.surg[p] * D + d]) continue;
        for (int t = 0; t < T; t++) {
          if (st.otLoad[t * D + d] + I.dur[p] > I.otAvail[t * D + d]) continue;
          for (int r = 0; r < R; r++) {
            if (I.incompat[p][r]) continue;
            st.insert(p, d, r, t);
            audit(st);
            saveState(st);
            if (st.hard == 0 && st.obj() < cur) { cur = st.obj(); bd = d; br = r; bt = t; }
            st.remove(p);
            audit(st);
          }
        }
      }
      if (bd >= 0) st.insert(p, bd, br, bt);
      audit(st);
      saveState(st);
      if (bd != a0 || br != r0 || bt != t0) imp = true;
    }
    if (!imp || elapsed() > tEnd) break;
  }
  recount(st);
  saveState(st);
  fprintf(stderr, "descent %lld -> %lld\n", start, gbest.cost);
}

int main(int argc, char** argv) {
  T0 = chrono::steady_clock::now();
  try {
    if (argc < 7 || argc > 8) throw runtime_error("usage: strong INSTANCE OUTPUT SECONDS SEED START_OR_DASH TEMPERATURE [AUDIT_COUNT]");
    string inst = argv[1]; outputPath = argv[2]; startPath = argv[5];
    size_t used = 0;
    double tl = stod(argv[3], &used); if (used != strlen(argv[3]) || !isfinite(tl) || tl <= 0) throw runtime_error("invalid seconds");
    uint64_t seed = stoull(argv[4], &used); if (used != strlen(argv[4]) || argv[4][0] == '-') throw runtime_error("invalid seed");
    initialTemperature = stod(argv[6], &used); if (used != strlen(argv[6]) || !isfinite(initialTemperature) || initialTemperature <= 0) throw runtime_error("invalid temperature");
    if (argc == 8) { requiredAudit = stoull(argv[7], &used); if (used != strlen(argv[7]) || argv[7][0] == '-' || requiredAudit == 0) throw runtime_error("invalid audit count"); }
    readInst(inst);
    if (I.P == 0 || I.R == 0 || I.T == 0 || I.N == 0 || I.D <= 0 || I.SH <= 0) throw runtime_error("empty instance dimensions");
    { long long mw = max({I.wAge, I.wSkill, I.wCont, I.wExc, I.wOpen, I.wTr, I.wDelay, I.wUns}); HW = max(1000LL, 2 * mw); HMAND = max(20000LL, 20 * HW); }
    double margin = min(tl * 0.1, max(0.25, tl * 0.01));
    double searchEnd = max(0.0, tl - margin);
    double annealEnd = searchEnd * 0.9;
    worker(seed, annealEnd);
    finalDescent(searchEnd, seed);
    if (gbest.adm.empty()) throw runtime_error("no feasible solution found");
    State end; end.init(seed); end.loadFrom(gbest.adm, gbest.room, gbest.ot, gbest.nurse); recount(end);
    if (end.hard != 0) throw runtime_error("final best is infeasible");
    if (requiredAudit && auditedMoves < requiredAudit) throw runtime_error("audit target not reached");
    writeSol(outputPath);
    cerr << "evaluated_moves=" << evaluatedMoves << " audited_moves=" << auditedMoves
         << " search_seconds=" << fixed << setprecision(6) << elapsed()
         << " best_cost=" << gbest.cost << '\n';
    return 0;
  } catch (const exception& e) {
    cerr << "ERROR: " << e.what() << " evaluated_moves=" << evaluatedMoves
         << " audited_moves=" << auditedMoves << " search_seconds=" << elapsed() << '\n';
    return 2;
  }
}
