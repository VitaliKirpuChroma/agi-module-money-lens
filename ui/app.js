// Money Lens page: the month dashboard (tiles, category donut and bars, 12-month trend, what stands out, the forecast), transactions with inline category edits, subscriptions, budgets, and importing by drag and drop.
(function () {
  'use strict';
  const { h, api, guard, toast, empty, badge } = window.kit;
  const NS = 'http://www.w3.org/2000/svg';
  const SLOTS = { groceries: 1, rent: 2, eating_out: 3, transport: 4, subscriptions: 5, utilities: 6, shopping: 7 };
  const state = { month: '', currency: 'EUR', cats: [], months: [], tab: 'overview', applyAll: true, empty: true };
  const app = document.getElementById('app');
  const monthSel = h('select', { class: 'k-select', title: 'Month', onchange: () => { state.month = monthSel.value; show(state.tab); } });
  const fileInput = h('input', { type: 'file', multiple: true, hidden: true, onchange: () => { importFiles([...fileInput.files]); fileInput.value = ''; } });
  document.body.append(fileInput);

  function s(tag, attrs, ...kids) {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v != null) el.setAttribute(k, v);
    for (const kid of kids.flat()) if (kid != null) el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    return el;
  }
  function money(cents, opts = {}) {
    const v = (cents || 0) / 100;
    try {
      return new Intl.NumberFormat(undefined, { style: 'currency', currency: state.currency, signDisplay: opts.signed ? 'exceptZero' : 'auto', maximumFractionDigits: opts.whole ? 0 : 2, minimumFractionDigits: opts.whole ? 0 : 2 }).format(v);
    } catch (e) { return (opts.signed && v > 0 ? '+' : '') + v.toFixed(2) + ' ' + state.currency; }
  }
  function color(cat) { return SLOTS[cat] ? `var(--s${SLOTS[cat]})` : 'var(--s-other)'; }
  function monthName(label) {
    const m = /^(\d{4})-(\d{2})$/.exec(label || '');
    if (!m) return label || '';
    return new Date(+m[1], +m[2] - 1, 1).toLocaleDateString(undefined, { month: 'short', year: 'numeric' });
  }
  function loading() { return h('div', { class: 'ml-loading' }, h('span', { class: 'k-spin' }), 'Loading…'); }
  function card(title, ...kids) { return h('section', { class: 'k-card' }, h('h2', null, title), ...kids); }
  function catOptions(selected) {
    return state.cats.map((c) => h('option', { value: c.id, selected: c.id === selected, text: c.label }));
  }

  async function importFiles(files) {
    if (!files.length) return;
    const results = [];
    toast(`Importing ${files.length} file${files.length > 1 ? 's' : ''}…`);
    for (const f of files) {
      const r = await guard(() => api('api/import', { body: f, query: { name: f.name } }));
      if (r) results.push(r);
    }
    if (results.length) {
      const added = results.reduce((n, r) => n + r.added, 0);
      toast(`Imported ${added} new transactions (${results.reduce((n, r) => n + r.skipped, 0)} already known).`, 'ok', 6000);
      state.lastImport = results;
      state.month = '';
      await refreshMeta();
      show(state.tab === 'import' ? 'import' : 'overview');
    }
  }

  let dragDepth = 0;
  document.addEventListener('dragenter', (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { dragDepth++; document.body.classList.add('ml-dragging'); } });
  document.addEventListener('dragleave', () => { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) document.body.classList.remove('ml-dragging'); });
  document.addEventListener('dragover', (e) => e.preventDefault());
  document.addEventListener('drop', (e) => { e.preventDefault(); dragDepth = 0; document.body.classList.remove('ml-dragging'); if (e.dataTransfer.files.length) importFiles([...e.dataTransfer.files]); });

  function dropBox(big) {
    return h('div', { class: 'k-drop ml-drop', onclick: () => fileInput.click() },
      h('span', { class: 'ml-big', text: '⇪' }),
      h('b', { text: big ? 'Drop your bank exports here' : 'Drop more exports here, or click to choose' }),
      h('span', { text: 'CSV, Excel (.xlsx), OFX/QFX, QIF or CAMT.053, from any bank. Overlapping exports are fine: rows already here are skipped.' }),
      h('span', { class: 'k-small', text: 'Everything stays on this computer. No bank login, nothing uploaded anywhere.' }));
  }

  function donut(rows, total) {
    const size = 180, r = 70, w = 22;
    const svg = s('svg', { viewBox: `0 0 ${size} ${size}`, width: size, height: size, class: 'ml-chart', role: 'img', 'aria-label': 'Spending by category' });
    const groups = {};
    for (const row of rows) { if (row.spent <= 0) continue; const key = SLOTS[row.category] ? row.category : 'other_all'; groups[key] = (groups[key] || 0) + row.spent; }
    const parts = Object.entries(groups).sort((a, b) => (SLOTS[a[0]] || 99) - (SLOTS[b[0]] || 99));
    const sum = parts.reduce((n, [, v]) => n + v, 0) || 1;
    let angle = -Math.PI / 2;
    const gap = parts.length > 1 ? 0.025 : 0;
    for (const [key, value] of parts) {
      const sweep = (value / sum) * Math.PI * 2;
      const a0 = angle + gap / 2, a1 = angle + sweep - gap / 2;
      angle += sweep;
      if (a1 <= a0) continue;
      const c = size / 2, p = (a) => `${c + r * Math.cos(a)} ${c + r * Math.sin(a)}`;
      const d = sweep >= Math.PI * 2 - 0.001 ? `M ${c} ${c - r} A ${r} ${r} 0 1 1 ${c - 0.01} ${c - r}` : `M ${p(a0)} A ${r} ${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${p(a1)}`;
      const label = key === 'other_all' ? 'Everything else' : (state.cats.find((x) => x.id === key) || { label: key }).label;
      svg.append(s('path', { d, fill: 'none', stroke: key === 'other_all' ? 'var(--s-other)' : color(key), 'stroke-width': w, 'stroke-linecap': 'butt' }, s('title', null, `${label}: ${money(value)} (${Math.round(100 * value / sum)}%)`)));
    }
    svg.append(s('text', { x: size / 2, y: size / 2 - 4, 'text-anchor': 'middle', style: 'font-size:16px;font-weight:600;fill:var(--ink)' }, money(total, { whole: true })));
    svg.append(s('text', { x: size / 2, y: size / 2 + 14, 'text-anchor': 'middle' }, 'spent'));
    return svg;
  }

  function categoryBars(rows) {
    const spent = rows.filter((r) => r.spent > 0);
    if (!spent.length) return empty('No spending in this month.');
    const top = Math.max(...spent.map((r) => r.spent));
    return h('div', { class: 'ml-cats' }, spent.map((r) => {
      const change = r.change_pct == null ? 'new' : (r.change_pct > 0 ? '+' : '') + r.change_pct + '%';
      return h('div', { class: 'ml-cat', title: `${r.label}: ${money(r.spent)}, ${r.share}% of spending, ${change} vs previous` },
        h('i', { style: { background: color(r.category) } }),
        h('span', null, h('a', { href: '#transactions', onclick: (e) => { e.preventDefault(); state.filterCat = r.category; show('transactions'); }, text: r.label })),
        h('span', { class: 'ml-num' }, money(r.spent), ' ', h('small', { class: r.change > 0 ? 'ml-up' : r.change < 0 ? 'ml-down' : 'k-muted', text: change })),
        h('div', { class: 'ml-track' }, h('em', { style: { width: Math.max(1, 100 * r.spent / top) + '%', background: color(r.category) } })));
    }));
  }

  function lineChart(series, labels, opts = {}) {
    const W = 640, H = opts.height || 200, L = 56, R = 14, T = 10, B = 26;
    const all = series.flatMap((x) => x.values).concat(opts.zero === false ? [] : [0]);
    let lo = Math.min(...all), hi = Math.max(...all);
    if (hi === lo) { hi += 100; lo -= 100; }
    const pad = (hi - lo) * 0.08; hi += pad; if (lo < 0 || opts.zero === false) lo -= pad;
    const x = (i) => L + (labels.length > 1 ? (i * (W - L - R)) / (labels.length - 1) : (W - L - R) / 2);
    const y = (v) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
    const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'ml-chart', role: 'img', 'aria-label': opts.label || 'chart' });
    for (let k = 0; k <= 3; k++) {
      const v = lo + ((hi - lo) * k) / 3;
      svg.append(s('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: 'ml-grid' }), s('text', { x: L - 6, y: y(v) + 4, 'text-anchor': 'end' }, money(v, { whole: true })));
    }
    const step = Math.ceil(labels.length / (opts.ticks || 12));
    labels.forEach((lab, i) => { if (i % step === 0 || i === labels.length - 1) svg.append(s('text', { x: x(i), y: H - 6, 'text-anchor': 'middle' }, opts.tick ? opts.tick(lab) : lab)); });
    for (const ser of series) {
      const d = ser.values.map((v, i) => `${i ? 'L' : 'M'} ${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(' ');
      svg.append(s('path', { d, fill: 'none', stroke: ser.color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
      if (ser.values.length <= 24) ser.values.forEach((v, i) => svg.append(s('circle', { cx: x(i), cy: y(v), r: 3.5, fill: ser.color, stroke: 'var(--bg-2)', 'stroke-width': 2 })));
    }
    const cross = s('line', { y1: T, y2: H - B, stroke: 'var(--ink-3)', 'stroke-width': 1, 'stroke-dasharray': '3 3', visibility: 'hidden' });
    svg.append(cross);
    const tip = h('div', { class: 'ml-tip', hidden: true });
    const box = h('div', { class: 'ml-plot' }, svg, tip);
    const hit = s('rect', { x: L, y: T, width: W - L - R, height: H - T - B, fill: 'transparent' });
    svg.append(hit);
    hit.addEventListener('mousemove', (e) => {
      const rect = svg.getBoundingClientRect();
      const px = ((e.clientX - rect.left) / rect.width) * W;
      const i = Math.max(0, Math.min(labels.length - 1, Math.round(((px - L) / (W - L - R)) * (labels.length - 1))));
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible');
      tip.hidden = false;
      tip.replaceChildren(h('b', { text: opts.tick ? opts.tick(labels[i], true) : labels[i] }), ...series.map((ser) => h('div', null, h('span', { style: { color: ser.color }, text: '● ' }), `${ser.name}: ${money(ser.values[i])}`)));
      tip.style.left = (x(i) / W) * rect.width + 'px';
      tip.style.top = (Math.min(...series.map((ser) => y(ser.values[i]))) / H) * rect.height + 'px';
    });
    hit.addEventListener('mouseleave', () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); });
    return box;
  }

  function legend(items) { return h('div', { class: 'ml-legend' }, items.map(([name, c]) => h('span', null, h('i', { style: { background: c } }), name))); }

  function tile(label, value, sub, cls) { return h('div', { class: 'ml-tile' }, h('span', { text: label }), h('b', { class: cls, text: value }), sub ? h('small', null, sub) : null); }
  function delta(now, before, upIsBad) {
    if (!before) return 'no earlier month';
    const pct = Math.round((100 * (now - before)) / Math.abs(before));
    const cls = pct === 0 ? 'k-muted' : (pct > 0) === upIsBad ? 'ml-up' : 'ml-down';
    return h('span', null, h('span', { class: cls, text: (pct > 0 ? '▲ ' : pct < 0 ? '▼ ' : '') + Math.abs(pct) + '%' }), ' vs previous month');
  }

  async function overview() {
    const o = await api('api/overview', { query: { month: state.month } });
    state.currency = o.currency || state.currency;
    if (o.empty) {
      return [card('Start with a bank export', h('p', { class: 'k-muted', text: 'Download your account history from online banking (CSV, Excel, OFX, QIF or CAMT.053 all work) and drop the file anywhere on this page. Money Lens works out the layout, categorises every transaction and finds your subscriptions.' }), dropBox(true))];
    }
    const p = o.previous;
    const out = [h('div', { class: 'ml-tiles' },
      tile('Income', money(o.income), delta(o.income, p.income, false)),
      tile('Spending', money(o.spending), delta(o.spending, p.spending, true)),
      tile('Net', money(o.net, { signed: true }), `${o.count} transactions`, o.net < 0 ? 'ml-up' : ''),
      tile('Kept of income', o.savings_rate == null ? '–' : o.savings_rate + '%', `${o.period.start} to ${o.period.last}`))];
    out.push(h('div', { class: 'ml-two' },
      card('Where it went', h('div', { class: 'ml-split' }, donut(o.categories, o.spending), categoryBars(o.categories))),
      card(o.trend.length >= 12 ? 'Last 12 months' : 'Month by month', legend([['Income', 'var(--s3)'], ['Spending', 'var(--s1)']]),
        lineChart([{ name: 'Income', color: 'var(--s3)', values: o.trend.map((t) => t.income) }, { name: 'Spending', color: 'var(--s1)', values: o.trend.map((t) => t.spending) }],
          o.trend.map((t) => t.label), { label: 'Income and spending by month', tick: (l, long) => long ? monthName(l) : monthName(l).split(' ')[0] }))));
    const extra = h('div', { class: 'ml-two' }, card('Worth a look', loading()), card('Next 60 days', loading()));
    out.push(extra);
    if (Object.keys(o.other_currencies || {}).length) out.push(h('p', { class: 'k-muted k-small', text: 'Not counted above (other currencies): ' + Object.entries(o.other_currencies).map(([c, v]) => `${(v / 100).toFixed(2)} ${c}`).join(', ') }));
    out.push(h('p', { class: 'k-muted k-small', text: 'Facts from your own statements, not financial or investment advice. Transfers between your accounts and savings are not counted as spending.' }));
    api('api/insights', { query: { month: state.month } }).then((i) => extra.children[0].replaceWith(insightsCard(i))).catch((e) => toast(e.message, 'error'));
    api('api/forecast', { query: { days: 60 } }).then((f) => extra.children[1].replaceWith(forecastCard(f))).catch((e) => toast(e.message, 'error'));
    return out;
  }

  function insightsCard(i) {
    const items = [];
    for (const c of i.changes || []) items.push(['↕', `${c.label}: ${money(c.change, { signed: true })}` + (c.change_pct == null ? ' (new this month)' : ` (${c.change_pct > 0 ? '+' : ''}${c.change_pct}%)`)]);
    for (const u of i.unusual || []) items.push(['⚑', `Unusual: ${u.description.slice(0, 60)}, ${money(-u.amount)} on ${u.date} (usually about ${money(u.typical)})`]);
    if (i.fees && i.fees.count) items.push(['€', `Bank fees and interest: ${money(i.fees.total)} in ${i.fees.count} charge${i.fees.count > 1 ? 's' : ''}`]);
    for (const d of i.duplicates || []) items.push(['⧉', `Possible duplicate: ${d.description.slice(0, 50)}, ${money(-d.amount)} on ${d.dates.join(' and ')}`]);
    for (const r of i.price_rises || []) items.push(['▲', `${r.name} went up from ${money(r.from)} to ${money(r.to)} (${money(r.yearly_extra)} more a year)`]);
    for (const f of i.forgotten || []) items.push(['?', `${f.name}: ${money(-f.amount * 100)} ${f.cadence} since ${f.first}, never changed. Still using it?`]);
    if (i.uncategorised) items.push(['·', i.uncategorised === 1 ? "1 transaction has no category yet" : `${i.uncategorised} transactions have no category yet`]);
    return card('Worth a look', items.length ? h('ul', { class: 'ml-insights' }, items.map(([icon, text]) => h('li', null, h('span', { text: icon }), h('span', { text })))) : empty('Nothing stands out this month.'));
  }

  function forecastCard(f) {
    if (f.empty) return card('Next 60 days', empty('No data yet.'));
    const series = f.series.filter((p) => p.date >= f.start);
    const box = card('Next 60 days',
      h('div', { class: 'ml-tiles' }, tile('Expected in 60 days', money(f.end_balance), `from ${money(f.today_balance)} today`), tile('Lowest point', money(f.lowest.balance), f.lowest.date, f.lowest.balance < 0 ? 'ml-up' : '')),
      lineChart([{ name: 'Balance', color: 'var(--s1)', values: series.map((p) => p.balance) }], series.map((p) => p.date), { height: 160, zero: false, ticks: 6, label: 'Forecast balance', tick: (d, long) => long ? d : d.slice(5) }),
      h('details', null, h('summary', { class: 'k-small k-muted', text: 'How this is worked out' }), h('ul', { class: 'k-small k-muted' }, f.assumptions.map((a) => h('li', { text: a })))));
    return box;
  }

  async function transactions() {
    const q = h('input', { class: 'k-input', placeholder: 'Search descriptions…', value: state.q || '' });
    const cat = h('select', { class: 'k-select' }, h('option', { value: '', text: 'All categories' }), catOptions(state.filterCat || ''));
    const dir = h('select', { class: 'k-select' }, [['all', 'In and out'], ['out', 'Money out'], ['in', 'Money in']].map(([v, t]) => h('option', { value: v, text: t, selected: state.dir === v })));
    const all = h('label', { class: 'k-small k-row', title: 'When on, changing a category also changes every transaction from the same merchant and remembers it for future imports.' }, h('input', { type: 'checkbox', checked: state.applyAll, onchange: (e) => { state.applyAll = e.target.checked; } }), 'Apply category changes to the whole merchant');
    const list = h('div', null, loading());
    const head = h('div', { class: 'k-small k-muted' });
    let offset = 0;
    async function load(reset) {
      if (reset) { offset = 0; list.replaceChildren(loading()); }
      state.q = q.value; state.filterCat = cat.value; state.dir = dir.value;
      const r = await guard(() => api('api/transactions', { query: { q: q.value, category: cat.value, direction: dir.value, month: state.month, offset, limit: 100 } }));
      if (!r) return;
      head.textContent = `${r.total} transactions, together ${money(r.sum, { signed: true })}${state.month ? '' : ' (all months)'}`;
      const rows = r.rows.map((t) => {
        const sel = h('select', { class: 'k-select ml-catsel', onchange: async () => {
          const res = await guard(() => api(`api/transactions/${t.id}/category`, { body: { category: sel.value, all: state.applyAll } }));
          if (res) { toast(`${res.changed} transaction${res.changed === 1 ? '' : 's'} now ${res.label}` + (res.rule ? ` (rule "${res.rule}" remembered)` : ''), 'ok'); if (res.changed > 1) load(true); }
        } }, catOptions(t.category));
        return h('tr', null, h('td', { class: 'ml-num', text: t.date }),
          h('td', null, h('div', { class: 'ml-desc', title: t.description }, t.description, h('small', { text: t.account }))),
          h('td', null, sel),
          h('td', { class: 'num' }, h('span', { class: 'ml-amount' + (t.cents > 0 ? ' in' : ''), text: money(t.cents, { signed: true }) })));
      });
      const table = h('div', { class: 'k-table-wrap', style: { maxHeight: '70vh' } }, h('table', { class: 'k-table' }, h('thead', null, h('tr', null, h('th', { text: 'Date' }), h('th', { text: 'Description' }), h('th', { text: 'Category' }), h('th', { class: 'num', text: 'Amount' }))), h('tbody', null, rows)));
      if (reset || offset === 0) list.replaceChildren(r.rows.length ? table : empty('No transactions match.', 'Try another month or clear the filters.'));
      else list.querySelector('tbody').append(...rows);
      offset += r.rows.length;
      const more = list.querySelector('.ml-more'); if (more) more.remove();
      if (offset < r.total) list.append(h('div', { class: 'k-row ml-more', style: { marginTop: '8px' } }, h('button', { class: 'k-btn', text: `Show more (${r.total - offset} left)`, onclick: () => load(false) })));
    }
    let timer;
    q.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => load(true), 250); });
    cat.addEventListener('change', () => load(true));
    dir.addEventListener('change', () => load(true));
    load(true);
    return [card('Transactions', h('div', { class: 'ml-filters' }, q, cat, dir, all), head, list)];
  }

  async function subscriptions() {
    const r = await api('api/subscriptions');
    const out = r.items.filter((x) => x.amount < 0);
    const active = out.filter((x) => x.active);
    if (!r.items.length) return [card('Subscriptions and bills', empty('No recurring payments found yet.', 'They show up after about three payments in a row (two for yearly ones). Import a few months of history.'))];
    const subs = active.filter((x) => x.kind === 'subscription');
    const sum = (xs) => xs.reduce((n, x) => n + Math.round(x.yearly * 100), 0);
    const showAll = h('input', { type: 'checkbox', checked: !!state.allRecurring, onchange: (e) => { state.allRecurring = e.target.checked; show('subscriptions'); } });
    const rows = (state.allRecurring ? r.items : active).map((x) => ({ ...x }));
    const kindBadge = { subscription: ['subscription', 'info'], bill: ['bill', ''], transfer: ['transfer', ''], income: ['income', 'ok'] };
    return [h('div', { class: 'ml-tiles' },
      tile('Subscriptions a year', money(sum(subs)), `${subs.length} active`),
      tile('All recurring out a year', money(sum(active)), `${active.length} subscriptions, bills and transfers`),
      tile('Price rises found', String(out.reduce((n, x) => n + x.changes.filter((c) => c.to > c.from).length, 0)), 'on fixed-price payments')),
    card('Recurring payments', h('label', { class: 'k-small k-row' }, showAll, 'Also show income and ones that stopped'),
      kit.table(rows, [
        { label: 'Name', render: (x) => h('span', null, h('b', { text: x.name }), ' ', x.forgotten ? badge('old, never changed', 'warn') : null, !x.active ? badge('stopped') : null) },
        { label: 'Kind', render: (x) => badge(...kindBadge[x.kind]) },
        { label: 'Every', key: 'cadence' },
        { label: 'Amount', num: true, render: (x) => money(Math.abs(x.amount) * 100) },
        { label: 'A year', num: true, render: (x) => money(x.yearly * 100) },
        { label: 'Next', render: (x) => x.active ? x.next_due : '–' },
        { label: 'Price changes', render: (x) => x.changes.length ? h('div', null, x.changes.map((c) => h('div', { class: c.to > c.from ? 'ml-up' : 'ml-down', text: `${money(c.from * 100)} → ${money(c.to * 100)} (${c.date})` }))) : '' },
      ], { height: '65vh' }),
      h('p', { class: 'k-small k-muted', text: 'Found from the rhythm of your payments. "Old, never changed" marks subscriptions that have run unchanged for months: worth checking you still use them.' }))];
  }

  async function budgets() {
    const b = await api('api/budgets', { query: { month: state.month } });
    const statusColor = { over: 'var(--bad)', 'over pace': 'var(--warn)', close: 'var(--warn)', 'on track': 'var(--good)' };
    const statusKind = { over: 'bad', 'over pace': 'warn', close: 'warn', 'on track': 'ok' };
    async function save(category, amount) {
      const r = await guard(() => api('api/budgets', { body: { category, amount } }));
      if (r) { toast(r.cents ? `Budget for ${r.label} saved` : `Budget for ${r.label} removed`, 'ok'); show('budgets'); }
    }
    const list = b.rows.map((r) => {
      const input = h('input', { class: 'k-input ml-num', type: 'number', min: 0, step: 10, value: (r.budget / 100).toFixed(0) });
      return h('div', { class: 'ml-budget' },
        h('div', null, h('b', { text: r.label }), h('div', { class: 'k-small k-muted' }, `${money(r.spent)} of ${money(r.budget)}`)),
        h('div', null, h('div', { class: 'ml-meter', title: `${r.used_pct}% used, on pace for ${money(r.projected)}` }, h('em', { style: { width: Math.min(100, r.used_pct) + '%', background: statusColor[r.status] } }), r.projected > r.spent ? h('u', { style: { left: Math.min(100, 100 * r.projected / r.budget) + '%' } }) : null),
          h('div', { class: 'k-small k-row', style: { marginTop: '4px' } }, badge(r.status, statusKind[r.status]), h('span', { class: 'k-muted', text: r.left >= 0 ? `${money(r.left)} left` : `${money(-r.left)} over` }))),
        h('div', { class: 'k-row' }, input, h('button', { class: 'k-btn', text: 'Save', onclick: () => save(r.category, input.value) }), h('button', { class: 'k-btn k-btn--ghost', title: 'Remove this budget', text: '✕', onclick: () => save(r.category, 0) })));
    });
    const spendCats = state.cats.filter((c) => !['income', 'transfers', 'savings'].includes(c.id));
    const newCat = h('select', { class: 'k-select' }, spendCats.map((c) => h('option', { value: c.id, text: c.label })));
    const newAmt = h('input', { class: 'k-input', type: 'number', min: 0, step: 10, placeholder: 'Per month' });
    const add = card('Add a budget', h('div', { class: 'k-row' }, newCat, newAmt, h('button', { class: 'k-btn k-btn--primary', text: 'Add budget', onclick: () => newAmt.value && save(newCat.value, newAmt.value) })),
      b.unbudgeted.length ? h('p', { class: 'k-small k-muted' }, 'Spending without a budget this month: ', b.unbudgeted.sort((x, y) => y.spent - x.spent).slice(0, 6).map((u, i) => h('span', null, i ? ', ' : '', h('a', { href: '#budgets', onclick: (e) => { e.preventDefault(); newCat.value = u.category; newAmt.value = Math.ceil(u.spent / 1000) * 10; newAmt.focus(); }, text: u.label }), ` ${money(u.spent)}`))) : null);
    return [card(`Budgets for ${monthName(b.month)}`, list.length ? h('div', null, list) : empty('No budgets yet.', 'Add one below; Money Lens tells your AGI when a category goes over.')), add];
  }

  async function importView() {
    const out = [card('Import bank exports', dropBox(false), h('div', { class: 'k-row', style: { marginTop: '10px' } },
      h('button', { class: 'k-btn', text: 'Import from a file on this computer…', onclick: async () => {
        const path = await kit.pickPath({ files: true, title: 'Choose a bank export' });
        if (!path) return;
        const r = await guard(() => api('api/import-path', { body: { path } }));
        if (r) { state.lastImport = r; toast('Imported', 'ok'); await refreshMeta(); show('import'); }
      } })))];
    if (state.lastImport && state.lastImport.length) {
      out.push(card('Last import', state.lastImport.map((r) => r.error ? h('div', { class: 'ml-result' }, h('b', { text: r.name }), h('span', { class: 'ml-up', text: r.error })) :
        h('div', { class: 'ml-result' }, h('div', { class: 'k-row' }, h('b', { text: r.name }), badge(`${r.added} new`, 'ok'), badge(`${r.skipped} already known`), r.remembered ? badge('known layout', 'info') : badge('new layout remembered', 'info')),
          h('span', { class: 'k-small k-muted', text: `${r.first} to ${r.last} · account ${r.account}` }),
          h('span', { class: 'k-small', text: r.layout }),
          Object.keys(r.categories).length ? h('span', { class: 'k-small k-muted', text: Object.entries(r.categories).map(([k, v]) => `${k} ${v}`).join(' · ') }) : null))));
    }
    const st = await api('api/status');
    if (st.count) {
      out.push(card('What is here', kit.table(st.accounts, [{ label: 'Account', key: 'account' }, { label: 'Transactions', key: 'n', num: true }, { label: 'From', key: 'first' }, { label: 'To', key: 'last' }, { label: 'Currency', key: 'currency' }]),
        h('p', { class: 'k-small k-muted', text: `${st.imports} imports · ${st.layouts} bank layouts remembered · ${st.rules} category rules learned · stored in ${st.data}` })));
    }
    return out;
  }

  const views = { overview, transactions, subscriptions, budgets, import: importView };
  let showing = 0;
  async function show(id) {
    state.tab = id;
    const mine = ++showing;
    app.replaceChildren(loading());
    try {
      const parts = await views[id]();
      if (mine === showing) app.replaceChildren(...parts);
    } catch (e) {
      if (mine === showing) app.replaceChildren(empty('Something went wrong.', e.message));
      toast(e.message, 'error', 7000);
    }
  }

  async function refreshMeta() {
    const [cats, o] = await Promise.all([api('api/categories'), api('api/overview', { query: { months: 1 } })]);
    state.cats = cats;
    state.months = o.months || [];
    state.currency = o.currency || state.currency;
    state.empty = !!o.empty;
    monthSel.replaceChildren(h('option', { value: '', text: 'Latest month' }), state.months.map((m) => h('option', { value: m, selected: m === state.month, text: monthName(m) })));
    monthSel.hidden = state.empty;
  }

  kit.actions(monthSel, h('button', { class: 'k-btn k-btn--primary', text: 'Import…', onclick: () => fileInput.click() }),
    h('button', { class: 'k-btn', text: 'Save report', title: 'Write this month\'s HTML report and CSV to your report folder', onclick: async () => {
      const r = await guard(() => api('api/export', { body: { month: state.month } }));
      if (r) toast(`Saved ${r.html}`, 'ok', 8000);
    } }));
  refreshMeta().then(() => kit.tabs([['overview', 'Overview'], ['transactions', 'Transactions'], ['subscriptions', 'Subscriptions'], ['budgets', 'Budgets'], ['import', 'Import']], show))
    .catch((e) => { app.replaceChildren(empty('Money Lens could not load.', e.message)); });
})();
