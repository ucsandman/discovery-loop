'use strict';
const $ = id => document.getElementById(id);
const labels = {A: 'Global migration', B: 'Independent islands', C: 'Voluntary sharing', D: 'Single agent', E: 'Shared duplicate filter only'};
let studies = [], csrf, study;
const pct = n => (100 * n).toFixed(2) + '%';
const short = hash => hash.slice(0, 10);
function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}
function optionList(id, pairs) {
  $(id).replaceChildren(...pairs.map(([value, label]) => new Option(label, value)));
}
function fact(label, value) {
  const pair = document.createElement('div');
  pair.append(node('dt', label), node('dd', value));
  $('facts').append(pair);
}
function review() {
  const data = study.research;
  $('research').hidden = !data;
  if (!data) return;
  const n = data.unequal_blocks.length;
  $('verdict').textContent = (study.assessment ? 'C minus E · ' + study.assessment.decision + '. ' : '') +
    n + ' blocks with unequal calls, evaluations or charges. Token use and runtime can differ under equal caps.';
  $('followup').textContent = data.next_checks.join(' ');
  $('diagnostics').replaceChildren();
  for (const [arm, stats] of Object.entries(data.by_arm)) {
    const row = document.createElement('details');
    row.append(node('summary', arm + ' · ' + labels[arm] + ' · ' + stats.advances.length + ' proposals beat their parents'));
    if (arm === 'C') row.append(node('p', stats.offered_turns + ' offers · ' + stats.reported_adoptions +
      ' reported adoptions · ' + stats.beat_parents_after_adoption + ' beat the strongest input'));
    for (const [operator, counts] of Object.entries(stats.operators)) {
      row.append(node('p', operator + ' · ' + Object.entries(counts).map(([k,v]) => v + ' ' + k.replaceAll('_',' ')).join(' · ')));
    }
    const u = stats.usage;
    row.append(node('p', u.prompt_bytes + ' prompt bytes · ' + u.communication_bytes + ' coordination bytes · ' +
      (u.input_tokens == null ? 'token usage unavailable' : u.input_tokens + ' input tokens · ' + u.output_tokens + ' output tokens')));
    $('diagnostics').append(row);
  }
  for (const block of data.unequal_blocks) {
    $('diagnostics').append(node('p', 'Block ' + (block.block + 1) + ' · ' +
      Object.entries(block.by_arm).map(([k,values]) => k.replaceAll('_',' ') + ' ' +
        Object.entries(values).map(([a,v]) => a + ' ' + v).join(' / ')).join(' · ')));
  }
}
function detail() {
  const r = study.rows.find(item => item.arm === $('inspect').value && item.block === Number($('block').value));
  $('facts').replaceChildren();
  if (study.orders) fact('Run order', study.orders[r.block].split('').join(' → '));
  fact(study.stage ? 'Development costs' : 'Median ranks · 2, 3, 4', r.incumbent.join(' / ') + ' → ' + r.ranks.join(' / ') + ' · lower is better');
  if (study.stage) fact('Development gain', pct(r.gain));
  if (r.held_back_gain != null) fact('Final mean gain', pct(r.held_back_gain));
  fact('First gain', r.first_slot ? 'Slot ' + r.first_slot + (r.first_seconds == null ? '' : ' in ' + r.first_seconds.toFixed(2) + ' s') : 'None');
  fact('Allocation', Object.entries(r.by_agent).map(([i,n]) => 'Peer ' + i + ' × ' + n).join(' · ') +
    ' · ' + r.evaluations + ' evaluations · ' + r.solver_seconds.toFixed(2) + ' solver seconds');
  fact('Collaboration', r.messages + ' messages · ' + r.adoptions + ' adoptions · ' + r.checks + ' rechecks · ' +
    r.communication_bytes + ' coordination bytes · ' + r.shared_asts + ' structures proposed by several peers');
  fact('Usage', r.physical_calls + ' model calls · ' + r.reported_units.toFixed(3) + ' reported units · ' +
    (r.gain_per_unit == null ? 'gain per unit unavailable' : pct(r.gain_per_unit) + ' per charged unit') +
    (r.cash_billed == null ? ' · cash unknown' : ' · $0 cash'));
  fact('Best development solver', r.best_hash);
  $('lineage').replaceChildren();
  for (const e of r.trace) {
    const entry = document.createElement('details');
    const action = e.plan.adopted ? (study.stage ? 'reported same-turn adoption' : 'adopted crossover') : e.plan.operator;
    entry.append(node('summary', 'Slot ' + (e.turn + 1) + ' · peer ' + e.agent + ' · ' + action + ' · ' + e.status +
      (e.sent ? ' · sent ' + e.sent.kind : '')));
    entry.append(node('p', e.plan.parent_hashes.map(short).join(' + ') + ' → ' +
      (e.candidate_hash ? short(e.candidate_hash) : e.status)));
    if (e.sent) entry.append(node('p', 'Message ' + e.sent.id + ' to ' +
      (e.sent.to === 'all' ? 'all peers' : 'peer ' + e.sent.to) + ' · ' + e.sent.direction));
    if (e.read_ids.length) entry.append(node('p', 'Read messages ' + e.read_ids.join(', ')));
    if (e.choice?.claim) entry.append(node('p', 'Claim ' + e.choice.claim + (e.acquired ? ' acquired' : ' declined')));
    if (e.rechecked) entry.append(node('p', 'Checked certificate ' + short(e.rechecked)));
    entry.append(node('pre', JSON.stringify(e, null, 2)));
    $('lineage').append(entry);
  }
}
function show() {
  study = studies.find(item => item.run === $('study').value);
  $('comparison').hidden = !study;
  if (!study) return;
  $('mode').textContent = (study.stage ? 'Synthetic CVRP ' + study.stage : 'Matrix equipment check') + ' · ' + study.mode;
  $('definition').textContent = study.stage ? 'Mean gain is the development cost reduction from nearest neighbor. Final comparisons use separate cases. C minus E is primary.' :
    'Counts sum across blocks. Gain is the best qualifying relative score increase on one size, with no regressions.';
  $('allocation').textContent = study.blocks + (study.blocks === 1 ? ' block' : ' blocks') + ' · up to ' + study.calls + ' proposals per arm per block · ' + (study.stage ? '4 development cases' : '9 cells') + ' per evaluation · ' +
    study.seconds + ' s per cell · ' + study.unit_cap_per_arm_block + ' accounting units per arm per block';
  $('warning').textContent = (study.mode === 'synthetic replay' ? 'Scripted certificates only. ' : 'Experimental results only. ') +
    (!study.complete ? 'Incomplete run. Lost slots retained.' : Object.keys(study.totals).length === 1 ?
      'Single strategy only.' : study.matched_counts_and_charges ?
      'Call counts, cell counts and charges match within blocks.' : 'Equal realized usage could not be established.');
  $('totals').replaceChildren();
  if (study.screen) {
    $('warning').textContent = (study.fixture ? 'Scripted replay only. ' : '') +
      (study.screen.passed ? 'Gate passed. No automatic launch.' : 'Stop. Gate failed. ' + study.screen.failures.join(', '));
  }
  const arms = Object.keys(study.totals).sort();
  for (const arm of arms) {
    const t = study.totals[arm], tr = document.createElement('tr');
    const gain = t.final_mean_gain == null ? pct(t.mean_gain) : pct(t.mean_gain) + ' dev / ' + pct(t.final_mean_gain) + ' final';
    for (const value of [arm + ' · ' + labels[arm], gain, t.unique_valid, t.duplicates, t.invalid,
      t.lost, t.cells, t.messages, t.physical_calls, t.charged_units.toFixed(3)]) tr.append(node('td', value));
    $('totals').append(tr);
  }
  $('contrasts').textContent = Object.entries(study.contrasts).sort(([a], [b]) =>
    Number(b === study.primary) - Number(a === study.primary)).map(([name, val]) =>
    (study.primary === name ? 'Primary final contrast ' : '') + name + ' ' + pct(val.mean) + (study.fixture ?
      ' (scripted)' : val.percentile95 ? ' (95% bootstrap interval ' + val.percentile95.map(pct).join(' to ') + ')' : ' (one block)')).join(' · ');
  const estimate = study.screen?.estimate;
  if (estimate) $('contrasts').textContent = estimate.blocks + ' planned blocks · ' + estimate.calls + ' calls · ' +
    (estimate.tokens_at_D_rate ?? 'unknown') + ' tokens · ' + estimate.hours_at_D_rate + ' hours at the observed D rate';
  if (study.screen?.pilot_options) $('contrasts').textContent = study.screen.pilot_options.map(p =>
    p.blocks + ' C/E blocks · ' + p.calls + ' calls · ' + p.planned_solver_hours + ' solver hours · ' +
    p.detectable_paired_sds.toFixed(2) + ' paired SDs').join(' | ');
  review();
  optionList('inspect', arms.map(a => [a, a + ' · ' + labels[a]]));
  if (arms.includes('C')) $('inspect').value = 'C';
  optionList('block', Array.from({length:study.blocks}, (_, i) => [i, 'Block ' + (i+1)]));
  detail();
}
async function load(selected) {
  const response = await fetch('/api/swarm');
  if (!response.ok) throw new Error('Cannot read saved experiments.');
  const data = await response.json();
  csrf = data.csrf_token;
  studies = data.studies;
  optionList('study', studies.map(s => [s.run, s.run + ' · ' + s.mode]));
  if (selected) $('study').value = selected;
  $('notice').textContent = (studies.length ? studies.length + (studies.length === 1 ? ' saved experiment.' : ' saved experiments.') : 'No studies yet. Choose a strategy for offline replay.') +
    (data.rejected ? ' Excluded ' + data.rejected + ' damaged receipts.' : '');
  $('replay').disabled = false;
  show();
}
$('study').onchange = show;
$('inspect').onchange = $('block').onchange = detail;
$('replay').onclick = async () => {
  $('replay').disabled = true;
  $('notice').textContent = 'Checking scripted tensor certificates…';
  try {
    const response = await fetch('/api/swarm/replay', {method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
      body:JSON.stringify({strategy:$('strategy').value})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.message);
    await load(data.run);
  } catch (error) {
    $('notice').textContent = error.message;
  } finally {
    $('replay').disabled = false;
  }
};
load().catch(error => { $('notice').textContent = error.message; });
