// The Streamlit component is mounted once per browser session.
// Charts and pagination are local. New target cohorts and simulations run in Python.
export default function planner({ parentElement, data: d, setStateValue }) {
  const root = parentElement.querySelector('#planner');
  const company = 'Dr. Reddy’s';
  const targets = 'Targets & fairness';
  const { quarters, markets } = d.earnings;
  const pages = {
    Dashboard: 'layout-grid',
    [company]: 'briefcase-medical',
    [targets]: 'target',
    Analytics: 'chart-column-big',
    Performance: 'chart-no-axes-combined',
    'HCP continuity': 'contact-round',
    'Scenario builder': 'layers',
    Comparison: 'git-compare-arrows',
    Handovers: 'clipboard-check',
    'Data quality': 'database',
    Settings: 'settings',
  };
  const teams = ['PAIN-1', 'OTC-1', 'OTC GEN'];
  const colors = ['#8050ed', '#db6905', '#f1c249', '#30aeae'];
  const icons = ['pill', 'heart-pulse', 'cross', 'activity'];
  const months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
  const periods = {
    'Jan – Dec 2024': [1, 12],
    'Jul – Dec 2024': [7, 12],
    'Jan – Jun 2024': [1, 6],
    'Q1 2024': [1, 3],
    'Q2 2024': [4, 6],
    'Q3 2024': [7, 9],
    'Q4 2024': [10, 12],
  };
  const blank = {
    region: 'All regions',
    team: 'All teams',
    view: 'Representatives',
    tier: 'All',
    segment: 'All',
    term: '',
    offset: 0,
    sort: '',
    desc: false,
    zoom: 1,
    state: '',
  };
  const s = (parentElement.plannerState ??= {
    ...blank,
    page: d.open_earnings ? company : d.open_targets ? targets : 'Dashboard',
    targetView: 'Diagnostics',
    method: 'Current',
    quarter: 'Q4 2024',
    fiscal: quarters.at(-1).fiscal,
    series: 'global_generics',
    period: Object.keys(periods)[0],
    interval: 'Monthly',
    measure: 'revenue',
    template: 'PAIN1_ATTRITION',
    dark: false,
  });
  const k = d.kpis,
    run = d.run,
    cfg = d.config,
    result = d.reply;
  const names = { revenue: 'Sales', units: 'Units', calls: 'Calls' };
  const esc = (v) =>
    String(v ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  const icon = (id, w = 19) =>
    `<svg aria-hidden="true" width="${w}" height="${w}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${d.icons[id]}</svg>`;
  const num = (n, digits = 0) =>
    n == null
      ? '—'
      : Number(n).toLocaleString('en-US', {
          maximumFractionDigits: digits,
          minimumFractionDigits: digits,
        });
  const usd = (n) => '$' + num(n),
    pct = (v, total) => num(total ? (v / total) * 100 : 0, 1) + '%';
  const sum = (rows, key) => rows.reduce((a, r) => a + Number(r[key] || 0), 0);
  const unique = (rows, key) => [...new Set(rows.map((r) => r[key]))].sort();
  const money = (n) => (n >= 1e6 ? '$' + num(n / 1e6, 2) + 'M' : usd(n));
  const dot = (i, c = colors) => `<i class="dot" style="background:${c[i]}"></i>`;
  const legend = (items, c = colors) =>
    `<div class="legend">${items.map((x, i) => `<span>${dot(i, c)}${esc(x)}</span>`).join('')}</div>`;
  const teamIcon = (i) =>
    `<span class="team-icon" style="color:${colors[i]}">${icon(icons[i], 17)}</span>`;
  const btn = (act, label, ic = '', cl = '', val = '') =>
    `<button type="button" class="${cl}" data-do="${act}" data-val="${esc(val)}">${ic ? icon(ic, 17) : ''}${esc(label)}</button>`;
  const round = (act, ic, title, cl = '', val = '') =>
    `<button type="button" class="round ${cl}" data-do="${act}" data-val="${esc(val)}" aria-label="${esc(title)}" title="${esc(title)}">${icon(ic, 18)}</button>`;
  const select = (name, options, value, title, ic = '') =>
    `<span class="select ${ic ? 'with-icon' : ''}">${ic ? icon(ic, 16) : ''}<select aria-label="${esc(title)}" name="${name}">${options
      .map((op) => {
        let [v, t] = Array.isArray(op) ? op : [op, op];
        return `<option value="${esc(v)}" ${value === v ? 'selected' : ''}>${esc(t)}</option>`;
      })
      .join('')}</select>${icon('chevron-down', 16)}</span>`;
  const field = (label, el) => `<label>${esc(label)}${el}</label>`;
  const input = (name, value, attrs = '') =>
    `<input name="${name}" value="${esc(value)}" ${attrs}>`;
  const number = (n, v, min, max, step = 1) =>
    input(n, v, `type="number" min="${min}" max="${max}" step="${step}" required`);
  const search = (name = 'term', placeholder = 'Search') =>
    `<div class="search">${icon('search', 17)}${input(name, name === 'term' ? s.term : '', `type="search" placeholder="${placeholder}" aria-label="${placeholder}" autocomplete="off"`)}</div>`;
  const head = (title, actions = '') => `<div class="line"><h2>${esc(title)}</h2>${actions}</div>`;
  const card = (body, cl = '') => `<section class="card ${cl}">${body}</section>`;
  const tabs = (name, list) =>
    `<div class="tabs">${list.map((x) => btn('tab', x, '', x === s[name] ? 'active' : '', name + '|' + x)).join('')}</div>`;
  const info = (t) => `<p class="note">${esc(t)}</p>`;
  const metrics = (items) =>
    `<div class="metrics">${items.map(([title, value, ic, detail = '', badge = '']) => card(`<div class="line"><span>${esc(title)}</span>${icon(ic, 22)}</div><div class="value">${esc(value)}${badge}</div>${detail ? `<small>${esc(detail)}</small>` : ''}`, 'metric')).join('')}</div>`;
  const defaults = { template: s.template, effective: cfg.planning_quarter, preset: 'balanced' };
  const templates = {
    PAIN1_ATTRITION: 'PAIN-1 attrition',
    VERTEX_REDEPLOYMENT: 'Vertex redeployment',
    TERRITORY_REDISTRIBUTION: 'Territory redistribution',
    NEW_JOINER: 'New joiners',
    RESIGNATION: 'Resignation',
    TEMPORARY_VACANCY: 'Temporary vacancy',
    REDUCED_HEADCOUNT: 'Reduced headcount',
  };
  const teamLabel = (i) => `<span class="team-label">${teamIcon(i)}${teams[i]}</span>`;
  let downloads = {},
    tips = [],
    timer;
  function tip(title, rows = []) {
    const id =
      tips.push(
        `<b>${esc(title)}</b>${rows.map(([key, value, i]) => `<div>${i == null ? '' : dot(i)}${esc(key)}<strong>${esc(value)}</strong></div>`).join('')}`,
      ) - 1;
    return `data-tip="${id}" tabindex="0" aria-label="${esc([title, ...rows.map((x) => x.slice(0, 2).join(' '))].join(', '))}"`;
  }
  function csv(key) {
    const rows = downloads[key];
    if (!rows?.length) return notify('No matching rows to export.');
    const fields = Object.keys(rows[0]);
    function quote(v) {
      if (typeof v === 'string' && /^[=+@\-\t\r]/.test(v)) v = "'" + v;
      return '"' + String(v ?? '').replaceAll('"', '""') + '"';
    }
    const text = [fields, ...rows.map((r) => fields.map((f) => r[f]))]
      .map((row) => row.map(quote).join(','))
      .join('\r\n');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob(['\uFEFF', text], { type: 'text/csv;charset=utf-8' }));
    link.download = key + '.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  const download = (key, label = 'Export Data') => btn('csv', label, 'download', 'primary', key);
  function notify(text) {
    let el = root.querySelector('.toast');
    el.textContent = text;
    el.hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => (el.hidden = true), 4200);
  }
  function request(action, payload = {}) {
    if (s.wait) return;
    s.wait = Date.now();
    root.querySelector('.busy').hidden = false;
    root.querySelector('.busy span').textContent =
      action === 'simulate'
        ? 'Comparing plans with greedy and CP-SAT solvers…'
        : action === 'targets'
          ? 'Testing four quarters of targets…'
          : action === 'load_planning'
            ? 'Loading territory planning…'
            : 'Updating…';
    setStateValue('request', { action, ...payload, id: s.wait });
  }
  const logo = `<svg width="35" height="35" viewBox="0 0 36 36" aria-hidden="true"><g fill="currentColor">${[0, 90, 180, 270].map((a) => `<path transform="rotate(${a} 18 18)" d="M18 1Q26 9 23.5 12.5L18 17 12.5 12.5Q10 9 18 1"/>`).join('')}</g></svg>`;
  function sidebar() {
    return `<aside><button data-do="go" data-val="Dashboard" class="logo">${logo}PharmaSFE</button>
   <nav>${Object.entries(pages)
     .map(
       ([name, ic]) =>
         `<button data-do="go" data-val="${name}" ${s.page === name ? 'aria-current="page"' : ''}>${icon(ic, 20)}${name}</button>`,
     )
     .join('')}</nav>
   <div class="side-label">Demo field teams</div>
   <nav>${teams.map((t, i) => btn('team', t, icons[i], '', t)).join('')}</nav>
   <div class="aside-end">${s.page === company ? '' : `<div class="promo"><div>${icon('flask-conical', 16)}Synthetic demo</div><small>${d.territories.length} territories · ${k.active_reps} reps<br>${k.eligible_hcps} healthcare providers</small>${btn('go', 'Build scenario', 'plus', '', 'Scenario builder')}</div>`}
   ${btn('help', 'Planning guide', 'circle-help', 'plain')}</div></aside>`;
  }
  function top() {
    if (s.page === company)
      return `<div class="top"><span class="disclosure">${icon('book-open', 18)}Public financial results · FY22–FY26</span>
        <div class="actions">${round('theme', s.dark ? 'moon' : 'sun', 'Switch theme')}
        ${btn('go', 'Target setting', 'target', '', targets)}</div></div>`;
    return `<div class="top"><div class="finder">${search('global', 'Search')}<div class="suggest" hidden></div></div><div class="actions">
   ${round('theme', s.dark ? 'moon' : 'sun', 'Switch theme')}${round('alerts', 'bell', 'Planning alerts', 'alert')}${round('help', 'circle-help', 'Planning guide')}
   <span class="separator"></span><button data-do="profile" class="profile"><span class="avatar">${icon('user-round', 22)}</span><span>Territory Planner<small>Synthetic demo</small></span>${icon('chevron-down', 16)}</button></div></div>`;
  }
  function toolbar() {
    const page = s.page;
    let actions =
      page === 'Dashboard'
        ? select('period', Object.keys(periods), s.period, 'Reporting period', 'calendar-days') +
          download('sales_by_territory')
        : page === 'Analytics'
          ? btn('go', 'Planning settings', 'sliders-horizontal', '', 'Settings')
          : page === 'Scenario builder' && run
            ? btn('go', 'Last comparison', 'git-compare-arrows', '', 'Comparison')
            : page === 'Comparison' && run
              ? btn('go', 'View handovers', 'clipboard-check', 'primary', 'Handovers')
              : page === 'Data quality'
                ? btn('export', 'Export sfe_v1', 'download', 'primary')
                : '';
    if (page === company) {
      const options = quarters
        .slice()
        .reverse()
        .map((q) => [q.fiscal, q.fiscal + ' · ' + q.period]);
      actions =
        select('fiscal', options, s.fiscal, 'Fiscal quarter', 'calendar-days') +
        download('dr_reddys_quarterly_revenue', 'Export CSV');
    }
    if (page === targets) actions = download('target_analysis', 'Export CSV');
    return `<div class="heading">${round(s.page === 'Dashboard' ? 'find' : 'go', s.page === 'Dashboard' ? 'search' : 'arrow-left', s.page === 'Dashboard' ? 'Search' : 'Dashboard', 'mobile', 'Dashboard')}<h1>${page}</h1>${round('menu', 'menu', 'Navigation', 'mobile')}${actions ? `<div class="actions">${actions}</div>` : ''}</div>`;
  }
  // The public view never reads or changes the simulated assignments.
  const crore = (millions) => '₹' + num(millions / 10, 1) + ' cr';
  function growth(value, prior) {
    if (!prior) return '<small>—</small>';
    const change = 100 * (value / prior - 1);
    return `<span class="delta ${change < 0 ? 'down' : ''}">${change > 0 ? '+' : ''}${num(change, 1)}%</span>`;
  }

  function revenueChart(index) {
    const options = [
      ['global_generics', 'Global Generics'],
      ['consolidated', 'Consolidated'],
      ...markets,
    ];
    const first = Math.max(0, index - 7);
    const bars = quarters.slice(first, index + 1).map((q, i) => ({
      q,
      now: q.values[s.series],
      then: quarters[first + i - 4]?.values[s.series],
    }));
    const peak = Math.max(...bars.map(({ now, then }) => Math.max(now, then || 0))) / 10;
    const tick = Math.ceil(peak / 4 / 100) * 100;
    const grid = [0, 1, 2, 3, 4]
      .map(
        (i) =>
          `<div class="gridline" style="bottom:${i * 25}%"><small>${num(i * tick)}</small></div>`,
      )
      .join('');
    const column = (v, cl) => `<i class="${cl}" style="height:${(100 * v) / (40 * tick)}%"></i>`;
    const plot = bars
      .map(({ q, now, then }, i) => {
        const rows = [['Revenue', crore(now), 0]];
        if (then != null) rows.push(['Year earlier', crore(then)]);
        const [quarter, year] = q.fiscal.split(' ');
        return `<div class="bar" ${tip(q.fiscal + ' · ' + q.period, rows)}>
        <div class="stack" style="animation-delay:${20 * i}ms">${then == null ? '' : column(then, 'prior')}${column(now, 'current')}</div>
        <small>${esc(quarter)}<br>${esc(year)}</small></div>`;
      })
      .join('');
    return card(
      head('Quarterly revenue', select('series', options, s.series, 'Revenue series')) +
        `<div class="line earnings-key"><small>₹ crore</small><div class="legend">
        ${index >= 4 ? '<span><i class="dot prior"></i>Year earlier</span>' : ''}
        <span>${dot(0)}Reported</span></div></div>
        <div class="plot">${grid}<div class="bars">${plot}</div></div>`,
      'trend revenue-chart',
    );
  }

  function marketMix(current, prior) {
    const total = current.global_generics;
    const ranked = markets.slice().sort((a, b) => current[b] - current[a]);
    const ribbon = ranked
      .map((m) => `<i style="flex:${current[m]};color:${colors[markets.indexOf(m)]}"></i>`)
      .join('');
    const rows = ranked
      .map((m) => {
        const share = pct(current[m], total);
        return `<button data-do="market" data-val="${esc(m)}" aria-pressed="${s.series === m}"
         title="Show ${esc(m)} revenue trend"><span>${dot(markets.indexOf(m))}${esc(m)}</span>
         <span>${num(current[m] / 10, 1)}</span><span>${share}</span>${growth(current[m], prior?.[m])}</button>`;
      })
      .join('');
    return card(
      head('Global Generics by market', icon('chart-pie', 21)) +
        `<div class="ribbon">${ribbon}</div>
       <div class="market-list"><div><small>Market</small><small>₹ crore</small><small>Share</small><small>YoY</small></div>
       ${rows}</div>`,
      'market-mix',
    );
  }

  function earnings() {
    const index = quarters.findIndex((q) => q.fiscal === s.fiscal);
    const q = quarters[index],
      yearAgo = quarters[index - 4];
    const current = q.values,
      prior = yearAgo?.values;
    downloads.dr_reddys_quarterly_revenue = quarters.map((row) => ({
      fiscal_quarter: row.fiscal,
      quarter_start: row.start,
      unit: 'INR million',
      ...row.values,
      earnings_release: row.source,
    }));
    const boxes = [
      ['Consolidated revenue', 'consolidated', 'banknote'],
      ['Global Generics', 'global_generics', 'pill'],
      ['India revenue', 'India', 'map-pin'],
    ].map(([label, key, ic]) => [
      label,
      crore(current[key]),
      ic,
      prior ? `${crore(prior[key])} in ${yearAgo.fiscal}` : 'Prior year outside sample',
      prior ? growth(current[key], prior[key]) : '',
    ]);

    const largest = markets.reduce((a, b) => (current[a] > current[b] ? a : b));
    let story = `${largest} accounted for ${pct(current[largest], current.global_generics)} of Global Generics revenue in ${q.fiscal}.`;
    if (prior) {
      const diff = (m) => current[m] - prior[m];
      const sorted = markets.slice().sort((a, b) => diff(b) - diff(a));
      const movement = (m) =>
        `${m} revenue ${diff(m) >= 0 ? 'rose' : 'fell'} by ${crore(Math.abs(diff(m)))}`;
      story =
        diff(sorted[0]) > 0
          ? `${movement(sorted[0])} year over year, the largest gain across the four markets. ${movement(sorted.at(-1))} over the same period.`
          : `${movement(sorted.at(-1))} year over year, the largest decline across the four markets.`;
    }
    const link = (row) =>
      `<a href="${esc(row.source)}" target="_blank" rel="noopener noreferrer">${icon('book-open', 16)}${esc(row.release)} earnings release ${icon('arrow-right', 15)}</a>`;
    const sources = [...new Set([link(q), ...(yearAgo ? [link(yearAgo)] : [])])].join('');
    return (
      `<div class="earnings-context">${icon('book-open', 16)}Public results · ${esc(q.period)}</div>` +
      `<div class="earnings-kpis">${metrics(boxes)}</div>` +
      `<div class="pair earnings-pair">${revenueChart(index)}${marketMix(current, prior)}</div>` +
      card(
        `<div class="earnings-story"><div>${head('Market highlights', icon('trending-up', 20))}
        <p>${esc(story)}</p>
        <small>To assess field coverage, compare territory sales with provider reach, visit frequency and rep capacity. These figures cover whole markets.</small></div>
        <div>${head('Dr. Reddy’s Laboratories')}${sources}
        <small>Public disclosures · April–March fiscal year · CSV in ₹ million</small>
        ${q.difference ? '<small>Regional figures differ from the published subtotal by ₹0.1 crore.</small>' : ''}</div></div>`,
        'earnings-notes',
      )
    );
  }

  // Aggregate monthly sales and calls for the selected period.
  function dashboard() {
    const [from, to] = periods[s.period];
    const period = d.history.filter((r) => r.month_num >= from && r.month_num <= to);
    const current = period.filter((r) => r.year === 2024),
      prev = period.filter((r) => r.year === 2023);
    const total = sum(current, 'revenue');
    const boxes = [
      ['Total sales', 'revenue', 'banknote'],
      ['Units sold', 'units', 'pill'],
      ['Field calls', 'calls', 'phone-call'],
    ].map(([label, key, ic]) => {
      let val = sum(current, key),
        before = sum(prev, key),
        dif = before ? (val / before - 1) * 100 : null;
      return [
        label,
        key === 'revenue' ? usd(val) : num(val),
        ic,
        `vs. ${months[from - 1]} – ${months[to - 1]} 2023`,
        dif == null
          ? ''
          : `<span class="delta ${dif < 0 ? 'down' : ''}">${icon(dif < 0 ? 'arrow-down' : 'arrow-up', 14)}${dif >= 0 ? '+' : ''}${num(dif, 2)}%</span>`,
      ];
    });
    const step = s.interval === 'Monthly' ? 1 : 3;
    const bars = [];
    for (let m = from; m <= to; m += step) {
      let rows = current.filter((r) => r.month_num >= m && r.month_num < m + step);
      bars.push({
        label: step === 1 ? months[m - 1] : 'Q' + Math.ceil(m / 3),
        values: teams.map((t) =>
          sum(
            rows.filter((r) => r.team === t),
            'revenue',
          ),
        ),
      });
    }
    const trend = card(
      head(
        'Sales performance',
        select('interval', ['Monthly', 'Quarterly'], s.interval, 'Group sales', 'calendar-days'),
      ) +
        `<div class="detail"><div><small>Avg. ${step === 1 ? 'month' : 'quarter'}</small><b>${money(total / bars.length)}</b></div><div><small>Sales per unit</small><b>${usd(total / sum(current, 'units'))}</b></div>${legend(teams)}</div>` +
        stacked(bars),
      'trend',
    );
    const stats = d.territories
      .map((t) => {
        const a = current.filter((r) => r.territory_id === t.territory_id);
        return {
          territory: t.territory_id,
          region: t.region,
          state: t.legacy_source_state_code,
          sales: +sum(a, 'revenue').toFixed(2),
          units: sum(a, 'units'),
          calls: sum(a, 'calls'),
          period: s.period,
        };
      })
      .sort((a, b) => b.sales - a.sales);
    downloads.sales_by_territory = stats;
    const rows = stats.filter(
      (r) =>
        (!s.state || r.state === s.state) &&
        (s.segment === 'All' || r.region === s.segment) &&
        matches(r),
    );
    let lower = card(
      head('Top territories', search('term', 'Search')) +
        select('segment', ['All', ...unique(stats, 'region')], s.segment, 'Region filter') +
        tabs('segment', ['All', ...unique(stats, 'region')]) +
        (s.state ? btn('clearState', s.state, 'x', 'tiny') : '') +
        table(
          rows,
          [
            [
              'territory',
              'Territory',
              (v, r) =>
                `<span class="team-label"><span class="abbr">${esc(r.state)}</span>${esc(v)}</span>`,
            ],
            ['region', 'Region'],
            ['sales', 'Sales', usd],
          ],
          5,
        ),
      'ranking',
    );
    return (
      btn('go', 'Dr. Reddy’s · Public results', 'briefcase-medical', 'earnings-shortcut', company) +
      metrics(boxes) +
      `<div class="pair mainrow">${trend}${share(current)}</div><div class="pair">${lower}${mapCard(stats)}</div>`
    );
  }
  function stacked(bars) {
    const totals = bars.map((b) => b.values.reduce((a, x) => a + x, 0));
    const range = Math.max(1, ...totals) * 1.04;
    const unit = range > 1e6 ? 2e5 : 5e4,
      tick = Math.ceil(range / 4 / unit) * unit,
      max = tick * 4;
    return `<div class="plot">${[0, 1, 2, 3, 4].map((i) => `<div class="gridline" style="bottom:${i * 25}%"><small>${i === 0 ? '0' : i * tick >= 1e6 ? num((i * tick) / 1e6, 1) + 'M' : (i * tick) / 1e3 + 'k'}</small></div>`).join('')}
   <div class="bars">${bars
     .map(
       (b, j) =>
         `<div class="bar" ${tip(
           b.label + ' 2024',
           teams.map((t, i) => [t, usd(b.values[i]), i]),
         )}><div class="stack" style="height:${(totals[j] / max) * 100}%;animation-delay:${j * 22}ms">${b.values.map((v, i) => `<i style="background:${colors[i]};flex:${v}"></i>`).join('')}</div><small>${b.label}</small></div>`,
     )
     .join('')}</div></div>`;
  }
  function share(current) {
    const vals = teams.map((t) =>
        sum(
          current.filter((r) => r.team === t),
          s.measure,
        ),
      ),
      total = vals.reduce((sum, v) => sum + v, 0);
    const shades = ['#7e4cf3', '#d9c7ff', '#b89afa'];
    return card(
      head(
        names[s.measure] + ' by team',
        round('measure', 'ellipsis-vertical', 'Choose team metric', 'bare'),
      ) +
        `<div class="shares">${teams.map((t, i) => `<div><small>${dot(i, shades)}${t}</small><b>${num((vals[i] / total) * 100, 2)}%</b></div>`).join('')}</div>
   <div class="ribbon">${vals.map((v, i) => `<i style="flex:${v};color:${shades[i]}"></i>`).join('')}</div>
   <div class="team-rows"><small>Team</small><small>Reps</small><small>${s.measure === 'revenue' ? 'Revenue' : names[s.measure]}</small>
   ${teams.map((t, i) => `<button class="plain" data-do="team" data-val="${t}">${teamLabel(i)}</button><span>${d.reps.filter((r) => r.team_id === t && r.is_active).length}</span><span>${s.measure === 'revenue' ? usd(vals[i]) : num(vals[i])}</span>`).join('')}</div>`,
      'team-share',
    );
  }
  function mapCard(stats) {
    const totals = {};
    stats.forEach((r) => (totals[r.state] = (totals[r.state] || 0) + r.sales));
    const shades = [colors[0], colors[1], '#d5c3ff'];
    const paths = d.states
      .map(([code, name, path]) => {
        let v = totals[code],
          color = !v ? 'var(--faint)' : shades[v >= 400000 ? 0 : v >= 200000 ? 1 : 2];
        return `<path d="${path}" fill="${color}" ${
          v
            ? `data-do="state" data-val="${code}" ${tip(name, [
                ['Sales', usd(v)],
                ['Territories', stats.filter((r) => r.state === code).length],
              ])}`
            : ''
        } class="${s.state === code ? 'chosen' : ''}"/>`;
      })
      .join('');
    return card(
      `<div class="line"><h2>Sales by state <small>(${Object.keys(totals).length})</small></h2>${round('mapHelp', 'circle-help', 'About the state map', 'bare')}</div>
   <div class="map"><svg viewBox="-60 8 1025 605" style="width:${s.zoom * 100}%" aria-label="Sales by source state">${paths}</svg></div>
   <div class="line">${legend(['$400k+', '$200k–400k', 'Under $200k'], shades)}<div class="actions">${round('minus', 'minus', 'Zoom out')}${round('plus', 'plus', 'Zoom in')}</div></div>`,
      'mapcard',
    );
  }

  function targetWorkspace() {
    const report = d.target_report;
    const { options: rules, models, comparison } = report;
    const sections = [
      'Diagnostics',
      'PTP distribution',
      'Boom–bust',
      'Fairness',
      'Simulator',
      'Model comparison',
    ];
    const view = s.targetView;
    const periods = models[s.method];
    const q = periods.find((x) => x.period === s.quarter);
    const { rows, tests, groups, actual, budget } = q;
    const valid = rows.filter((r) => r.ptp != null);
    const attained = valid.filter((r) => r.ptp >= 100).length;
    const percent = (n) => (n == null ? '—' : num(n, 1) + '%');
    const exact = (n) => '$' + num(n, 2);
    const average = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
    const territory = ['territory', 'Territory'];
    const goal = ['goal', 'Target', exact];
    const result = ['ptp', 'PTP', percent];
    const choose = (name, items, val, title) => select(name, items, val, title);
    const comparing = view === 'Model comparison';
    const controls = `<div class="target-tools">
      <div class="target-context">${icon('flask-conical', 16)} <span>Synthetic targets · USD · ${rows.length} of ${report.total} territories on roster</span>${round('csv', 'download', 'Export CSV', 'mobile', 'target_analysis')}</div>
      <div class="target-selects">
        ${choose('targetTeam', report.teams, rules.team, 'Target team')}
        ${choose('brand', report.brands, rules.brand, 'Brand')}
        ${
          comparing
            ? '<b>All methods · Q1–Q4 2024</b>'
            : choose(
                'quarter',
                periods.map((p) => p.period),
                s.quarter,
                'Target quarter',
              ) + choose('method', Object.keys(models), s.method, 'Allocation method')
        }
      </div>
      <div class="target-views">${sections.map((x) => `<button data-do="targetView" data-val="${x}" aria-pressed="${view === x}">${x}</button>`).join('')}</div>
      ${choose('targetView', sections, view, 'Analysis section')}
    </div>`;
    const context = {
      team: rules.team,
      brand: rules.brand,
      growth_pct: rules.growth,
      floor_pct: rules.floor,
      cap_pct: rules.cap,
      history_weight_pct: rules.weight,
    };
    downloads.target_analysis = comparing
      ? comparison.map((r) => ({ ...context, period: '2024', ...r }))
      : rows.map((r) => ({ ...context, quarter: q.period, method: s.method, ...r }));
    function bars(items, max, format, threshold = null) {
      return `<div class="target-bars">${items
        .map(
          ([name, n]) => `<div>
        <span>${esc(name)}</span><div class="target-track"><i style="width:${n == null ? 0 : Math.min(100, (100 * n) / max)}%;background:${threshold != null && n >= threshold ? colors[1] : colors[0]}"></i>
        ${threshold == null ? '' : `<em style="left:${(100 * threshold) / max}%"></em>`}</div>
        <b>${n == null ? '—' : format(n)}</b></div>`,
        )
        .join('')}</div>`;
    }
    const regions = () =>
      card(
        head('Average PTP by region') +
          bars(
            groups.map((g) => [g.region + ' (' + g.n + ')', g.mean]),
            Math.max(120, ...groups.map((g) => g.mean)),
            percent,
            100,
          ) +
          '<small>Line at 100% of target · territory counts in brackets</small>',
      );
    const pair = (a, b) => '<div class="pair">' + a + b + '</div>';
    const methodNote = {
      Current:
        'Current simulates the existing approach. Each territory receives its share of sales over the previous four quarters.',
      'Fair Share': `Fair Share blends ${rules.weight}% historical sales share with ${100 - rules.weight}% market potential share.`,
      'Fair Share + market share':
        'Half Fair Share and half untapped opportunity, estimated as potential × (1 − estimated market share).',
      'Fair Share + KPIs':
        'Half Fair Share and half an opportunity score based on potential × target doctors × (1 − competition).',
      'Linear trend':
        'A straight line fitted to the previous four quarterly sales estimates the next quarter. Negative forecasts are set to zero before allocation.',
    };
    const explainer = `<details><summary>How targets are calculated</summary>
      ${Object.values(methodNote).map(info).join('')}
      ${info('Each quarter uses the previous four quarters only. The quarterly budget equals average quarterly sales plus the growth assumption. Limits apply to that same average, with bounds rounded outward to cents. Targets are redistributed until the budget balances.')}
      ${info('The synthetic rep roster defines eligible territories. No transactions in a complete quarter count as zero sales. A territory with no prior sales needs a manual target. Zero targets have no PTP and are excluded from PTP tests.')}
      ${info('Market share is a proxy. We scale the brand’s demo market share (average for all brands) by sales share divided by potential share, capped at 100%. Each team and brand selection is a separate allocation exercise. No internal company data is used.')}
    </details>`;
    function diagnostics() {
      const high = Math.max(...periods.flatMap((p) => [p.actual, p.budget]), 1);
      const chart = periods
        .map(
          (p) => `<div>
        <div class="target-columns">${[p.actual, p.budget]
          .map(
            (v, i) =>
              `<i style="height:${(100 * v) / high}%;background:${i ? 'var(--track)' : 'var(--purple)'}" ${tip(p.period, [[i ? 'Target' : 'Sales', exact(v), i]])}></i>`,
          )
          .join('')}</div>
        <b>${p.period.slice(0, 2)}</b><small>${p.budget ? rate(p.actual / p.budget) : '—'}</small></div>`,
        )
        .join('');
      return (
        metrics([
          ['Sales', money(actual), 'banknote', q.period],
          ['Target', money(budget), 'target', rules.growth + '% budget growth'],
          [
            'Performance to plan',
            budget ? rate(actual / budget) : '—',
            'activity',
            attained + ' of ' + valid.length + ' at or above target',
          ],
        ]) +
        pair(
          card(
            head('2024 sales vs. target') +
              `<div class="target-legend">${legend(['Sales', 'Target'], [colors[0], 'var(--track)'])}</div>
        <div class="target-chart">${chart}</div>`,
          ),
          regions(),
        ) +
        card(
          head('Target diagnostics') +
            info(
              'Performance to plan (PTP) = sales ÷ target × 100. The overall PTP uses totals. Regional bars give each territory equal weight.',
            ) +
            table(
              rows,
              [
                territory,
                ['region', 'Region'],
                ['base', 'Prior average', exact],
                ['sales', 'Sales', exact],
                goal,
                result,
              ],
              8,
            ),
        )
      );
    }
    function distribution() {
      const a = valid.map((r) => r.ptp).sort((x, y) => x - y);
      const quantile = (p) => {
        if (!a.length) return null;
        const pos = p * (a.length - 1),
          i = Math.floor(pos);
        return a[i] + (a[Math.ceil(pos)] - a[i]) * (pos - i);
      };
      const mean = average(a);
      const sd = a.length ? Math.sqrt(average(a.map((v) => (v - mean) ** 2))) : null;
      const bins = [0, 70, 80, 90, 100, 110, 120, 130];
      const counts = bins.map(
        (start, i) => a.filter((n) => n >= start && n < (bins[i + 1] ?? Infinity)).length,
      );
      const names = ['<70', '70–80', '80–90', '90–100', '100–110', '110–120', '120–130', '130+'];
      return (
        metrics([
          ['Mean PTP', percent(mean), 'activity', 'Equal territory weights'],
          ['Median PTP', percent(quantile(0.5)), 'target', 'Middle territory'],
          [
            'Standard deviation',
            sd == null ? '—' : short(sd) + ' pp',
            'chart-column-big',
            'Percentage points',
          ],
        ]) +
        card(
          head(
            'PTP distribution',
            `<small>${a.length} valid · ${rows.length - a.length} excluded</small>`,
          ) +
            `<div class="target-chart histogram">${counts
              .map(
                (n, i) => `<div>
        <div class="target-columns"><i style="height:${(100 * n) / Math.max(...counts, 1)}%;background:${i < 4 ? 'var(--track)' : 'var(--purple)'}"><strong>${n}</strong></i></div>
        <small>${esc(names[i])}%</small></div>`,
              )
              .join('')}</div>` +
            info(
              'Each bar counts territories. Ranges include the lower endpoint and exclude the upper endpoint. Dark bars meet or exceed plan.',
            ),
        ) +
        card(
          head('Middle 50% of territories') +
            info(
              `The 25th percentile is ${percent(quantile(0.25))} and the 75th is ${percent(quantile(0.75))}. ${attained} of ${a.length} territories met plan.`,
            ),
        )
      );
    }
    function boomBust() {
      const moves = rows.filter((r) => r.change.includes('→'));
      const down = moves.filter((r) => r.change.startsWith('Boom')).length;
      const count = rows.filter((r) => r.prior != null && r.ptp != null).length;
      const trend = periods
        .slice(1)
        .map((p) => [p.period, p.rows.filter((r) => r.change.includes('→')).length]);
      return (
        metrics([
          ['Boom → bust', num(down), 'arrow-down', '≥110% to ≤90%'],
          ['Bust → boom', num(moves.length - down), 'arrow-up', '≤90% to ≥110%'],
          ['Comparable pairs', num(count), 'git-compare-arrows', 'Consecutive quarters'],
        ]) +
        card(
          head('Reversals by ending quarter') +
            bars(trend, Math.max(1, ...trend.map((t) => t[1])), num),
        ) +
        card(
          head('Boom–bust analysis') +
            info(
              !count
                ? 'No comparable prior PTP. Select Q2, Q3 or Q4 for a consecutive-quarter comparison.'
                : 'Review these swings for changes in demand, supply or target setting. A reversal alone does not explain its cause.',
            ) +
            (moves.length
              ? table(moves, [
                  territory,
                  ['region', 'Region'],
                  ['prior', 'Previous PTP', percent],
                  result,
                  ['change', 'Reversal'],
                ])
              : count
                ? info('No reversals at these thresholds.')
                : ''),
        )
      );
    }
    function fairness() {
      const tested = tests.filter((t) => t.r2 != null);
      const flags = tested.filter((t) => t.r2 >= 0.3);
      downloads.target_analysis = tests.map((t) => ({
        ...context,
        quarter: q.period,
        method: s.method,
        ...t,
      }));
      return (
        pair(
          card(
            head('Fairness testing', `<small>${flags.length} of ${tested.length} flagged</small>`) +
              bars(
                tests.map((t) => [t.factor, t.r2]),
                1,
                cv,
                0.3,
              ) +
              '<small>Orange marks R² ≥ 0.30 · indicative review threshold</small>',
          ),
          regions(),
        ) +
        card(
          head('What predicts target achievement?') +
            info(
              flags.length
                ? 'Review ' +
                    flags.map((t) => t.factor.toLowerCase()).join(', ') +
                    '. Inspect the relationship before adjusting targets.'
                : 'No available test reaches the review threshold. Weak associations alone cannot establish fairness.',
            ) +
            table(tests, [
              ['factor', 'Factor'],
              ['n', 'Sample'],
              ['r', 'Pearson r', cv],
              ['r2', 'R²', cv],
              ['slope', 'Slope', (v) => num(v, 6)],
              ['p', 'p-value', (v) => (v < 0.001 ? '&lt;0.001' : cv(v))],
            ]) +
            info(
              'Separate linear regressions explain PTP using one factor at a time. Prior growth compares the last two quarters with the two before them. Regional R² measures differences between group means. Small groups can inflate it.',
            ) +
            info(
              'Slopes use PTP percentage points per dollar, index point or percentage point. P-values are exploratory and unadjusted. Dashes indicate missing variation, insufficient data or an inapplicable test.',
            ),
        )
      );
    }
    function simulator() {
      const shifted = rows
        .map((r) => ({ ...r, delta: r.goal - r.current }))
        .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
      const moved = sum(
        shifted.filter((r) => r.delta > 0),
        'delta',
      );
      return (
        card(
          head('Target simulator', btn('resetRules', 'Reset', 'rotate-ccw', 'plain')) +
            info(
              'Change the allocation method above to try an alternative. All five methods share one budget. Limits are relative to the prior four-quarter average.',
            ) +
            `<form id="targetRules">
        ${field('Budget growth (%)', number('growth', rules.growth, -50, 100))}
        ${field('Floor (%)', number('floor', rules.floor, -50, 100))}
        ${field('Cap (%)', number('cap', rules.cap, -50, 100))}
        ${field('History weight (%)', number('weight', rules.weight, 0, 100))}
        <button type="submit" class="primary">${icon('play', 16)}Run simulation</button></form>` +
            info(methodNote[s.method] + ' History weight applies only to Fair Share methods.'),
        ) +
        metrics([
          ['Budget', money(budget), 'banknote', q.period],
          ['Reallocated', money(moved), 'git-compare-arrows', 'vs. current allocation'],
          [
            'At limits',
            num(rows.filter((r) => ['Floor', 'Cap'].includes(r.bound)).length),
            'lock-keyhole',
            'Territories at floor or cap',
          ],
        ]) +
        card(
          head('Proposed targets') +
            table(
              shifted,
              [
                territory,
                ['current', 'Current', exact],
                goal,
                ['delta', 'Change', (v) => (v < 0 ? '−' : '+') + exact(Math.abs(v))],
                ['bound', 'Limit'],
                result,
              ],
              8,
            ),
        )
      );
    }
    function compareModels() {
      const best = comparison[0];
      return (
        card(
          head('Model comparison') +
            info(
              'Four rolling back-tests per method. Each quarter uses the previous four quarters to allocate a budget before comparing targets with observed sales.',
            ) +
            table(comparison, [
              ['method', 'Method'],
              ['wape', 'Error (WAPE)', rate],
              ['bias', 'Mean peak R²', cv],
              ['shift', 'Disruption', rate],
              ['score', 'Score', cv],
            ]) +
            info(
              'Lower is better. WAPE divides total absolute target error by total sales. Disruption divides absolute changes from current targets by total budget. The bias screen averages the highest available R² in each quarter.',
            ),
        ) +
        card(
          head('Suggested method') +
            (best.score == null
              ? info('Insufficient data for ranking.')
              : `<h3>${esc(best.method)} · ${esc(rules.team)} · ${esc(rules.brand)}</h3>` +
                info(
                  `Lowest combined score with ${rate(best.wape)} error, ${cv(best.bias)} mean peak R² and ${rate(best.shift)} disruption. Validate on fresh periods before adoption.`,
                ) +
                btn('useMethod', 'Inspect targets', 'arrow-right', 'primary', best.method)) +
            info(
              'Illustrative score = 45% error + 40% mean peak R² + 15% disruption. Select another team or brand to compare its results.',
            ),
        ) +
        `<details><summary>Regional comparison</summary>${info('Each region is scored on its part of the same allocation. These exploratory rankings use the five numeric factors and require at least five valid territories per quarter. A dash means there is no reliable ranking.')}${table(
          report.regional.map((r) => (r.score == null ? { region: r.region, n: r.n } : r)),
          [
            ['region', 'Region'],
            ['n', 'Territories'],
            ['method', 'Lowest score'],
            ['wape', 'Error', rate],
            ['bias', 'Mean peak R²', cv],
            ['shift', 'Disruption', rate],
          ],
        )}</details>`
      );
    }
    return (
      controls +
      [diagnostics, distribution, boomBust, fairness, simulator, compareModels][
        sections.indexOf(view)
      ]() +
      explainer
    );
  }

  function matches(row) {
    return Object.values(row).some((v) =>
      String(v ?? '')
        .toLowerCase()
        .includes(s.term.trim().toLowerCase()),
    );
  }
  function table(rows, cols, limit = 10) {
    let sorted = [...rows];
    if (s.sort && cols.some((c) => c[0] === s.sort))
      sorted.sort((a, b) => {
        const x = a[s.sort],
          y = b[s.sort];
        return (
          (s.desc ? -1 : 1) *
          (typeof x === 'number'
            ? x - y
            : String(x).localeCompare(String(y), undefined, { numeric: true }))
        );
      });
    const start = Math.min(s.offset, Math.max(0, Math.floor((rows.length - 1) / limit) * limit));
    return `<div class="scroll"><table><thead><tr>${cols.map(([key, label]) => `<th><button class="plain" data-do="sort" data-val="${esc(key)}">${esc(label)}${s.sort === key ? icon(s.desc ? 'arrow-down' : 'arrow-up', 13) : ''}</button></th>`).join('')}</tr></thead>
   <tbody>${sorted
     .slice(start, start + limit)
     .map(
       (r) =>
         `<tr>${cols.map(([key, , fn]) => `<td>${r[key] == null ? '—' : fn ? fn(r[key], r) : esc(r[key])}</td>`).join('')}</tr>`,
     )
     .join('')}</tbody></table></div>
   ${
     rows.length === 0
       ? info('No matching records. Try a different search or filter.')
       : rows.length <= limit
         ? ''
         : `<div class="paging">${start + 1}–${Math.min(start + limit, rows.length)} of ${rows.length}
   <button aria-label="Previous page" data-do="offset" data-val="${start - limit}" ${start === 0 ? 'disabled' : ''}>${icon('chevron-left', 15)}</button><button aria-label="Next page" data-do="offset" data-val="${start + limit}" ${start + limit >= rows.length ? 'disabled' : ''}>${icon('chevron-right', 15)}</button></div>`
   }`;
  }
  const short = (v) => num(v, 1),
    rate = (v) => num(v * 100, 1) + '%',
    cv = (v) => num(v, 3);
  const repCols = [
    ['rep_id', 'Rep'],
    ['team_id', 'Team'],
    ['territory_id', 'Territory'],
    ['assigned_hcps', 'HCPs'],
    ['planned_workload_hours', 'Workload (h)', short],
    ['available_field_hours', 'Capacity (h)', short],
    ['utilization', 'Utilization', rate],
    ['load_status', 'Status'],
    ['potential_index', 'Potential index', short],
    ['workload_index', 'Workload index', short],
  ];
  const terrCols = [
    ['territory_id', 'Territory'],
    ['region', 'Region'],
    ['active_reps', 'Reps'],
    ['hcp_count', 'HCPs'],
    ['r4_hcp_count', 'R4'],
    ['rep_planned_workload_hours', 'Workload (h)', short],
    ['capacity_hours', 'Capacity (h)', short],
    ['utilization', 'Utilization', rate],
    ['observed_sales_2024_usd', '2024 sales', usd],
  ];
  function progress(label, v, max, caption, ic = '') {
    return `<div class="progress">${ic}<div><div class="line"><span>${esc(label)}</span><span>${esc(caption)}</span></div><div class="track"><i style="width:${max ? (v / max) * 100 : 0}%"></i></div></div></div>`;
  }
  function gauge(values) {
    const total = values.reduce((a, v) => a + v, 0);
    let offset = 0;
    const paths = values
      .map((v, i) => {
        const size = total ? (100 * v) / total : 0,
          start = offset;
        offset += size;
        return size > 0
          ? `<path d="M10 90 A80 80 0 0 1 170 90" fill="none" stroke="${colors[i]}" stroke-width="12" stroke-linecap="round" pathLength="100" stroke-dasharray="${Math.max(0.01, size - 6)} 110" stroke-dashoffset="-${start + 3}"/>`
          : '';
      })
      .join('');
    return card(
      head('Team mix', icon('users', 22)) +
        `<div class="gauge"><div><svg viewBox="0 0 180 100">${paths}</svg><div><small>Reps</small><b>${total}</b></div></div><div>${teams.map((t, i) => `<div>${dot(i)}<strong>${pct(values[i], total)}</strong> ${t}</div>`).join('')}</div></div>`,
    );
  }
  function summary(text) {
    return `<details><summary>Planning summary</summary>${text
      .split('\n')
      .map((t) => `<p>${esc(t.replaceAll('*', '').replace(/^- /, ''))}</p>`)
      .join('')}</details>`;
  }
  function analytics() {
    const isTerr = s.view === 'Territories';
    const reps = d.reps.filter((r) => s.region === 'All regions' || r.region === s.region);
    const rows = (isTerr ? d.territories : reps).filter(
      (r) =>
        (s.region === 'All regions' || r.region === s.region) &&
        (isTerr || s.team === 'All teams' || s.team === r.team_id),
    );
    const selected = rows.filter(matches);
    const key = isTerr ? 'baseline_territory_metrics' : 'baseline_rep_metrics';
    downloads[key] = selected;
    let hours = sum(rows, isTerr ? 'rep_planned_workload_hours' : 'planned_workload_hours');
    let filters =
      field('View', select('view', ['Representatives', 'Territories'], s.view, 'View')) +
      field(
        'Region',
        select('region', ['All regions', ...unique(d.territories, 'region')], s.region, 'Region'),
      ) +
      (isTerr
        ? ''
        : field('Field team', select('team', ['All teams', ...teams], s.team, 'Field team'))) +
      btn('reset', 'Reset', '', 'outline');
    let mix = teams.map((t) => reps.filter((r) => r.team_id === t));
    return (
      `<div class="analytics">${card(head('Workload', icon('clock-3', 21)) + `<div class="amount"><div><small>Planned hours</small><b>${short(hours)}</b></div><div><small>Service</small>${short(sum(rows, isTerr ? 'service_hours' : 'service_hours_qtr'))} h<small>Est. travel</small>${short(sum(rows, isTerr ? 'estimated_travel_hours' : 'estimated_travel_hours_qtr'))} h</div></div>`)}
    ${gauge(mix.map((g) => g.length))}${card(
      head('Team utilization', icon('activity', 21)) +
        mix
          .map((g, i) => {
            let a = sum(g, 'planned_workload_hours'),
              b = sum(g, 'available_field_hours');
            return progress(teams[i], a, b, pct(a, b), teamIcon(i));
          })
          .join(''),
    )}</div>` +
      card(filters, 'filters') +
      card(
        head(
          'Baseline by ' + (isTerr ? 'territory' : 'rep'),
          `<div class="actions">${search()}${download(key)}</div>`,
        ) +
          info(
            'Q1 2025 · Team mix and utilization reflect the selected region. Workload follows the table filters.',
          ) +
          table(selected, isTerr ? terrCols : repCols),
        'data',
      ) +
      summary(d.summary)
    );
  }
  function points(rows, x, y, xmax, ymax, title) {
    const pos = (v, max) => Math.max(0, Math.min(100, (100 * v) / max));
    const list = rows.filter((r) => r[x] != null && r[y] != null);
    const axis = x === 'workload_index';
    return card(
      head(title) +
        `<div class="scatter">${axis ? `<i style="left:${pos(100, xmax)}%"></i><i style="bottom:${pos(100, ymax)}%"></i>` : ''}
   ${list
     .map(
       (r) =>
         `<span style="left:${pos(r[x], xmax)}%;bottom:${pos(r[y], ymax)}%;background:${colors[[...teams, 'Vertex'].indexOf(r.team_id)] || '#888'}" ${tip(
           (r.hcp_id || r.rep_id) + ' · ' + r.team_id,
           axis
             ? [
                 ['Workload index', short(r[x])],
                 ['Potential index', short(r[y])],
                 ['Utilization', rate(r.utilization)],
                 ['Status', r.load_status],
               ]
             : [
                 ['Owner', r.rep_id || 'Baseline'],
                 ['Tier', r.r_tier],
                 ['Position', short(r[x]) + ', ' + short(r[y])],
               ],
         )}></span>`,
     )
     .join('')}
   <small>${axis ? 'Potential index' : 'Y (km)'} ↑ ${ymax}</small><small>0</small><small>${axis ? 'Workload index' : 'X (km)'} → ${xmax}</small></div>` +
        legend([...teams, ...(rows.some((r) => r.team_id === 'Vertex') ? ['Vertex'] : [])]),
    );
  }
  function performance() {
    const rows = d.reps.filter((r) => s.team === 'All teams' || r.team_id === s.team);
    const bins = Array.from(
      {
        length: Math.max(6, 1 + Math.floor(Math.max(...rows.map((r) => r.utilization || 0)) * 20)),
      },
      (_, j) => rows.filter((r) => r.utilization != null && Math.floor(r.utilization * 20) === j),
    );
    const max = Math.max(1, ...bins.map((b) => b.length));
    return (
      metrics([
        ['Active reps', k.active_reps, 'users', k.zero_capacity_reps + ' with no capacity'],
        [
          'Workload CV',
          cv(k.workload_cv),
          'activity',
          'P90–P10 gap of ' + short(k.workload_p90_p10_gap) + ' hours',
        ],
        [
          'Underloaded reps',
          k.underloaded_reps,
          'chart-column-big',
          k.overloaded_reps + ' overloaded reps',
        ],
      ]) +
      head('Team performance', select('team', ['All teams', ...teams], s.team, 'Field team')) +
      `<div class="pair">${points(rows, 'workload_index', 'potential_index', Math.ceil(Math.max(110, ...rows.map((r) => r.workload_index)) / 50) * 50, Math.ceil(Math.max(110, ...rows.map((r) => r.potential_index)) / 50) * 50, 'Workload vs. potential')}
   ${card(
     head('Rep utilization') +
       `<div class="hist">${bins
         .map(
           (b, j) =>
             `<div ${tip(
               'Utilization ' + j * 5 + '–' + (j + 1) * 5 + '%',
               teams.map((t, i) => [t, b.filter((r) => r.team_id === t).length, i]),
             )}><b>${b.length}</b><div class="stack" style="height:${(b.length / max) * 78}%">${teams.map((t, i) => `<i style="flex:${b.filter((r) => r.team_id === t).length};background:${colors[i]}"></i>`).join('')}</div><small>${j * 5}%</small></div>`,
         )
         .join('')}</div>` +
       legend(teams),
   )}</div>` +
      info(
        `Q1 2025 · Dashed lines show a peer index of 100. Utilization is planned hours divided by available hours. Current thresholds are ${rate(cfg.underload_utilization_threshold)} and ${rate(cfg.overload_utilization_threshold)}.`,
      ) +
      repTable(rows)
    );
  }
  function repTable(rows) {
    downloads.representatives = rows.filter(matches);
    return card(
      head(
        'Representatives',
        `<div class="actions">${search()}${download('representatives')}</div>`,
      ) + table(downloads.representatives, repCols),
      'data',
    );
  }
  function continuity() {
    const tiers = ['R4', 'R3', 'R2', 'R1'];
    const rows = d.hcps.filter((r) => (s.tier === 'All' || r.r_tier === s.tier) && matches(r));
    const groups = tiers.map((t) => d.hcps.filter((r) => r.r_tier === t));
    const total = sum(d.hcps, 'planned_service_hours_qtr');
    downloads.providers = rows;
    return (
      metrics([
        [
          'HCP coverage',
          short(k.hcp_coverage_pct) + '%',
          'users',
          k.assigned_hcps + ' assigned providers',
        ],
        ['R4 providers', groups[0].length, 'target', 'Highest opportunity tier'],
        [
          'Locked providers',
          d.hcps.filter((r) => r.is_locked).length,
          'lock-keyhole',
          'Protected during optimization',
        ],
      ]) +
      card(
        head('Service hours by tier') +
          groups
            .map((g, i) =>
              progress(
                tiers[i] +
                  ' · ' +
                  g.length +
                  ' HCPs · ' +
                  sum(g, 'planned_visits_qtr') +
                  ' visits · ' +
                  sum(g, 'is_locked') +
                  ' locked',
                sum(g, 'planned_service_hours_qtr'),
                total,
                short(sum(g, 'planned_service_hours_qtr')) + ' h',
              ),
            )
            .join('') +
          info(
            'Tiers stay fixed across scenarios. R4 contains the top 20% by opportunity score, followed by R3 (30%), R2 (30%) and R1 (20%). R4 disruption counts an owner change or loss of coverage even if the original owner returns.',
          ),
      ) +
      card(
        head(
          'Healthcare providers',
          `<div class="actions">${search()}${download('providers')}</div>`,
        ) +
          tabs('tier', ['All', ...tiers]) +
          table(rows, [
            ['hcp_id', 'HCP'],
            ['specialty', 'Specialty'],
            ['team_id', 'Team'],
            ['territory_id', 'Territory'],
            ['r_tier', 'Tier'],
            ['opportunity_score', 'Opportunity', short],
            ['planned_visits_qtr', 'Visits'],
            ['planned_service_hours_qtr', 'Hours', short],
            ['is_locked', 'Locked', (v) => (v ? 'Yes' : 'No')],
          ]),
        'data',
      )
    );
  }

  function builder() {
    const form = { ...defaults, ...s.draft, template: s.template };
    const descriptions = {
      PAIN1_ATTRITION:
        'Remove the three PAIN-1 reps with the most assigned providers and redistribute their accounts.',
      VERTEX_REDEPLOYMENT:
        'Move selected numbers of reps and eligible providers from both OTC teams to Vertex.',
      NEW_JOINER: 'Add reps to the selected team with reduced capacity while they ramp up.',
      TEMPORARY_VACANCY:
        'Cover the selected reps until their return date, when their original assignments resume.',
      REDUCED_HEADCOUNT: 'Remove the selected positions and redistribute their accounts.',
      RESIGNATION: 'Vacate the selected reps and find new owners for their providers.',
      TERRITORY_REDISTRIBUTION:
        'Move six providers from the largest territory by HCP count to its nearest neighbor.',
    };
    let extra = '';
    if (s.template === 'NEW_JOINER')
      extra =
        field('Team', select('team', teams, form.team, 'Team')) +
        field('New joiners', number('count', form.count ?? 2, 1, 10)) +
        field('Initial ramp factor', number('ramp', form.ramp ?? 0.5, 0.1, 1, 0.05));
    if (s.template === 'VERTEX_REDEPLOYMENT')
      extra = ['OTC-1', 'OTC GEN']
        .map(
          (name, i) =>
            field('Reps from ' + name, number('rep' + (i + 1), form['rep' + (i + 1)] ?? 4, 1, 10)) +
            field('HCPs from ' + name, number('hcp' + (i + 1), form['hcp' + (i + 1)] ?? 25, 5, 60)),
        )
        .join('');
    if (['RESIGNATION', 'REDUCED_HEADCOUNT', 'TEMPORARY_VACANCY'].includes(s.template))
      extra = `<fieldset><legend>Affected representatives</legend>${[...d.reps]
        .sort((a, b) => a.rep_id.localeCompare(b.rep_id))
        .map(
          (r) =>
            `<label><input type="checkbox" name="reps" value="${esc(r.rep_id)}" ${(form.reps || []).includes(r.rep_id) ? 'checked' : ''}>${esc(r.rep_id + ' · ' + r.team_id)}</label>`,
        )
        .join('')}</fieldset>`;
    if (s.template === 'TEMPORARY_VACANCY')
      extra =
        field('Return date', input('end_date', form.end_date || '', 'type="date" required')) +
        extra;
    return (
      card(
        head('Staffing and territory changes', icon('layers', 22)) +
          `<form id="simulate">
   <div class="fields">${field('Scenario', select('template', Object.entries(templates), s.template, 'Scenario'))}${field('Effective date', input('effective', form.effective, 'type="date" min="2024-01-01" required'))}</div>
   ${info(descriptions[s.template])}${extra ? `<div class="fields">${extra}</div>` : ''}
   <div class="fields">${field(
     'Optimization priority',
     select(
       'preset',
       [
         ['balanced', 'Balanced'],
         ['low_disruption', 'Low disruption'],
         ['workload_first', 'Workload first'],
       ],
       form.preset,
       'Priority',
     ),
   )}
   <label class="check"><input type="checkbox" name="fallback" ${form.fallback ? 'checked' : ''}>Allow minimum unserved demand if full coverage is infeasible</label></div>
   <div class="line"><small>Greedy and OR-Tools CP-SAT · ${cfg.solver_time_limit_seconds}s per team · ${rate(cfg.max_utilization_limit)} utilization limit</small><button class="primary">${icon('play', 16)}Run scenario</button></div></form>`,
      ) +
      card(
        head('Current baseline') +
          info(
            'Changes run on a separate copy of the synthetic dataset. Each new run replaces the last comparison in this session.',
          ) +
          summary(d.summary),
      )
    );
  }
  const runLabel = () =>
    templates[run.inputs.template] +
    ' · ' +
    run.inputs.effective +
    ' · ' +
    run.inputs.preset.replaceAll('_', ' ');
  const jsonBlock = (label, obj) =>
    `<details><summary>${esc(label)}</summary><pre>${esc(JSON.stringify(obj, null, 2))}</pre></details>`;
  function empty(message) {
    return card(
      `<div class="empty">${icon('layers', 34)}<h2>Run a scenario first</h2>${info(message)}${btn('go', 'Build scenario', 'plus', 'primary', 'Scenario builder')}</div>`,
    );
  }
  function compare() {
    if (!run) return empty('Compare workload, travel, coverage and R4 disruption across plans.');
    if (!run.verified)
      return card(
        head('Plan withheld') +
          info('No handovers were released. Check the solver details and revise the scenario.') +
          jsonBlock('Verification', run.report.independent_verification) +
          jsonBlock('Solver report', run.report),
      );
    const scenarios = run.comparison.map((a, i) => ({
      plan: ['Baseline', 'After change', 'Greedy · ' + run.greedyReport.overall_status, 'CP-SAT'][
        i
      ],
      ...a,
      disruption: a.r4_disruption.r4_disruption_rate_pct,
    }));
    const cols = [
      ['plan', 'Plan'],
      ['active_reps', 'Active reps'],
      ['workload_cv', 'Workload CV', cv],
      ['workload_p90_p10_gap', 'P90–P10 (h)', short],
      ['overloaded_reps', 'Overloaded'],
      ['underloaded_reps', 'Underloaded'],
      ['unassigned_hcps', 'Unassigned'],
      ['total_estimated_travel_hours', 'Travel (h)', short],
      ['disruption', 'R4 disruption', (v) => short(v) + '%'],
    ];
    downloads.comparison = scenarios.map((r) =>
      Object.fromEntries(cols.map(([key, label]) => [label, r[key]])),
    );
    const owners = new Map(run.owners.map((a) => [a.hcp_id, a]));
    const after = d.hcps.map((r) => ({ ...r, ...owners.get(r.hcp_id) }));
    const ranges = ['x_km', 'y_km'].map(
      (c) => Math.ceil(Math.max(...d.hcps.map((r) => r[c])) / 50) * 50,
    );
    return (
      card(
        head(templates[run.inputs.template], download('comparison')) +
          info(runLabel() + ' · Solver status ' + run.report.overall_status) +
          table(scenarios, cols),
        'data',
      ) +
      summary(run.summary) +
      `<div class="pair">${points(d.hcps, 'x_km', 'y_km', ...ranges, 'Baseline grid') + points(after, 'x_km', 'y_km', ...ranges, 'CP-SAT grid')}</div>` +
      info(
        'Fictional coordinates in kilometers. Colors indicate the assigned team. Hover over a point for details.',
      ) +
      jsonBlock('Independent verification', run.report.independent_verification) +
      jsonBlock('Scenario details and reconciliation', run.info) +
      jsonBlock('CP-SAT solver report', run.report) +
      jsonBlock('Greedy solver report', run.greedyReport)
    );
  }
  function handovers() {
    if (run && !run.verified)
      return card(
        head('Handovers withheld') +
          info('The plan failed verification. Review the comparison before retrying.'),
      );
    const rows = run?.handovers || [];
    const hits = d.hits ?? d.sop;
    downloads.handover_checklist = rows;
    return (
      (!run
        ? empty('A scenario generates a checklist for each affected R4 provider.')
        : metrics([
            ['Impacted R4 pairs', rows.length, 'users'],
            [
              'Absent outgoing reps',
              new Set(rows.filter((r) => !r.outgoing_available).map((r) => r.previous_owner_id))
                .size,
              'user-round',
            ],
            ['Overdue', sum(rows, 'overdue_flag'), 'clock-3'],
          ]) +
          card(
            head('R4 checklist', rows.length ? download('handover_checklist') : '') +
              info(runLabel()) +
              (rows.length
                ? table(rows, [
                    ['hcp_id', 'HCP'],
                    ['team_id', 'Team'],
                    ['previous_owner_id', 'Outgoing'],
                    ['new_owner_id', 'Incoming'],
                    ['acknowledgment_due_date', 'Acknowledge by'],
                    ['next_visit_due_date', 'Visit by'],
                    ['closure_due_date', 'Close by'],
                    ['handover_status', 'Status'],
                    ['escalation_level', 'Escalation'],
                  ])
                : info('No R4 handovers in this plan.')),
            'data',
          )) +
      card(
        head('Handover procedure') +
          `<form id="sop"><div class="line">${input('query', d.query ?? 'absent outgoing rep escalation', 'type="search" aria-label="Search procedures"')}<button class="primary">${icon('search', 16)}Search</button></div></form>` +
          (hits.length
            ? hits
                .map(
                  (h) =>
                    `<details><summary>${esc(h.section)}</summary><p>${esc(h.excerpt)}</p><small>${esc(h.citation)}</small></details>`,
                )
                .join('')
            : info('No matching sections. Try “handover” or “escalation”.')),
      )
    );
  }
  function quality() {
    let recon = d.reconciliation,
      p = d.preview;
    return (
      metrics([
        [
          'Sales reconciliation',
          recon.reconciled ? 'Passed' : 'Check totals',
          'shield-check',
          '2023–2024 sales',
        ],
        [
          'Raw sales',
          usd(recon.raw_total_usd),
          'banknote',
          'Fact sales ' + usd(recon.fact_sales_total_usd),
        ],
        ['Overlapping owners', d.overlaps, 'users', 'Baseline primary assignments'],
      ]) +
      card(
        head('Validate a file', icon('file-spreadsheet', 22)) +
          info(
            'Preview CSV or XLSX files without changing the baseline. Use demo or sample market IDs, or validate a territories file first to set a custom directory for this session.',
          ) +
          `<form id="upload"><div class="fields">${field('Target schema', select('schema', ['territories', 'reps', 'hcps', 'territory_period'], p?.table_type, 'Schema'))}${field('Local file', '<input name="file" type="file" accept=".csv,.xlsx" required>')}</div><button class="primary">${icon('upload', 16)}Preview file</button></form>` +
          (p
            ? `<h3>${esc(p.name)} · ${p.rows} rows · ${esc(p.table_type)}</h3>${jsonBlock('Column matches and suggestions', { exact: p.exact_matches, aliases: p.alias_matches, suggestions: p.fuzzy_suggestions, unmapped: p.unmapped_source_cols, missing: p.missing_required })}
    <form id="validate">${p.fuzzy_suggestions.length ? '<label class="check"><input type="checkbox" name="confirm">Accept the suggested fuzzy matches</label>' : ''}<button class="primary">Validate rows</button></form>${p.summary ? info(`${p.summary.accepted_rows} accepted · ${p.summary.rejected_rows} rejected`) + info([...p.errors, ...p.warnings].join(' ')) + (p.rejected.length ? jsonBlock('Rejected rows', p.rejected) : '') : ''}`
            : ''),
      ) +
      jsonBlock('Table grains', d.grains) +
      card(
        head('Data dictionary', search()) +
          table(d.dictionary.filter(matches), [
            ['table', 'Table'],
            ['field', 'Field'],
            ['provenance', 'Provenance'],
            ['description', 'Description'],
          ]),
        'data',
      )
    );
  }
  function settings() {
    return (
      card(
        head('Planning controls', icon('sliders-horizontal', 22)) +
          info(
            'Saving settings refreshes the baseline and clears the last scenario. Thresholds are ratios, so 1.0 represents 100%.',
          ) +
          `<form id="settings"><div class="fields">${[
            ['Random seed', 'seed', 1, 9999, 1],
            ['Solver limit per team (seconds)', 'solver_time_limit_seconds', 1, 20, 1],
            ['Underload threshold', 'underload_utilization_threshold', 0.3, 0.9, 0.05],
            ['Overload threshold', 'overload_utilization_threshold', 0.8, 1.5, 0.05],
            ['Maximum utilization', 'max_utilization_limit', 0.9, 1.6, 0.05],
          ]
            .map(([label, key, ...range]) => field(label, number(key, cfg[key], ...range)))
            .join(
              '',
            )}</div><button class="primary">${icon('check', 16)}Save settings</button></form>`,
      ) +
      card(
        head('Dataset') +
          info(
            `Synthetic portfolio demo · Q1 2025 planning · ${d.territories.length} territories · ${k.active_reps} reps · ${k.eligible_hcps} providers. All business rules, team assignments and coordinates are illustrative. The 2021–2024 sfe_v1 backtest series is separate from the 2023–2024 sales and call records.`,
          ) +
          btn('export', 'Export baseline to sfe_v1', 'download'),
      )
    );
  }
  function dialog(title, body) {
    const modal = root.querySelector('dialog');
    modal.innerHTML = head(title, round('close', 'x', 'Close', 'bare')) + body;
    if (!modal.open) modal.showModal();
  }
  function suggestions(text) {
    const q = text.trim().toLowerCase();
    let list = Object.keys(pages)
      .filter((x) => x.toLowerCase().includes(q))
      .map((x) => btn('go', x, pages[x], 'plain', x));
    if (q) {
      for (let [rows, key, page] of [
        [d.territories, 'territory_id', 'Analytics'],
        [d.reps, 'rep_id', 'Performance'],
        [d.hcps, 'hcp_id', 'HCP continuity'],
      ]) {
        list.push(
          ...rows
            .filter((r) =>
              [r[key], r.region, r.specialty, r.team_id].some((v) => v?.toLowerCase().includes(q)),
            )
            .slice(0, 4)
            .map((r) =>
              btn(
                'findRow',
                r[key] + ' · ' + (r.specialty || r.team_id || r.region),
                pages[page],
                'plain',
                page + '|' + r[key],
              ),
            ),
        );
      }
    }
    const container = root.querySelector('dialog[open] .suggest') || root.querySelector('.suggest');
    container.innerHTML =
      list.join('') || info('No matches. Search by page, territory, rep or HCP.');
    container.hidden = false;
  }
  function render() {
    tips = [];
    downloads = {};
    const content = {
      Dashboard: dashboard,
      [company]: earnings,
      [targets]: targetWorkspace,
      Analytics: analytics,
      Performance: performance,
      'HCP continuity': continuity,
      'Scenario builder': builder,
      Comparison: compare,
      Handovers: handovers,
      'Data quality': quality,
      Settings: settings,
    };
    root.className = s.dark ? 'dark' : '';
    root.innerHTML = `<div class="shell">${sidebar()}<div class="workspace">${top()}<main>${toolbar()}${content[s.page]()}</main></div></div>
    <div class="tooltip" hidden></div><div role="status" class="toast" hidden></div><dialog></dialog>
    <div class="busy" role="status" hidden><div><i></i><span>Updating…</span></div></div>`;
  }
  const el = (q) => root.querySelector(q);
  function refresh(scroll = false) {
    const top = el('main').scrollTop,
      side = el('aside').scrollTop;
    render();
    el('main').scrollTop = scroll ? 0 : top;
    el('aside').scrollTop = side;
  }
  function go(page, extra = {}) {
    const needsReport = page === targets && !d.target_report;
    if (needsReport || (page !== company && !d.kpis)) {
      if (s.wait) return;
      el('dialog').close();
      s.destination = { page, ...extra };
      return request(needsReport ? 'targets' : 'load_planning');
    }
    Object.assign(s, blank, { page }, extra);
    refresh(true);
  }
  function formValues(form) {
    let fd = new FormData(form),
      fields = Object.fromEntries(fd);
    if (form.id === 'simulate') {
      fields.reps = fd.getAll('reps');
      fields.fallback = fd.has('fallback');
    }
    return fields;
  }
  root.onsubmit = (e) => {
    e.preventDefault();
    const form = e.target,
      fields = formValues(form);
    if (form.id === 'targetRules') {
      if (+fields.floor > +fields.growth || +fields.growth > +fields.cap)
        return notify('Budget growth must fall between the floor and cap.');
      return request('targets', { options: { ...d.target_report.options, ...fields } });
    }
    if (form.id === 'upload') {
      const reader = new FileReader();
      reader.onload = () =>
        request('upload', {
          name: fields.file.name,
          schema: fields.schema,
          file: reader.result.split(',')[1],
        });
      reader.onerror = () => notify('Unable to read this file.');
      reader.readAsDataURL(fields.file);
    } else if (form.id === 'simulate') {
      s.draft = fields;
      request('simulate', { inputs: fields });
    } else request(form.id, form.id === 'validate' ? { confirm: !!fields.confirm } : fields);
  };
  root.onchange = (e) => {
    const { name, value, form } = e.target;
    if (form && name !== 'template') return;
    if (name === 'brand' || name === 'targetTeam') {
      const key = name === 'targetTeam' ? 'team' : 'brand';
      return request('targets', { options: { ...d.target_report.options, [key]: value } });
    }
    if (['quarter', 'method', 'targetView'].includes(name)) {
      if (name === 'targetView' && value === 'Simulator' && s.method === 'Current')
        s.method = 'Fair Share';
      s[name] = value;
      s.offset = 0;
      s.sort = '';
      return refresh(true);
    }
    if (
      ![
        'segment',
        'region',
        'team',
        'view',
        'period',
        'template',
        'interval',
        'fiscal',
        'series',
      ].includes(name)
    )
      return;
    if (name === 'segment') s.state = '';
    if (name === 'template') {
      const { effective, preset, fallback } = formValues(form);
      s.draft = { effective, preset, fallback };
    }
    s[name] = value;
    s.offset = 0;
    if (name === 'view') s.team = 'All teams';
    refresh();
  };
  root.oninput = (e) => {
    if (e.target.name === 'global') suggestions(e.target.value);
    if (e.target.name === 'term') {
      const pos = e.target.selectionStart;
      s.term = e.target.value;
      s.offset = 0;
      refresh();
      const box = el('[name=term]');
      box.focus({ preventScroll: true });
      box.setSelectionRange(pos, pos);
    }
  };
  root.onkeydown = (e) => {
    if (e.key === 'Escape') {
      el('.suggest')?.setAttribute('hidden', '');
      el('.tooltip').hidden = true;
    }
    if (e.key === 'Enter' && e.target.name === 'global') {
      e.preventDefault();
      el('.suggest:not([hidden]) button')?.click();
    }
    if (e.key === 'Enter' && e.target.matches('path[data-do]'))
      e.target.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  };
  root.onclick = (e) => {
    const target = e.target.closest('[data-do]');
    if (!e.target.closest('.finder')) el('.suggest')?.setAttribute('hidden', '');
    if (e.target.name === 'global') suggestions(e.target.value);
    if (!target) return;
    const { do: act, val } = target.dataset;
    const [key, value] = val.split('|');
    switch (act) {
      case 'menu':
        return dialog(
          'Navigation',
          `<nav>${Object.entries(pages)
            .map(([n, i]) => btn('go', n, i, 'plain', n))
            .join(
              '',
            )}${btn('theme', 'Switch theme', 'sun', 'plain') + btn('help', 'Planning guide', 'circle-help', 'plain')}</nav>`,
        );
      case 'go':
        return go(val);
      case 'market':
        s.series = s.series === val ? 'global_generics' : val;
        refresh();
        el('.revenue-chart').scrollIntoView({ block: 'nearest' });
        return;
      case 'team':
        return go('Analytics', { team: val });
      case 'close':
        return el('dialog').close();
      case 'find':
        dialog('Search', search('global') + '<div class="suggest"></div>');
        el('dialog input').focus();
        return suggestions('');
      case 'findRow':
        return go(key, {
          term: value,
          view: key === 'Analytics' ? 'Territories' : 'Representatives',
        });
      case 'reset':
        return go(s.page);
      case 'state':
        s.state = s.state === val ? '' : val;
        s.segment = 'All';
        s.term = '';
        s.offset = 0;
        break;
      case 'clearState':
        s.state = '';
        s.offset = 0;
        break;
      case 'plus':
        s.zoom = Math.min(3, s.zoom + 0.5);
        break;
      case 'minus':
        s.zoom = Math.max(1, s.zoom - 0.5);
        break;
      case 'theme':
        s.dark = !s.dark;
        root.classList.toggle('dark', s.dark);
        if (el('dialog').open) el('dialog').close();
        if (el('.top [data-do=theme]'))
          el('.top [data-do=theme]').innerHTML = icon(s.dark ? 'moon' : 'sun');
        return;
      case 'tab':
        s[key] = value;
        s.state = '';
        s.offset = 0;
        break;
      case 'targetView':
        if (val === 'Simulator' && s.method === 'Current') s.method = 'Fair Share';
        Object.assign(s, { targetView: val, offset: 0, sort: '' });
        return refresh(true);
      case 'useMethod':
        Object.assign(s, { method: val, targetView: 'Diagnostics', offset: 0, sort: '' });
        return refresh(true);
      case 'resetRules':
        return request('targets', {
          options: { team: d.target_report.options.team, brand: d.target_report.options.brand },
        });
      case 'sort':
        s.desc = s.sort === val ? !s.desc : false;
        s.sort = val;
        s.offset = 0;
        break;
      case 'offset':
        s.offset = Number(val);
        break;
      case 'csv':
        return csv(val);
      case 'export':
        return request('export');
      case 'measure':
        return dialog(
          'Team metric',
          Object.entries(names)
            .map(([id, n]) =>
              btn('choose', n, s.measure === id ? 'check' : 'chart-pie', 'plain', id),
            )
            .join(''),
        );
      case 'choose':
        s.measure = val;
        break;
      case 'mapHelp':
        return dialog(
          'Sales by state',
          info(
            'Synthetic sales by legacy source state. Unshaded states have no activity. Select a colored state to filter the territory table. The optimizer uses separate fictional coordinates.',
          ),
        );
      case 'alerts':
        return dialog(
          'Planning alerts',
          info(
            `${k.underloaded_reps} reps below ${rate(cfg.underload_utilization_threshold)} utilization · ${k.overloaded_reps} overloaded · ${k.unassigned_hcps} unassigned providers.`,
          ) + btn('go', 'Review performance', 'activity', 'primary', 'Performance'),
        );
      case 'profile':
        return dialog(
          'Territory Planner',
          info(`Synthetic demo · Q1 2025 · Seed ${cfg.seed}`) +
            btn('go', 'Planning settings', 'settings', 'plain', 'Settings') +
            btn('go', 'Data quality', 'database', 'plain', 'Data quality'),
        );
      case 'help':
        return dialog(
          'Planning guide',
          info(
            'Dashboard compares 2024 sales and calls with the same months in 2023. Field teams reflect the baseline assignment of each rep.',
          ) +
            info(
              'Analytics and Performance show Q1 2025 capacity. HCP continuity tracks healthcare providers by opportunity tier.',
            ) +
            info(
              'Run a scenario to compare plans and review the R4 handover checklist. Results stay in this browser session. Staffing scenarios use synthetic data. The Dr. Reddy’s page uses published revenue only.',
            ) +
            btn('go', 'Build scenario', 'layers', 'primary', 'Scenario builder'),
        );
      default:
        return;
    }
    refresh();
  };
  function showTip(target, x, y) {
    const box = el('.tooltip');
    if (!target) {
      box.hidden = true;
      return;
    }
    box.innerHTML = tips[target.dataset.tip];
    box.hidden = false;
    box.style.left = Math.max(6, Math.min(x + 14, innerWidth - box.offsetWidth - 10)) + 'px';
    box.style.top = Math.max(6, Math.min(y + 12, innerHeight - box.offsetHeight - 10)) + 'px';
  }
  root.onpointermove = (e) => showTip(e.target.closest('[data-tip]'), e.clientX, e.clientY);
  root.onpointerleave = () => showTip();
  root.onfocusin = (e) => {
    const t = e.target.closest('[data-tip]');
    if (t) {
      const r = t.getBoundingClientRect();
      showTip(t, r.left, r.top);
    } else showTip();
  };
  root.onfocusout = () => showTip();
  root.onwheel = () => showTip();
  const response = result && result.id !== s.lastReply;
  if (response) {
    s.lastReply = result.id;
    s.wait = 0;
    if (result.action === 'load_planning' || result.action === 'targets') {
      if (!result.error && d.kpis && s.destination) Object.assign(s, blank, s.destination);
      if (result.action === 'targets') s.offset = 0;
      delete s.destination;
    } else if (!result.error && result.action === 'simulate')
      Object.assign(s, blank, { page: 'Comparison' });
    else if (result.action === 'settings') s.page = 'Settings';
    else if (['upload', 'validate'].includes(result.action)) s.page = 'Data quality';
    else if (result.action === 'sop') s.page = 'Handovers';
  }
  render();
  if (response && (result.error || result.message)) notify(result.error || result.message);
}
