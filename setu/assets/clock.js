/* Setu — 1961 <-> 2025 Transition & Statutory Clock Explorer
 * Privacy invariant: 100% browser-local. Reads only same-origin rows.json;
 * zero bytes uploaded, zero analytics, zero server storage.
 */
(() => {
  'use strict';

  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'
  }[c]));

  // --- Exact UTC calendar helpers (avoid local-timezone off-by-one shifts) ---
  const parseISO = (str) => {
    if (!str || !/^\d{4}-\d{2}-\d{2}$/.test(str)) return null;
    const [y, m, d] = str.split('-').map(Number);
    const dt = new Date(Date.UTC(y, m - 1, d));
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return null;
    return dt;
  };

  const todayUTC = () => {
    const now = new Date();
    return new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
  };

  const fmtDate = (dt) => {
    if (!dt) return '—';
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    return `${String(dt.getUTCDate()).padStart(2, '0')} ${months[dt.getUTCMonth()]} ${dt.getUTCFullYear()}`;
  };

  const fmtISO = (dt) => {
    if (!dt) return '';
    return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, '0')}-${String(dt.getUTCDate()).padStart(2, '0')}`;
  };

  const daysInMonthUTC = (y, m0) => new Date(Date.UTC(y, m0 + 1, 0)).getUTCDate();

  const endOfMonthUTC = (dt) => new Date(Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth() + 1, 0));

  const endOfFYForDate = (dt) => {
    // Indian FY runs 1 April to 31 March.
    const y = dt.getUTCMonth() >= 3 ? dt.getUTCFullYear() + 1 : dt.getUTCFullYear();
    return new Date(Date.UTC(y, 2, 31));
  };

  const addDaysUTC = (dt, days) => new Date(dt.getTime() + days * 86400000);

  const addMonthsEndUTC = (dt, months) => {
    // Used when anchor is end-of-month (e.g. 31 March + 3 months -> 30 June, or 2 months from end of month).
    const totalM = dt.getUTCFullYear() * 12 + dt.getUTCMonth() + months;
    const y = Math.floor(totalM / 12);
    const m0 = totalM % 12;
    return new Date(Date.UTC(y, m0, daysInMonthUTC(y, m0)));
  };

  const addYearsExactUTC = (dt, years) => {
    const y = dt.getUTCFullYear() + years;
    const m0 = dt.getUTCMonth();
    const d = Math.min(dt.getUTCDate(), daysInMonthUTC(y, m0));
    return new Date(Date.UTC(y, m0, d));
  };

  const diffDays = (a, b) => Math.round((a.getTime() - b.getTime()) / 86400000);

  const statusChip = (deadline, refDate) => {
    if (!deadline || !refDate) return '';
    const d = diffDays(deadline, refDate);
    if (d < 0) return `<span class="chip terra">Past by ${Math.abs(d).toLocaleString()} days vs check date</span>`;
    if (d === 0) return `<span class="chip ochre">Due on check date</span>`;
    if (d <= 30) return `<span class="chip ochre">${d} days remaining vs check date</span>`;
    return `<span class="chip teal">${d.toLocaleString()} days remaining vs check date</span>`;
  };

  // --- State & DOM refs ---
  let ROWS = [];
  let lookupAct = '1961';

  const CHAPTER_ANCHORS = {
    reassessment: new Set(['147', '147A', '148', '148A', '149', '150', '151', '151A', '152', '153']),
    tds: new Set([
      '192', '192A', '193', '194', '194A', '194B', '194BA', '194BB', '194C', '194D', '194DA', '194E',
      '194EE', '194F', '194G', '194H', '194-I', '194-IA', '194-IB', '194-IC', '194J', '194K', '194LA',
      '194LB', '194LBA', '194LBB', '194LBC', '194LC', '194LD', '194M', '194N', '194-O', '194P', '194Q',
      '194R', '194S', '194T', '195', '195A', '196', '196A', '196B', '196C', '196D', '197', '197A',
      '198', '199', '200', '200A', '201', '202', '203', '203A', '203AA', '204', '205', '206AA', '206AB',
      '206C', '206CA', '206CB', '206CC', '206CCA'
    ]),
    'capital-gains': new Set([
      '45', '45A', '46', '46A', '47', '47A', '48', '49', '50', '50A', '50AA', '50B', '50C', '50CA',
      '50D', '51', '54', '54B', '54D', '54E', '54EA', '54EB', '54EC', '54ED', '54EE', '54F', '54G',
      '54GA', '54GB', '54H', '55', '55A'
    ])
  };

  const SECTION_TO_CLOCK = {
    '147': 'reassessment', '147A': 'reassessment', '148': 'reassessment', '148A': 'reassessment',
    '149': 'reassessment', '151': 'reassessment', '153': 'reassessment',
    '279': 'reassessment', '280': 'reassessment', '281': 'reassessment', '282': 'reassessment',
    '284': 'reassessment', '286': 'reassessment',
    '143': 'regular_assessment', '144': 'regular_assessment', '270': 'regular_assessment', '271': 'regular_assessment',
    '154': 'rectification', '287': 'rectification',
    '246A': 'cita_appeal', '249': 'cita_appeal', '357': 'cita_appeal', '358': 'cita_appeal',
    '253': 'itat_appeal', '362': 'itat_appeal',
    '260A': 'hc_appeal', '365': 'hc_appeal',
    '263': 'revision', '264': 'revision', '377': 'revision', '378': 'revision'
  };

  const LABEL_MAP = {
    same: ['teal', 'Identical text'],
    same_wording: ['teal', 'Same wording (xrefs/years aside)'],
    minor: ['teal', 'Minor changes'],
    reworded: ['ochre', 'Reworded'],
    rewritten: ['ochre', 'Rewritten'],
    moved_part: ['indigo', 'Kept inside a larger provision'],
    partial: ['ochre', 'Partly kept'],
    little_kept: ['ochre', 'Little wording kept; draft agrees'],
    shared_only: ['muted', 'Shared wording only'],
    not_found: ['terra', 'No counterpart found'],
    omitted: ['muted', 'Omitted in 1961 Act']
  };

  const chapterLinkFor1961 = (s61) => {
    for (const [slug, set] of Object.entries(CHAPTER_ANCHORS)) {
      if (set.has(s61)) {
        const names = { reassessment: 'Reassessment', tds: 'TDS and TCS', 'capital-gains': 'Capital gains' };
        return `<a href="${slug}.html#s${encodeURIComponent(s61)}">Open word-by-word diff in ${names[slug]} →</a>`;
      }
    }
    return `<a href="index.html">View in full concordance →</a>`;
  };

  // --- Section lookup (reads local rows.json) ---
  function renderLookup() {
    const qRaw = (document.getElementById('sec-q').value || '').trim();
    const q = qRaw.toLowerCase();
    const out = document.getElementById('sec-out');
    if (!ROWS.length) {
      out.innerHTML = '<p class="meta">Loading Setu concordance data (rows.json)…</p>';
      return;
    }
    if (!q) {
      out.innerHTML = '<p class="meta">Type a section number or heading keyword above, or click a quick-pick chip.</p>';
      return;
    }

    let matches;
    if (lookupAct === '1961') {
      const exact = ROWS.filter((r) => r[0].toLowerCase() === q);
      matches = exact.length ? exact : ROWS.filter((r) => (r[0] + ' ' + r[1]).toLowerCase().includes(q)).slice(0, 8);
    } else {
      const exact = ROWS.filter((r) => r[2].toLowerCase() === q || r[11].toLowerCase() === q || (r[4] || []).some((x) => x.toLowerCase() === q));
      matches = exact.length ? exact : ROWS.filter((r) => (r[2] + ' ' + r[3] + ' ' + r[11] + ' ' + (r[4] || []).join(' ')).toLowerCase().includes(q)).slice(0, 8);
    }

    if (!matches.length) {
      out.innerHTML = `<p class="meta">No match for <span class="mono">${esc(qRaw)}</span> in the ${esc(lookupAct)} Act table. Try another section number or switch Acts.</p>`;
      return;
    }

    const cards = matches.map((r) => {
      const [s61, h61, s25, h25, also, lab, kept, draft, , sc, hc, closest, seeSec] = r;
      const [tone, labText] = LABEL_MAP[lab] || ['muted', lab];
      const targetHtml = s25
        ? `<strong class="mono">2025 s.${esc(s25)}</strong> — ${esc(h25)}${seeSec ? ` <span class="meta">(with s.${esc(seeSec)})</span>` : ''}`
        : (closest
          ? `<span class="meta">No direct counterpart shown · closest wording: <span class="mono">s.${esc(closest)}</span> (weak)</span>`
          : `<span class="meta">No counterpart found in the 2025 Act</span>`);
      const clockId = SECTION_TO_CLOCK[s61] || SECTION_TO_CLOCK[s25];
      const jumpBtn = clockId
        ? `<button type="button" class="mini-btn" data-jump-clock="${esc(clockId)}">Load statutory clock →</button>`
        : '';
      return `<div class="lookup-hit">
        <div class="lookup-head">
          <div><strong class="mono">1961 s.${esc(s61)}</strong> — ${esc(h61)}</div>
          <span class="chip ${tone}">${esc(labText)}</span>
        </div>
        <div style="margin:6px 0">${targetHtml}</div>
        <div class="meta">
          ${lab !== 'omitted' ? `Text found: <span class="mono">${kept}%</span> · ` : ''}
          CBDT draft: <span class="mono">${esc(draft || '—')}</span> ·
          Rulings: <span class="mono">${sc} SC / ${hc} HC</span>
          ${also && also.length ? ` · Also in: <span class="mono">${esc(also.join(', '))}</span>` : ''}
        </div>
        <div class="lookup-actions">${chapterLinkFor1961(s61)} ${jumpBtn}</div>
      </div>`;
    }).join('');

    out.innerHTML = cards;
    out.querySelectorAll('[data-jump-clock]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const sel = document.getElementById('clock-type');
        sel.value = btn.dataset.jumpClock;
        syncClockInputs();
        renderClock();
        document.getElementById('clock-panel').scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    });
  }

  // --- Statutory Transition & Limitation Clock ---
  function syncClockInputs() {
    const kind = document.getElementById('clock-type').value;
    const fyWrap = document.getElementById('wrap-fy');
    const threshWrap = document.getElementById('wrap-threshold');
    const dateWrap = document.getElementById('wrap-event-date');
    const dateLabel = document.getElementById('lbl-event-date');
    const dateHint = document.getElementById('hint-event-date');

    fyWrap.style.display = (kind === 'reassessment' || kind === 'regular_assessment') ? '' : '';
    threshWrap.style.display = (kind === 'reassessment') ? '' : 'none';

    const dateCfg = {
      reassessment: {
        show: true,
        label: 'Date notice u/s 148 / s.280 was served (optional, for completion limit)',
        hint: 'Leave blank if checking only the outer notice-issue window; enter a service date to compute the 12-month order completion limit.'
      },
      regular_assessment: {
        show: false,
        label: 'Event date',
        hint: ''
      },
      cita_appeal: {
        show: true,
        label: 'Date of service of notice of demand / assessment or penalty order',
        hint: 'CIT(A) / JCIT(A) limitation runs 30 days from service (1961 s.249(2) ↔ 2025 s.358(3)).'
      },
      itat_appeal: {
        show: true,
        label: 'Date order appealed against was communicated to assessee / PCIT',
        hint: 'ITAT limitation runs 2 months from the end of the month of communication (1961 s.253(3) ↔ 2025 s.362(3)).'
      },
      hc_appeal: {
        show: true,
        label: 'Date ITAT order was received by assessee / PCIT',
        hint: 'High Court limitation runs 120 days from receipt of ITAT order (1961 s.260A(2)(a) ↔ 2025 s.365(2)(a)).'
      },
      rectification: {
        show: true,
        label: 'Date original order / intimation was passed (and optional application receipt)',
        hint: 'Outer rectification window runs 4 years from the end of the financial year in which the order was passed.'
      },
      revision: {
        show: true,
        label: 'Date of order sought to be revised (or communicated, for s.264 / s.378)',
        hint: 'PCIT/CIT revision u/s 263/377: 2 years from end of FY of order. Assessee revision u/s 264/378: 1 year from communication.'
      }
    }[kind];

    dateWrap.style.display = dateCfg.show ? '' : 'none';
    dateLabel.textContent = dateCfg.label;
    dateHint.textContent = dateCfg.hint;
  }

  function renderClock() {
    const fyStart = Number(document.getElementById('fy-select').value); // e.g., 2025 means FY 2025-26 / AY 2026-27
    const kind = document.getElementById('clock-type').value;
    const over50L = document.getElementById('threshold-50l').value === 'gte50';
    const eventDate = parseISO(document.getElementById('event-date').value);
    const checkDate = parseISO(document.getElementById('check-date').value) || todayUTC();

    const is2025Act = fyStart >= 2026;
    const fyLabel = `${fyStart}-${String(fyStart + 1).slice(-2)}`;
    const ayLabel = `${fyStart + 1}-${String(fyStart + 2).slice(-2)}`;
    const tyEnd = new Date(Date.UTC(fyStart + 1, 2, 31));
    const ayEnd = new Date(Date.UTC(fyStart + 2, 2, 31));

    // Step 1: Transition gate
    const actBanner = document.getElementById('act-banner');
    if (is2025Act) {
      actBanner.className = 'callout';
      actBanner.style.borderColor = 'var(--teal)';
      actBanner.innerHTML = `<strong>Governing statute: Income-tax Act, 2025</strong> (Tax Year <span class="mono">${esc(fyLabel)}</span>, beginning on or after 1 April 2026). ` +
        `Under <strong>2025 Act s.3(1)</strong>, the 12-month financial year is the <em>tax year</em> (ending <span class="mono">${fmtDate(tyEnd)}</span>); the separate "assessment year" concept is abolished.`;
    } else {
      actBanner.className = 'callout indigo';
      actBanner.style.borderColor = 'var(--indigo)';
      actBanner.innerHTML = `<strong>Governing statute: Income-tax Act, 1961</strong> (FY <span class="mono">${esc(fyLabel)}</span> / AY <span class="mono">${esc(ayLabel)}</span>, beginning before 1 April 2026). ` +
        `Under the savings clause in <strong>2025 Act s.536(2)(c)–(e)</strong>, the 1961 Act continues to govern pending proceedings and any notices, reassessments, rectifications, penalties, revisions, or appeals initiated on or after 1 April 2026 for years beginning before 1 April 2026.`;
    }

    const steps = [];
    const results = [];
    const caveats = [
      'Simplified general statutory clock — verify against the official enacted text, Finance Act amendments for older years, and CBDT notifications. Not legal advice.',
      'Exclusions of time (court stays/injunctions, Transfer Pricing Officer references, valuation references, special audit, exchange-of-information requests) are NOT added here: see 1961 s.153 Explanation 1 and 2025 s.286(3).'
    ];

    // Step 1 entry
    steps.push({
      title: 'Step 1 — Applicable Act & Savings Clause',
      cite: is2025Act ? '2025 Act s.3(1), s.536(1)' : '2025 Act s.536(2)(c)–(e)',
      text: is2025Act
        ? `Tax Year ${fyLabel} starts on 1 April ${fyStart} (on/after 1 April 2026), so the Income-tax Act, 2025 applies.`
        : `FY ${fyLabel} (AY ${ayLabel}) starts before 1 April 2026, so the Income-tax Act, 1961 continues to apply even for proceedings initiated on or after 1 April 2026.`
    });

    if (kind === 'reassessment') {
      const anchor = is2025Act ? tyEnd : ayEnd;
      const anchorName = is2025Act ? `End of Tax Year ${fyLabel}` : `End of Assessment Year ${ayLabel}`;
      const yrsShow = is2025Act ? (over50L ? 6 : 4) : (over50L ? 5 : 3);
      const yrsNotice = yrsShow;
      const showCauseEnd = addMonthsEndUTC(anchor, yrsShow * 12);
      const noticeEnd = addMonthsEndUTC(anchor, yrsNotice * 12 + 3);
      const earliest2025 = is2025Act ? addDaysUTC(addMonthsEndUTC(tyEnd, 12), 1) : null;

      steps.push({
        title: 'Step 2 — Statutory Anchor Date & One-Year Shift',
        cite: is2025Act ? '2025 Act s.3(1), s.282' : '1961 Act s.149 (as amended by FA (No. 2) 2024)',
        text: `${anchorName} = ${fmtDate(anchor)}. Notice how the calendar outer date is identical in structure: 1961 counts from end of AY (${fmtDate(ayEnd)}), while 2025 counts from end of TY (${fmtDate(tyEnd)}), making 2025 limits read one year longer ("${yrsShow} years" vs "${yrsShow - 1} years").`
      });

      const showCite = is2025Act
        ? (over50L ? '2025 s.282(2)(b) (show-cause u/s 281)' : '2025 s.282(2)(a) (show-cause u/s 281)')
        : (over50L ? '1961 s.149(2)(b) (show-cause u/s 148A)' : '1961 s.149(2)(a) (show-cause u/s 148A)');
      const notCite = is2025Act
        ? (over50L ? '2025 s.282(1)(b) (notice u/s 280)' : '2025 s.282(1)(a) (notice u/s 280)')
        : (over50L ? '1961 s.149(1)(b) (notice u/s 148)' : '1961 s.149(1)(a) (notice u/s 148)');
      const sancCite = is2025Act ? '2025 s.284' : '1961 s.151';

      steps.push({
        title: 'Step 3 — Reassessment Issue Windows & Sanctioning Authority',
        cite: `${showCite}; ${notCite}; ${sancCite}`,
        text: `${over50L ? 'Extended window (escaped income ≥ ₹50 lakh, with evidence/books/documents of asset, expenditure, transaction or entry): ' : 'Standard window (escaped income < ₹50 lakh): '}` +
          `Show-cause notice outer date = ${yrsShow} years from ${anchorName} (${fmtDate(showCauseEnd)}). ` +
          `Reassessment notice outer date = ${yrsNotice} years and 3 months from ${anchorName} (${fmtDate(noticeEnd)}). ` +
          `Specified sanctioning authority (${sancCite}): Additional / Joint Commissioner or Additional / Joint Director.` +
          (is2025Act ? ` Waiting rule (2025 s.282(3)): no notice u/s 280/281 may be issued within 1 year from end of TY (earliest: ${fmtDate(earliest2025)}).` : '')
      });

      results.push({
        label: is2025Act ? 'Show-cause notice u/s 281 outer limit' : 'Show-cause notice u/s 148A outer limit',
        date: showCauseEnd,
        cite: showCite,
        status: statusChip(showCauseEnd, checkDate)
      });
      results.push({
        label: is2025Act ? 'Reassessment notice u/s 280 outer limit' : 'Reassessment notice u/s 148 outer limit',
        date: noticeEnd,
        cite: notCite,
        status: statusChip(noticeEnd, checkDate)
      });

      if (eventDate) {
        const fyEndServe = endOfFYForDate(eventDate);
        const compEnd = addMonthsEndUTC(fyEndServe, 12);
        const compCite = is2025Act ? '2025 s.286(1) Table Sl. No. 4' : '1961 s.153(2) proviso';
        steps.push({
          title: 'Step 4 — Reassessment Order Completion Limit',
          cite: compCite,
          text: `Notice served on ${fmtDate(eventDate)} falls in financial year ending ${fmtDate(fyEndServe)}. Order must be completed within 12 months / 1 year from the end of that financial year → ${fmtDate(compEnd)}.`
        });
        results.push({
          label: is2025Act ? 'Reassessment order u/s 279 completion limit' : 'Reassessment order u/s 147 completion limit',
          date: compEnd,
          cite: compCite,
          status: statusChip(compEnd, checkDate)
        });
      }

      if (fyStart < 2021) {
        caveats.push('For AYs prior to 1 April 2021, transitional limitation litigation (Ashish Agarwal / Rajeev Bansal / TOLA / first proviso to s.149(1) as then in force) may restrict older reopenings — check the pre-2024 law in force for that year.');
      }
      caveats.push('Search/requisition cases have separate block-assessment provisions (1961 Chapter XIV-B / s.158BA–158BI ↔ 2025 s.292–301).');

    } else if (kind === 'regular_assessment') {
      if (is2025Act) {
        const nextFyEnd = new Date(Date.UTC(fyStart + 2, 2, 31));
        const compEnd = addMonthsEndUTC(nextFyEnd, 12);
        steps.push({
          title: 'Step 2 — Regular Assessment Completion Anchor',
          cite: '2025 s.286(1) Table Sl. No. 1',
          text: `End of the financial year succeeding Tax Year ${fyLabel} = ${fmtDate(nextFyEnd)}.`
        });
        steps.push({
          title: 'Step 3 — Completion Period',
          cite: '2025 s.286(1) Table Sl. No. 1 (s.270(10) / s.271)',
          text: `1 year from ${fmtDate(nextFyEnd)} → ${fmtDate(compEnd)}.`
        });
        results.push({
          label: 'Regular assessment u/s 270(10) / 271 outer limit',
          date: compEnd,
          cite: '2025 s.286(1) Table Sl. No. 1',
          status: statusChip(compEnd, checkDate)
        });
      } else {
        // 1961 s.153(1) provisos by AY start year (ayStart = fyStart + 1)
        const ayStart = fyStart + 1;
        let months = 12;
        let proviso = '1961 s.153(1) 4th proviso (AY ≥ 2022-23: 12 months)';
        if (ayStart === 2021) { months = 9; proviso = '1961 s.153(1) 3rd proviso (AY 2021-22: 9 months)'; }
        else if (ayStart === 2020) { months = 18; proviso = '1961 s.153(1) 2nd proviso cl.(ii) (AY 2020-21: 18 months)'; }
        else if (ayStart === 2019) { months = 12; proviso = '1961 s.153(1) 2nd proviso cl.(i) (AY 2019-20: 12 months)'; }
        else if (ayStart === 2018) { months = 18; proviso = '1961 s.153(1) 1st proviso (AY 2018-19: 18 months)'; }
        const compEnd = addMonthsEndUTC(ayEnd, months);
        steps.push({
          title: 'Step 2 — Regular Assessment Completion Anchor',
          cite: proviso,
          text: `End of Assessment Year ${ayLabel} = ${fmtDate(ayEnd)}. Statutory period for AY ${ayLabel} is ${months} months.`
        });
        steps.push({
          title: 'Step 3 — Completion Date',
          cite: '1961 s.153(1) (orders u/s 143 / 144)',
          text: `${months} months from ${fmtDate(ayEnd)} → ${fmtDate(compEnd)}.`
        });
        results.push({
          label: 'Regular assessment u/s 143 / 144 outer limit',
          date: compEnd,
          cite: proviso,
          status: statusChip(compEnd, checkDate)
        });
      }
      caveats.push('Where a reference is made to the Transfer Pricing Officer (1961 s.92CA ↔ 2025 s.166), the statutory period is extended by 12 months (1961 s.153(4) ↔ 2025 s.286(2)). Updated returns u/s 139(8A) / 263(6) run 12 months / 1 year from end of the FY in which the updated return is furnished.');

    } else if (kind === 'cita_appeal') {
      const cite = is2025Act ? '2025 s.358(3) (appeal u/s 357)' : '1961 s.249(2) (appeal u/s 246A)';
      if (!eventDate) {
        steps.push({ title: 'Step 2 — Enter Service Date', cite, text: 'Enter the date of service of the notice of demand or order above to compute the 30-day filing deadline.' });
      } else {
        const due = addDaysUTC(eventDate, 30);
        steps.push({
          title: 'Step 2 — Statutory Appeal Window (CIT(A) / JCIT(A))',
          cite,
          text: `30 days from service date ${fmtDate(eventDate)} → ${fmtDate(due)}.`
        });
        results.push({ label: 'CIT(A) / JCIT(A) appeal filing deadline', date: due, cite, status: statusChip(due, checkDate) });
      }
      caveats.push('Condonation of delay: CIT(A)/JCIT(A) may admit an appeal after 30 days if satisfied the appellant had sufficient cause (1961 s.249(3) ↔ 2025 s.358(4)). If the last day is a public holiday, General Clauses Act s.10 rules may apply.');

    } else if (kind === 'itat_appeal') {
      const cite = is2025Act ? '2025 s.362(3)' : '1961 s.253(3) (as amended by FA (No. 2) 2024)';
      if (!eventDate) {
        steps.push({ title: 'Step 2 — Enter Communication Date', cite, text: 'Enter the date the order appealed against was communicated to compute the ITAT filing deadline.' });
      } else {
        const eom = endOfMonthUTC(eventDate);
        const due = addMonthsEndUTC(eom, 2);
        steps.push({
          title: 'Step 2 — End-of-Month Anchor & Statutory ITAT Window',
          cite,
          text: `Order communicated on ${fmtDate(eventDate)} → end of that month is ${fmtDate(eom)}. Statutory window is 2 months from the end of that month → ${fmtDate(due)}. (Note: Finance Act (No. 2) 2024 replaced "60 days" with "two months from the end of the month", carried into 2025 s.362(3).)`
        });
        results.push({ label: 'ITAT appeal filing deadline', date: due, cite, status: statusChip(due, checkDate) });
      }
      caveats.push('Cross-objections may be filed within 30 days of receipt of notice of appeal (1961 s.253(4) ↔ 2025 s.362(4)). ITAT may condone delay for sufficient cause (1961 s.253(5) ↔ 2025 s.362(5)).');

    } else if (kind === 'hc_appeal') {
      const cite = is2025Act ? '2025 s.365(2)(a)' : '1961 s.260A(2)(a)';
      if (!eventDate) {
        steps.push({ title: 'Step 2 — Enter ITAT Order Receipt Date', cite, text: 'Enter the date the ITAT order was received to compute the 120-day High Court appeal deadline.' });
      } else {
        const due = addDaysUTC(eventDate, 120);
        steps.push({
          title: 'Step 2 — High Court Appeal Window',
          cite,
          text: `120 days from receipt of ITAT order on ${fmtDate(eventDate)} → ${fmtDate(due)}. Appeal lies only on a substantial question of law.`
        });
        results.push({ label: 'High Court appeal filing deadline', date: due, cite, status: statusChip(due, checkDate) });
      }
      caveats.push('The High Court may admit an appeal after 120 days if satisfied there was sufficient cause (1961 s.260A(2A) ↔ 2025 s.365(3)).');

    } else if (kind === 'rectification') {
      const outerCite = is2025Act ? '2025 s.287(8)' : '1961 s.154(7)';
      const dispCite = is2025Act ? '2025 s.287(9)' : '1961 s.154(8)';
      if (!eventDate) {
        steps.push({ title: 'Step 2 — Enter Order / Intimation Date', cite: outerCite, text: 'Enter the date the original order or intimation was passed.' });
      } else {
        const fyEndOrder = endOfFYForDate(eventDate);
        const outerDue = addMonthsEndUTC(fyEndOrder, 48);
        const dispDue = addMonthsEndUTC(endOfMonthUTC(eventDate), 6);
        steps.push({
          title: 'Step 2 — Outer Rectification Window',
          cite: outerCite,
          text: `Order/intimation passed on ${fmtDate(eventDate)} falls in financial year ending ${fmtDate(fyEndOrder)}. Outer limit = 4 years from end of that financial year → ${fmtDate(outerDue)}.`
        });
        steps.push({
          title: 'Step 3 — Authority Disposal Window (If Treated as Application Receipt Date)',
          cite: dispCite,
          text: `If an assessee/deductor/collector files a rectification application received on ${fmtDate(eventDate)}, the authority must pass an order within 6 months from the end of that month → ${fmtDate(dispDue)}.`
        });
        results.push({ label: 'Outer limit to rectify order / intimation', date: outerDue, cite: outerCite, status: statusChip(outerDue, checkDate) });
        results.push({ label: '6-month disposal window (from application month-end)', date: dispDue, cite: dispCite, status: statusChip(dispDue, checkDate) });
      }
      caveats.push('Applies only to mistakes apparent from the record. Special amendment periods under 1961 s.155 ↔ 2025 s.288 have separate triggers.');

    } else if (kind === 'revision') {
      const c263 = is2025Act ? '2025 s.377(4)' : '1961 s.263(2)';
      const c264 = is2025Act ? '2025 s.378(3)' : '1961 s.264(3)';
      if (!eventDate) {
        steps.push({ title: 'Step 2 — Enter Order / Communication Date', cite: `${c263}; ${c264}`, text: 'Enter the date of the order (for s.263/377) or date of communication (for s.264/378).' });
      } else {
        const fyEndOrder = endOfFYForDate(eventDate);
        const revRevDue = addMonthsEndUTC(fyEndOrder, 24);
        const revAssDue = addYearsExactUTC(eventDate, 1);
        steps.push({
          title: 'Step 2 — Revision Prejudicial to Revenue (PCIT / CIT)',
          cite: c263,
          text: `Order passed on ${fmtDate(eventDate)} falls in FY ending ${fmtDate(fyEndOrder)}. Outer limit = 2 years from end of that FY → ${fmtDate(revRevDue)}.`
        });
        steps.push({
          title: 'Step 3 — Revision on Assessee Application (Non-Prejudicial)',
          cite: c264,
          text: `1 year from date order was communicated / known (${fmtDate(eventDate)}) → ${fmtDate(revAssDue)}. (Not available if an appeal is pending or time to appeal has not expired unless waived.)`
        });
        results.push({ label: is2025Act ? 'PCIT/CIT revision u/s 377 outer limit' : 'PCIT/CIT revision u/s 263 outer limit', date: revRevDue, cite: c263, status: statusChip(revRevDue, checkDate) });
        results.push({ label: is2025Act ? 'Assessee revision u/s 378 application limit' : 'Assessee revision u/s 264 application limit', date: revAssDue, cite: c264, status: statusChip(revAssDue, checkDate) });
      }
      caveats.push('Revision u/s 264/378 may be admitted late for sufficient cause (1961 s.264(3) proviso ↔ 2025 s.378(4)); revision u/s 263/377 excludes court stay periods.');
    }

    // Render result cards
    const resEl = document.getElementById('clock-results');
    resEl.innerHTML = results.length
      ? results.map((x) => `<div class="deadline-box">
          <div class="meta">${esc(x.label)}</div>
          <div class="deadline-date mono">${fmtDate(x.date)}</div>
          <div class="meta" style="margin:4px 0 6px">Source: <span class="mono">${esc(x.cite)}</span></div>
          <div>${x.status}</div>
        </div>`).join('')
      : '<p class="meta">Enter the date above to calculate the statutory window.</p>';

    // Render step-by-step trace
    document.getElementById('clock-steps').innerHTML = steps.map((st) => `<li class="step-item">
      <div class="step-title"><strong>${esc(st.title)}</strong> <span class="chip muted mono">${esc(st.cite)}</span></div>
      <div class="step-body">${esc(st.text)}</div>
    </li>`).join('');

    // Render caveats
    document.getElementById('clock-caveats').innerHTML = caveats.map((cv) => `<li>${esc(cv)}</li>`).join('');
  }

  // --- CBDT Departmental Monetary Limits (Circular 09/2024 amending Circular 5/2024) ---
  function renderMonetary() {
    const raw = document.getElementById('tax-effect').value.trim();
    const val = raw === '' ? null : Number(raw);
    const tiers = [
      { forum: 'Income Tax Appellate Tribunal (ITAT)', limitLakh: 60, label: '₹60 lakh' },
      { forum: 'High Court', limitLakh: 200, label: '₹2 crore (₹200 lakh)' },
      { forum: 'Supreme Court (SLP / appeal)', limitLakh: 500, label: '₹5 crore (₹500 lakh)' }
    ];
    const tb = document.getElementById('mon-body');
    tb.innerHTML = tiers.map((t) => {
      let badge = '<span class="chip muted">Enter tax effect</span>';
      if (val !== null && !Number.isNaN(val) && val >= 0) {
        if (val <= t.limitLakh) {
          badge = '<span class="chip teal">At or below limit (dept. appeal barred unless exception applies)</span>';
        } else {
          badge = '<span class="chip ochre">Above limit (dept. may appeal on merits)</span>';
        }
      }
      return `<tr><td>${esc(t.forum)}</td><td class="mono">${esc(t.label)}</td><td>${badge}</td></tr>`;
    }).join('');
  }

  // --- Init ---
  function init() {
    const today = todayUTC();
    const checkInput = document.getElementById('check-date');
    if (checkInput && !checkInput.value) checkInput.value = fmtISO(today);

    const eventInput = document.getElementById('event-date');
    if (eventInput && !eventInput.value) eventInput.value = '2026-04-15';

    // Act toggle buttons for section lookup
    document.querySelectorAll('#act-toggle button').forEach((btn) => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('#act-toggle button').forEach((b) => b.classList.remove('on'));
        btn.classList.add('on');
        lookupAct = btn.dataset.act;
        renderLookup();
      });
    });

    // Quick-pick chips
    document.querySelectorAll('#quick-secs button').forEach((btn) => {
      btn.addEventListener('click', () => {
        lookupAct = '1961';
        document.querySelectorAll('#act-toggle button').forEach((b) => b.classList.toggle('on', b.dataset.act === '1961'));
        document.getElementById('sec-q').value = btn.dataset.sec;
        renderLookup();
      });
    });

    document.getElementById('sec-q').addEventListener('input', renderLookup);
    document.getElementById('fy-select').addEventListener('change', renderClock);
    document.getElementById('clock-type').addEventListener('change', () => { syncClockInputs(); renderClock(); });
    document.getElementById('threshold-50l').addEventListener('change', renderClock);
    document.getElementById('event-date').addEventListener('input', renderClock);
    document.getElementById('check-date').addEventListener('input', renderClock);
    document.getElementById('tax-effect').addEventListener('input', renderMonetary);

    syncClockInputs();
    renderClock();
    renderMonetary();

    // Local same-origin fetch of static rows.json only
    fetch('rows.json')
      .then((r) => {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then((d) => {
        ROWS = d;
        document.getElementById('sec-q').value = '148';
        renderLookup();
      })
      .catch(() => {
        document.getElementById('sec-out').innerHTML =
          '<p class="meta">Could not load rows.json. Serve the site over HTTP (e.g. <code>python3 -m http.server</code>) or open the hosted copy.</p>';
      });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
