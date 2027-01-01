(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  function node(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text != null) el.textContent = text;
    return el;
  }
  function group(className, ...children) {
    const el = node("div", className);
    el.append(...children);
    return el;
  }
  function details(title, className = "") {
    const el = node("details", className);
    el.append(node("summary", "", title));
    return el;
  }
  const names = {
    cvrp: "Vehicle routing", miplib_heur: "Integer optimization", matrix_multiplication: "Matrix multiplication",
    pglib_opf: "Power grid validation", ihtc: "Hospital scheduling", ihtc_b: "Hospital schedule repair",
    circle_packing: "Circle packing", miplib_open: "Open integer programs", uhhc: "Home health care",
  };
  const words = (raw) => String(raw || "unknown").replaceAll("_", " ");
  const titleCase = (value) => names[value] || words(value).replace(/^./, c => c.toUpperCase());
  const count = (n, noun) => n + " " + noun + (n === 1 ? "" : "s");
  const units = n => Number.isFinite(n) ? n.toFixed(2) : "unknown";
  const pct = n => Number.isFinite(n) ? (n > 0 ? "+" : "") + Number((100 * n).toPrecision(4)) + "%" : "unknown";
  const age = n => n == null ? "age unknown" : n < 60 ? "under 1 min old" :
    n < 3600 ? Math.floor(n / 60) + " min old" : n < 86400 ?
    Math.floor(n / 3600) + "h " + Math.floor(n % 3600 / 60) + "m old" : Math.floor(n / 86400) + "d old";
  const timestamp = value => {
    const d = new Date(value);
    return !value || !Number.isFinite(d.getTime()) ? "unknown" :
      d.toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
        timeZone: "UTC", timeZoneName: "short"});
  };
  const statusKind = status => ["error", "failed", "timed_out"].includes(status) ? "warn" : "neutral";
  const stamp = (label, tone) => node("span", "stamp " + tone, label);
  const slotStamp = slot => stamp(slot.label ?? titleCase(slot.status), slot.tone ?? statusKind(slot.status));
  function source(path, label) {
    const link = node("a", "", label || path.split("/").pop());
    link.href = "/api/morning?source=" + encodeURIComponent(path);
    link.title = path;
    return link;
  }
  function fact(parent, name, value) {
    if (value == null || value === "") return;
    const line = node("p", "fact");
    line.append(node("strong", "", name + " "), String(value));
    parent.append(line);
  }
  function runLinks(ids, problem) {
    const links = group("links");
    ids.forEach(id => links.append(source("runs/research/" + id + "/" + problem + "/evidence.json", id)));
    return links;
  }
  function reason(s) {
    const stages = Object.entries(s.stages).filter(([,stage]) => stage?.status && stage.status !== "completed")
      .map(([name,stage]) => name + " " + words(stage.status));
    return [s.reason, s.error, ...stages, s.generation_stop?.reason].filter(Boolean).join(" · ");
  }
  function verdict(night) {
    const t = night.totals;
    if (t.confirmed === 1) {
      const winner = night.slots.find(s => s.confirmed);
      return titleCase(winner.problem) + " improved in confirmation";
    }
    if (t.confirmed) return count(t.confirmed, "confirmed improvement");
    if (!night.slots.some(s => s.latest && s.kind === "research" && s.status !== "skipped"))
      return "No research attempt recorded";
    if (night.slots.filter(s => s.latest && s.kind === "research" && s.status !== "skipped").every(s => s.issue))
      return "Research outcome unknown";
    return t.promising ? count(t.promising, "promising candidate") + ", none confirmed" : "No confirmed improvement recorded";
  }

  function renderOverview(brief) {
    const night = brief.last_night;
    const box = $("overview");
    $("today").dateTime = brief.morning_date;
    $("today").textContent = new Date(brief.morning_date + "T12:00:00").toLocaleDateString("en-US",
      {weekday: "short", month: "short", day: "numeric", year: "numeric"});
    if (night) {
      const t = night.totals;
      const badge = stamp(night.label ?? titleCase(night.status), night.tone ?? statusKind(night.status));
      const latest = night.slots.filter(s => s.latest);
      const meta = group("line meta", source(night.path, "Run · " + night.date),
        node("span", "", "Last write " + timestamp(night.updated_at) + " · " + age(night.age_seconds)));
      const stats = group("stats");
      const unknown = latest.some(s => s.issue) && !latest.some(s => s.kind === "research" && !s.issue && s.evidence_path);
      for (const [name, value] of [["Completed", t.completed + " / " + t.slots], ["Candidates", t.candidates],
          ["Confirmed", t.confirmed], ["Publishable", t.publishable]]) {
        stats.append(group("", node("b", "", unknown && value === 0 ? "—" : value), node("span", "", name)));
      }
      const summary = group("summary", group("", badge, node("h2", "", verdict(night))), stats);
      const work = group("work");
      for (const s of latest) work.append(group("line", node("strong", "", titleCase(s.problem)), slotStamp(s)));
      const gaps = latest.filter(s => s.issue).map(s => titleCase(s.problem) + " · " + s.issue);
      box.append(meta, summary);
      if (brief.older_run) box.append(node("p", "alert", "Older run · No recent dated checkpoint found."));
      if (brief.attention.some(i => i.kind === "Pause requested")) box.append(node("p", "alert", "Operator pause requested."));
      if (latest.length) box.append(work);
      if (night.unstarted.length) box.append(node("p", "muted", "No slot record · " + night.unstarted.map(id =>
        id + (night.disabled.includes(id) ? " (disabled)" : "")).join(", ")));
      if (gaps.length) box.append(node("p", "alert", gaps.join(" / ") + ". Counts reflect recorded evidence only."));
      if (night.limitations.length || night.states.failed || night.states.timed_out) {
        const stopped = latest.find(s => ["failed", "timed_out"].includes(s.status));
        const why = (stopped && reason(stopped)) || night.limitations[0];
        if (why) box.append(node("p", "alert", why));
      }
      const attempts = details(count(night.attempts, "slot record") + " · " +
        count(t.slots, "unique slot"), "attempts");
      attempts.append(runDetail(night));
      box.append(group("line usage", attempts, node("span", "", units(night.budget_used) + " / " +
        units(night.budget_limit) + " API-equivalent units · not a cash bill")));
    } else {
      box.append(node("h2", "", "No research checkpoint found"));
    }
    const priority = group("priority", node("strong", "", "Priority"), node("p", "", brief.recommendation));
    box.insertBefore(priority, box.querySelector(".usage"));
  }

  function renderAttention(items) {
    if (!items.length) return;
    $("attention").hidden = false;
    $("item-count").textContent = items.length;
    const more = details("Show " + (items.length - 3) + " more");
    items.forEach((item, i) => {
      const row = node("article");
      row.append(node("h3", "", titleCase(item.problem)), node("span", "flag", item.kind), node("p", "", item.reason));
      if (item.iteration != null) fact(row, "Iteration", item.iteration);
      if (item.path) row.append(source(item.path, item.path.split("/").slice(item.path.startsWith("runs/research/") ? -3 : -2).join("/")));
      if (item.runs?.length) {
        const runs = details(count(item.runs.length, "recent run"));
        runs.append(runLinks(item.runs, item.problem));
        row.append(runs);
      }
      (i < 3 ? $("queue") : more).append(row);
    });
    if (items.length > 3) $("queue").append(more);
  }

  function evidence(s) {
    const el = group("evidence");
    const links = group("links");
    for (const path of [s.evidence_path, s.mission_path, s.retro?.path]) if (path) links.append(source(path));
    el.append(links);
    fact(el, "Evidence", [s.evidence_status, s.evidence_time, s.issue].filter(Boolean).join(" · "));
    fact(el, "Mission", s.mission?.title);
    fact(el, "Baseline", s.mission?.baseline || "Unknown");
    if (s.best) fact(el, "Best development median", pct(s.best.median_gain) + " · " +
      words(s.best.status) + " · " + (s.best.idea || "Idea missing"));
    fact(el, "Hypothesis", s.mission?.hypothesis);
    fact(el, "Success criterion", s.mission?.success_criterion);
    fact(el, "Work recorded", s.work_count);
    fact(el, "Stop reason", reason(s));
    if (s.calls != null || s.charged != null) fact(el, "Usage",
      (s.calls ?? "unknown") + " calls · " + units(s.charged) + " units · " +
      Object.entries(s.by_model).map(([k,v]) => k + " × " + v).join(", "));
    if (s.kind === "cpu") {
      fact(el, "Solver seconds", s.solver_seconds ?? "Unknown");
      fact(el, "Certificates", s.certificates?.join(", ") || "None recorded");
      fact(el, "Package", s.package);
    }
    const c = s.confirmation;
    if (c) fact(el, "Confirmation", [count(c.pairs, "matched pair"), count(c.wins, "win"),
      c.losses + " losses", count(c.candidate_failures, "failure"), "median " + pct(c.median_gain),
      "mean " + pct(c.mean_gain)].join(" · "));
    const r = s.release_checks;
    if (r) fact(el, "Release checks", r.passed + " / " + r.checked + " passed " + (r.first_error || ""));
    fact(el, "Publication", s.publishable_reason);
    for (const limit of [...s.limitations, ...(s.retro?.limitations || [])]) fact(el, "Limitation", limit);
    if (s.candidates.length) {
      const ideas = details(count(s.candidates.length, "candidate") + " · " + s.promising + " promising");
      for (const row of s.candidates) {
        const idea = group("idea", node("strong", "", [row.iteration, row.model || row.arm, titleCase(row.status)]
          .filter(v => v != null).join(" · ")), node("p", "", row.idea || "Idea missing"));
        if (row.negative_result !== row.idea) fact(idea, "Reason", row.negative_result);
        idea.append(node("p", "muted", "Median " + pct(row.median_gain) + " · 10% bound " +
          pct(row.median_lower_bound) + " · Seeds " + (row.seeds ?? "unknown")));
        ideas.append(idea);
      }
      el.append(ideas);
    }
    if (s.retro?.excerpt) {
      const retro = details("Retrospective · " + (s.retro.model || s.retro.status || "analyst"));
      retro.append(node("p", "", s.retro.excerpt));
      el.append(retro);
    }
    return el;
  }

  function runDetail(night) {
    const el = group("run");
    el.append(source(night.path, night.run_id + " · night.json"));
    fact(el, "Checkpoint", [night.status, night.started_at, night.updated_at].filter(Boolean).join(" · "));
    fact(el, "API-equivalent units", units(night.budget_used) + " / " + units(night.budget_limit));
    if (night.trial_assignment) fact(el, "Trial", JSON.stringify(night.trial_assignment));
    fact(el, "Disabled", night.disabled.join(", "));
    fact(el, "No slot record", night.unstarted.join(", "));
    night.limitations.forEach(limit => fact(el, "Limitation", limit));
    night.slots.forEach((s, i) => {
      const attempt = details([i + 1, s.id || s.problem, s.arm, s.label || s.status, s.latest ? "latest" : "prior"]
        .filter(Boolean).join(" · "));
      fact(attempt, "Stored state", [s.status, s.started_at, s.finished_at].filter(Boolean).join(" · "));
      if (Object.keys(s.stages).length) fact(attempt, "Stages", JSON.stringify(s.stages));
      attempt.append(evidence(s));
      el.append(attempt);
    });
    return el;
  }

  function outcome(s) {
    if (s.status === "skipped") return "No new result · " + words(s.reason || "reason unknown");
    if (s.issue) return s.issue + ". Verified change unknown.";
    if (s.kind === "cpu") return count(s.certificates?.length || 0, "schedule certificate") + " recorded";
    if (s.kind === "validation") return "Validation only · " + words(s.evidence_status);
    if (s.confirmed) return "Confirmed against the frozen solver" +
      (s.confirmation ? " · " + pct(s.confirmation.median_gain) + " median gain" : "") +
      (s.publishable ? " · locally publishable" : " · no publication clearance");
    if (s.evidence_status !== "completed") return "Outcome unknown · " + words(s.evidence_status);
    return count(s.candidates.length, "candidate") + " · " + s.promising + " promising · no confirmed change";
  }

  function renderMissions(brief) {
    const missions = new Map();
    for (const night of brief.nights) {
      for (const s of night.slots) {
        if (s.latest && !missions.has(s.problem)) missions.set(s.problem, {s, night});
      }
    }
    for (const [name, value] of Object.entries(brief.value)) {
      if (!missions.has(name) && (value.level != null || value.recent_run_ids.length)) missions.set(name, {});
    }
    if (!missions.size) return;
    $("progress").hidden = false;
    for (const [name, {s, night}] of missions) {
      const value = brief.value[name];
      const row = node("article");
      const head = group("line", node("h3", "", titleCase(name)));
      if (s) head.append(slotStamp(s));
      row.append(head);
      if (night && night.run_id !== brief.last_night.run_id)
        row.append(node("p", "muted", "No new slot · last recorded " + night.date));
      row.append(node("p", "outcome", s ? outcome(s) : "No dated checkpoint for this mission"));
      if (s && s.status !== "skipped") {
        const beneficiary = s.mission.beneficiary || value?.beneficiary;
        if (beneficiary && beneficiary.length <= 90) fact(row, "For", beneficiary);
      }
      if (s && s.status !== "skipped" && reason(s)) fact(row, "Stopped", reason(s));
      if (s?.retro?.status === "completed") {
        fact(row, "Analyst", s.retro.verdict);
        fact(row, "Next test", s.retro.next_experiment);
      }
      const more = details("Mission and evidence");
      fact(more, "Beneficiary", s?.mission?.beneficiary || value?.beneficiary || "Unknown");
      if (!s?.retro?.next_experiment || s.retro.status !== "completed") fact(more, "Next hypothesis", "Unknown");
      if (!s?.retro?.verdict || s.retro.status !== "completed") fact(more, "Analyst finding", "Unknown");
      if (s?.status === "skipped") fact(more, "Another run", "Check the skip reason before repeating this schedule.");
      else if (value?.paused) fact(more, "Value mode", value.paused + ". Reconsider the approach before repeating it.");
      else if (value?.measured_gap) fact(more, "Reason to investigate", "A measured gap remains against the reference.");
      else if (s?.issue) fact(more, "Another run", "Resolve the evidence gap before judging whether more work is warranted.");
      else if (!s?.retro?.next_experiment) fact(more, "Another run", "No follow-up test recorded.");
      if (s) more.append(evidence(s), source(night.path, "Run checkpoint"));
      if (value) {
        const levels = ["Confirmed locally", "Matched tool comparison passed", "Operator reports acceptance",
          "Operator reports use", "Operator reports measured change"];
        fact(more, "Highest evidence level", value.level == null ? "Unknown" : value.level + " · " + levels[value.level]);
        fact(more, "External record", "Unknown");
        fact(more, "Public benefit", value.level === 4 ? "Measured change attested locally. Public impact unverified." : "Unknown");
        for (const [key, label] of [["confirmed_run_ids", "Historical confirmations"], ["recent_run_ids", "Recent resource use"]]) {
          if (value[key].length) {
            const runs = details(label + " · " + value[key].length);
            runs.append(runLinks(value[key], name));
            more.append(runs);
          }
        }
      }
      row.append(more);
      $("missions").append(row);
    }
  }

  function renderTrend(brief) {
    if (!brief.nights.length) return;
    $("trend").hidden = false;
    const table = node("table");
    table.append(node("caption", "", "Run dates through " + brief.trends[0].end));
    const head = table.createTHead().insertRow();
    for (const text of ["Recorded", "7 days", "30 days"]) {
      const th = node("th", "", text);
      th.scope = "col";
      head.append(th);
    }
    const body = table.createTBody();
    for (const [key, label] of Object.entries({runs:"Runs", attempts:"Slot attempts", candidates:"Candidates",
      confirmed:"Confirmed results", interrupted:"Interruptions", stalled:"Stalled runs", gaps:"Evidence gaps", allowance:"Allowance"})) {
      const tr = body.insertRow();
      const th = node("th", "", label);
      th.scope = "row";
      tr.append(th);
      for (const w of brief.trends) {
        tr.insertCell().textContent = !w.runs && key !== "runs" ? "—" : key === "allowance" ?
          units(w.allowance) + (w.missing_allowance ? "*" : "") : w[key];
      }
    }
    const key = details("Counting rules");
    key.append(node("p", "", "Slot attempts include retries and exclude skips. Interruptions count unfinished attempts in stopped runs, superseded attempts and orphans closed on resume. Stale heartbeats are separate. Candidate rows and confirmed results use the latest slot per ID. Missing evidence can understate results."));
    $("windows").append(table, node("p", "note", "Allowance is API-equivalent usage, not a cash bill." +
      (brief.trends.some(w => w.missing_allowance) ? " *Usage missing for some runs." : "")), key);
  }

  function renderHistory(nights) {
    if (!nights.length) return;
    $("archive").hidden = false;
    $("history-title").textContent = "Run history · " + count(nights.length, "run");
    const size = 10;
    let start = 0;
    const index = nights.map(n => {
      const terms = [n.run_id, n.date, n.status, n.label, n.display_state, ...n.limitations];
      for (const s of n.slots) {
        terms.push(s.id, s.arm, s.problem, titleCase(s.problem), s.mission.title, s.status, s.label, reason(s),
          s.retro?.excerpt, s.confirmed && "confirmed", s.publishable && "publishable",
          ...s.candidates.flatMap(c => [c.idea, c.model, c.status, c.negative_result]));
      }
      return {night:n, text: terms.filter(Boolean).join(" ").toLowerCase()};
    });
    let results = index;
    function page() {
      $("history").replaceChildren();
      $("previous").disabled = start === 0;
      $("next").disabled = start + size >= results.length;
      $("range").textContent = results.length ? (start+1) + "–" + Math.min(start+size, results.length) +
        " of " + results.length : "No matching runs";
      results.slice(start, start + size).forEach(({night:n}) => {
        const t = n.totals;
        const title = [n.run_id, n.label || words(n.status), count(t.candidates, "candidate"),
          t.promising + " promising", t.confirmed + " confirmed", t.publishable + " publishable"].join(" · ");
        const entry = details(title);
        entry.addEventListener("toggle", () => {
          if (entry.open && entry.childElementCount === 1) entry.append(runDetail(n));
        });
        $("history").append(entry);
      });
    }
    $("search").addEventListener("input", () => {
      const query = $("search").value.toLowerCase().trim();
      results = index.filter(item => item.text.includes(query));
      start = 0;
      page();
    });
    $("previous").onclick = () => { start -= size; page(); };
    $("next").onclick = () => { start += size; page(); };
    page();
  }

  function renderIncumbents(brief) {
    if (!brief.incumbents.length && !brief.legacy.length) return;
    $("incumbents").hidden = false;
    for (const r of brief.incumbents) {
      const row = details(titleCase(r.problem) + " · " + r.record_source);
      fact(row, "Incumbent", words(r.incumbent.classification));
      if (r.incumbent.evidence_path) row.append(source(r.incumbent.evidence_path));
      fact(row, "Stored comparison", r.beating_record + " of " + r.targets.length + " beat the stored value" +
        (r.record_kind === "public" ? " · " + r.unsubmitted_beats + " without logged submission" : " · local baseline"));
      if (r.targets.length) row.append(source(r.scores_path));
      $("scores").append(row);
    }
    for (const r of brief.legacy) {
      const row = details(titleCase(r.problem) + " · unvalidated legacy run");
      fact(row, "Legacy", count(r.iterations, "iteration") + " · " + count(r.champions, "champion"));
      fact(row, "Reported wins", r.wins.join(", "));
      fact(row, "Last champion idea", r.last_champion_idea);
      $("scores").append(row);
    }
  }

  async function load() {
    try {
      const response = await fetch("/api/morning");
      const brief = await response.json();
      if (!response.ok) throw new Error(brief.message || "Request failed");
      renderOverview(brief);
      renderAttention(brief.attention);
      renderMissions(brief);
      renderTrend(brief);
      renderHistory(brief.nights);
      renderIncumbents(brief);
      $("loading").hidden = true;
      $("report").hidden = false;
    } catch (error) {
      $("loading").textContent = "Could not read the morning brief. " + error.message;
    }
  }
  load();
})();
