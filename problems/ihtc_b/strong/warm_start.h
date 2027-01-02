// Import an IHTC solution into an initialized g10 state. The caller must also
// independently verify the published solution and recount the loaded state.
void loadPublished(State& st, const string& path) {
  auto fail = [](const string& why) { throw runtime_error("warm start: " + why); };
  ifstream input(path);
  if (!input) fail("cannot open solution");
  vector<set<string>> keys;
  auto callback = [&](int, json::parse_event_t event, json& value) {
    if (event == json::parse_event_t::object_start) keys.emplace_back();
    else if (event == json::parse_event_t::key) {
      if (keys.empty() || !keys.back().insert(value.get<string>()).second)
        fail("duplicate object key");
    } else if (event == json::parse_event_t::object_end) keys.pop_back();
    return true;
  };
  json solution = json::parse(input, callback);
  auto field = [&](const json& obj, const char* name) -> const json& {
    if (!obj.is_object() || !obj.contains(name)) fail(string("missing ") + name);
    return obj.at(name);
  };
  auto str = [&](const json& value) -> string {
    if (!value.is_string()) fail("expected string");
    return value.get<string>();
  };
  auto dayValue = [&](const json& value) -> int {
    if (!value.is_number_integer()) fail("expected integer day");
    if (value.is_number_unsigned()) {
      auto d = value.get<uint64_t>();
      if (d >= static_cast<uint64_t>(I.D)) fail("day out of range");
      return static_cast<int>(d);
    }
    auto d = value.get<int64_t>();
    if (d < 0 || d >= I.D) fail("day out of range");
    return static_cast<int>(d);
  };
  auto makeIndex = [&](const vector<string>& ids, int count) {
    map<string, int> index;
    for (int i = 0; i < count; i++)
      if (!index.emplace(ids[i], i).second) fail("duplicate instance id");
    return index;
  };
  auto patients = makeIndex(I.pid, I.P);
  auto rooms = makeIndex(I.roomId, I.R);
  auto theaters = makeIndex(I.otId, I.T);
  auto nurses = makeIndex(I.nurseId, I.N);
  auto shifts = makeIndex(I.shiftNames, I.SH);
  auto lookup = [&](const map<string, int>& index, const json& value) -> int {
    auto it = index.find(str(value));
    if (it == index.end()) fail("unknown id");
    return it->second;
  };
  vector<int> adm(I.PP, -1), room(I.PP, -1), ot(I.PP, -1);
  vector<int> nurse(I.R * I.S, -1), roomCount(I.R * I.D, 0);
  vector<int> genders(I.R * I.D * 2, 0);
  vector<long long> surgeonLoad(I.U * I.D, 0), theaterLoad(I.T * I.D, 0);
  vector<char> patientSeen(I.P, 0), nurseSeen(I.N, 0), assigned(I.R * I.S, 0);
  auto occupy = [&](int p, int d, int r) {
    for (int day = d; day < min(I.D, d + I.los[p]); day++) {
      int key = r * I.D + day;
      if (++roomCount[key] > I.cap[r]) fail("room capacity");
      if (++genders[2 * key + I.gender[p]] && genders[2 * key + 1 - I.gender[p]])
        fail("mixed gender room");
    }
  };
  for (int p = I.P; p < I.PP; p++) {
    adm[p] = 0; room[p] = I.fixRoom[p];
    occupy(p, 0, room[p]);
  }
  const json& rows = field(solution, "patients");
  if (!rows.is_array()) fail("patients must be an array");
  for (const auto& row : rows) {
    int p = lookup(patients, field(row, "id"));
    if (patientSeen[p]++) fail("duplicate patient");
    const json& day = field(row, "admission_day");
    if (day.is_string()) {
      if (str(day) != "none" || I.mand[p]) fail("invalid unscheduled patient");
      continue;
    }
    int d = dayValue(day);
    if (d < I.rel[p] || d > I.last[p]) fail("admission window");
    int r = lookup(rooms, field(row, "room"));
    int t = lookup(theaters, field(row, "operating_theater"));
    if (I.incompat[p][r]) fail("incompatible room");
    adm[p] = d; room[p] = r; ot[p] = t;
    occupy(p, d, r);
    int sk = I.surg[p] * I.D + d, tk = t * I.D + d;
    surgeonLoad[sk] += I.dur[p]; theaterLoad[tk] += I.dur[p];
    if (surgeonLoad[sk] > I.surMax[sk]) fail("surgeon capacity");
    if (theaterLoad[tk] > I.otAvail[tk]) fail("theater capacity");
  }
  for (int p = 0; p < I.P; p++)
    if (I.mand[p] && adm[p] < 0) fail("mandatory patient missing");
  const json& nurseRows = field(solution, "nurses");
  if (!nurseRows.is_array()) fail("nurses must be an array");
  for (const auto& row : nurseRows) {
    int n = lookup(nurses, field(row, "id"));
    if (nurseSeen[n]++) fail("duplicate nurse");
    const json& assignments = field(row, "assignments");
    if (!assignments.is_array()) fail("assignments must be an array");
    for (const auto& assignment : assignments) {
      int d = dayValue(field(assignment, "day"));
      int sh = lookup(shifts, field(assignment, "shift"));
      int s = d * I.SH + sh;
      const json& assignedRooms = field(assignment, "rooms");
      if (!assignedRooms.is_array()) fail("rooms must be an array");
      for (const auto& item : assignedRooms) {
        int r = lookup(rooms, item), key = r * I.S + s;
        if (assigned[key]++) fail("duplicate room assignment");
        if (I.maxload[n * I.S + s] < 0) fail("nurse off duty");
        nurse[key] = n;
      }
    }
  }
  for (int r = 0; r < I.R; r++) for (int s = 0; s < I.S; s++) {
    int key = r * I.S + s;
    if (!assigned[key] && roomCount[r * I.D + s / I.SH] > 0)
      fail("occupied room lacks nurse coverage");
    if (!assigned[key] && !I.working[s].empty()) nurse[key] = I.working[s][0];
  }
  st.loadFrom(adm, room, ot, nurse);
  if (st.hard != 0) fail("loaded state is infeasible");
}
