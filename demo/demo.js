'use strict';

const byId = (id) => document.getElementById(id);
const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const price = (cents) => usd.format(cents / 100);
const label = (name) => name.replaceAll('_', ' ');

async function load(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function appendRow(table, values) {
  const row = table.insertRow();
  for (const value of values) row.insertCell().textContent = value;
}

function showInvestigation(ledger) {
  const { minimum_free_cents: minimum, fee_below_minimum_cents: fee } = ledger.claim;
  byId('finding').textContent = `Orders of ${price(minimum)} or more ship free. Smaller orders cost ${price(fee)} to ship.`;
  for (const check of ledger.fixture_checks) {
    appendRow(byId('fixture-checks'), [check.order_cents, check.expected_fee_cents, check.actual_fee_cents].map(price));
  }

  const buttons = byId('evidence-buttons');
  const observations = ledger.evidence.filter((record) => ledger.claim.evidence_ids.includes(record.evidence_id));
  const select = (record) => {
    const observation = record.observation;
    byId('symbol').textContent = `${observation.symbol} · 0x${observation.address}`;
    byId('pseudocode').textContent = observation.decompiled_c;
    for (const button of buttons.children) button.setAttribute('aria-pressed', String(button.textContent === record.evidence_id));
  };
  for (const record of observations) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = record.evidence_id;
    button.addEventListener('click', () => select(record));
    buttons.append(button);
  }
  select(observations[0]);
}

function showBenchmark(benchmark) {
  const picker = byId('policy');
  for (const result of benchmark.results) {
    appendRow(byId('benchmark-summary'), [label(result.policy), `${result.verified} / ${result.answerable}`,
      result.correct_abstentions, result.tool_calls]);
    const option = document.createElement('option');
    option.value = result.policy;
    option.textContent = label(result.policy);
    picker.append(option);
  }
  const showEpisodes = () => {
    const result = benchmark.results.find((row) => row.policy === picker.value);
    byId('episodes').replaceChildren(...result.episodes.map((episode) => {
      const item = document.createElement('li');
      const details = document.createElement('span');
      item.append(label(episode.task));
      details.textContent = `${episode.status} · ${label(episode.action)}`;
      item.append(details);
      return item;
    }));
  };
  picker.value = 'heuristic';
  picker.addEventListener('change', showEpisodes);
  showEpisodes();
}

Promise.all([load('evidence.json'), load('benchmark.json')]).then(([ledger, benchmark]) => {
  showInvestigation(ledger);
  showBenchmark(benchmark);
  byId('load-message').hidden = true;
  byId('results').hidden = false;
}).catch(() => {
  byId('load-message').textContent = 'The recorded results could not be loaded. Open the repository to inspect the saved reports.';
});
