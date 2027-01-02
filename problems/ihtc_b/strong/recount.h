// Recompute the objective from assignments, independently of incremental state.
void recount(const State& st) {
  auto fail = [](const string& message) { throw runtime_error("recount: " + message); };
  if (st.D != I.D || st.S != I.S || st.R != I.R || st.T != I.T || st.N != I.N ||
      st.adm.size() != (size_t)I.PP || st.room.size() != (size_t)I.PP ||
      st.ot.size() != (size_t)I.PP || st.nurse.size() != (size_t)I.R * I.S)
    fail("state dimensions");

  struct Scratch {
    vector<int> count, gender, ages, minAge, maxAge, load, seen, pcnt, pdist;
    vector<int> otLoad, otCount, surLoad, surOt, surDist, rdSeen;
  };
  static thread_local Scratch b;
  const int RD = I.R * I.D, NS = I.N * I.S, TD = I.T * I.D, UD = I.U * I.D;
  b.count.assign(RD, 0); b.gender.assign(RD * 2, 0); b.ages.assign(RD * I.A, 0);
  b.minAge.assign(RD, I.A); b.maxAge.assign(RD, -1);
  b.load.assign(NS, 0); b.seen.assign(I.N, -1); b.pcnt.assign(I.PP * I.N, 0);
  b.pdist.assign(I.PP, 0); b.rdSeen.assign(I.PP, -1);
  b.otLoad.assign(TD, 0); b.otCount.assign(TD, 0);
  b.surLoad.assign(UD, 0); b.surOt.assign(UD * I.T, 0); b.surDist.assign(UD, 0);
  long long age = 0, skill = 0, continuity = 0, excess = 0;
  long long opened = 0, transfer = 0, delay = 0, unscheduled = 0;
  long long mandatory = 0, capacity = 0, mixed = 0, coverage = 0, otOver = 0, surgeonOver = 0;

  for (int r = 0; r < I.R; ++r) for (int s = 0; s < I.S; ++s) {
    int n = st.nurse[r * I.S + s];
    if (n < -1 || n >= I.N || (n >= 0 && I.maxload[n * I.S + s] < 0))
      fail("H8 duty at room=" + to_string(r) + " shift=" + to_string(s) + " nurse=" + to_string(n));
  }
  for (int p = 0; p < I.PP; ++p) {
    int d = st.adm[p], r = st.room[p], t = st.ot[p];
    if (p >= I.P) {
      if (d != 0 || r != I.fixRoom[p] || t != -1)
        fail("occupant assignment p=" + to_string(p));
    } else if (d == -1) {
      if (r != -1 || t != -1) fail("unscheduled patient assignment p=" + to_string(p));
      if (I.mand[p]) ++mandatory; else ++unscheduled;
      continue;
    } else {
      if (d < I.rel[p] || d > I.last[p] || d < 0 || d >= I.D)
        fail("H6 admission p=" + to_string(p) + " day=" + to_string(d));
      if (r < 0 || r >= I.R || I.incompat[p][r])
        fail("H2 room p=" + to_string(p) + " room=" + to_string(r));
      if (t < 0 || t >= I.T) fail("theater p=" + to_string(p));
      int ok = t * I.D + d, uk = I.surg[p] * I.D + d;
      b.otLoad[ok] += I.dur[p]; ++b.otCount[ok];
      b.surLoad[uk] += I.dur[p]; ++b.surOt[uk * I.T + t];
      delay += d - I.rel[p];
    }
    if (r < 0 || r >= I.R) fail("room p=" + to_string(p));
    for (int day = d; day < min(I.D, d + I.los[p]); ++day) {
      int key = r * I.D + day;
      ++b.count[key]; ++b.gender[key * 2 + I.gender[p]]; ++b.ages[key * I.A + I.age[p]];
      b.minAge[key] = min(b.minAge[key], I.age[p]);
      b.maxAge[key] = max(b.maxAge[key], I.age[p]);
      for (int k = 0; k < I.SH; ++k) {
        int s = day * I.SH + k, offset = (day - d) * I.SH + k;
        int n = st.nurse[r * I.S + s];
        if (n < 0) { ++coverage; continue; }
        b.load[n * I.S + s] += I.wl[p][offset];
        ++b.pcnt[p * I.N + n];
        skill += max(0, I.sk[p][offset] - I.nskill[n]);
        if (b.seen[n] != p) { b.seen[n] = p; ++continuity; ++b.pdist[p]; }
      }
    }
  }
  for (int r = 0; r < I.R; ++r) for (int d = 0; d < I.D; ++d) {
    int k = r * I.D + d;
    if (b.count[k]) age += b.maxAge[k] - b.minAge[k];
    capacity += max(0, b.count[k] - I.cap[r]);
    mixed += b.gender[k * 2] > 0 && b.gender[k * 2 + 1] > 0;
    if (!b.count[k]) b.minAge[k] = -1;
  }
  for (int n = 0; n < I.N; ++n) for (int s = 0; s < I.S; ++s) {
    int k = n * I.S + s;
    if (b.load[k]) excess += max(0, b.load[k] - I.maxload[k]);
  }
  for (int k = 0; k < TD; ++k) {
    opened += b.otCount[k] > 0;
    otOver += max(0, b.otLoad[k] - I.otAvail[k]);
  }
  for (int k = 0; k < UD; ++k) {
    surgeonOver += max(0, b.surLoad[k] - I.surMax[k]);
    int distinct = 0;
    for (int t = 0; t < I.T; ++t) distinct += b.surOt[k * I.T + t] > 0;
    b.surDist[k] = distinct;
    transfer += max(0, distinct - 1);
  }
  long long soft = age * I.wAge + skill * I.wSkill + continuity * I.wCont + excess * I.wExc +
                   opened * I.wOpen + transfer * I.wTr + delay * I.wDelay + unscheduled * I.wUns;
  long long hard = mandatory * HMAND + (capacity + mixed + coverage + otOver + surgeonOver) * HW;
  if (soft != st.soft || hard != st.hard) {
    ostringstream out;
    out << "objective mismatch soft=" << st.soft << " recomputed=" << soft
        << " hard=" << st.hard << " recomputed=" << hard
        << " units age=" << age << " skill=" << skill << " continuity=" << continuity
        << " excess=" << excess << " open=" << opened << " transfer=" << transfer
        << " delay=" << delay << " unscheduled=" << unscheduled
        << " mandatory=" << mandatory << " capacity=" << capacity << " mixed=" << mixed
        << " coverage=" << coverage << " ot_over=" << otOver << " surgeon_over=" << surgeonOver;
    fail(out.str());
  }
  auto compare = [&](const char* name, const vector<int>& actual, const vector<int>& expected) {
    if (actual.size() != expected.size()) fail(string(name) + " size");
    for (size_t i = 0; i < actual.size(); ++i) if (actual[i] != expected[i])
      fail(string(name) + " index=" + to_string(i) + " actual=" + to_string(actual[i]) +
           " expected=" + to_string(expected[i]));
  };
  compare("rdCnt", st.rdCnt, b.count); compare("rdG", st.rdG, b.gender);
  compare("rdAge", st.rdAge, b.ages); compare("rdMn", st.rdMn, b.minAge);
  compare("rdMx", st.rdMx, b.maxAge); compare("load", st.load, b.load);
  compare("pcnt", st.pcnt, b.pcnt); compare("pdist", st.pdist, b.pdist);
  compare("otLoad", st.otLoad, b.otLoad); compare("otCnt", st.otCnt, b.otCount);
  compare("surLoad", st.surLoad, b.surLoad); compare("surOt", st.surOt, b.surOt);
  compare("surDist", st.surDist, b.surDist);
  if (st.rd.size() != (size_t)RD) fail("rd size");
  for (int k = 0; k < RD; ++k) {
    if (st.rd[k].size() != (size_t)b.count[k]) fail("rd count key=" + to_string(k));
    int r = k / I.D, d = k % I.D;
    for (int p : st.rd[k]) {
      if (p < 0 || p >= I.PP || b.rdSeen[p] == k || st.room[p] != r ||
          st.adm[p] < 0 || st.adm[p] > d || d >= st.adm[p] + I.los[p])
        fail("rd membership key=" + to_string(k) + " patient=" + to_string(p));
      b.rdSeen[p] = k;
    }
  }
}
