"""Static pages from setu.sqlite: the full concordance (index.html) and chapter pages with word-level differences.

Pages are written to ~/tbdata/setu/site/ and are private until the user decides to publish them. They name Supreme
Court and High Court rulings (public judgments, cited by party name); tribunal orders appear only as counts.
"""
from __future__ import annotations
from collections import Counter, defaultdict
import difflib
import html
import json
from pathlib import Path
import re
import sqlite3

from . import align, norm, parse, rulings, text as T

SITE_BASE = 'https://sanh2o.github.io/setu'
KARKAARAN_URL = 'https://sanh2o.github.io/kar-kaaran/'
ASSETS_DIR = Path(__file__).resolve().parent / 'assets'
# Read-only relative path to KarKaaran's verified aggregate-only ITAT timing ledger (never copies private paths into HTML)
_KARKAARAN_LEDGER = Path(__file__).resolve().parents[3] / 'KarKaaran' / 'main' / 'ledger' / 'itat_headlines.json'
# Fallback snapshot of verified aggregate timing medians/p90s from KarKaaran itat_headlines.json (2026-12-08)
_ITAT_AGG_FALLBACK = {
    'orders': 7610,
    'durations': {
        'assessment_year_start_to_ao_order': {'n': 1486, 'median_years': 3.1, 'p90_years': 8.0},
        'ao_order_to_cita_order': {'n': 1515, 'median_years': 3.0, 'p90_years': 7.3},
        'order_appealed_against_to_itat_order': {'n': 5159, 'median_years': 1.4, 'p90_years': 6.1},
        'assessment_year_start_to_itat_order': {'n': 4463, 'median_years': 9.6, 'p90_years': 14.7},
    },
}

CHAPTERS = {
    'reassessment': dict(
        title='Reassessment: income escaping assessment', nav='Reassessment',
        old=['147', '147A', '148', '148A', '149', '150', '151', '151A', '152', '153'],
        thesis='The most litigated part of the Act: who may reopen an assessment, after what inquiry, within what time, '
               'and with whose approval. In our corpus, section 148 of the 1961 Act alone is cited by 2,491 rulings and orders.',
        note='<b>Rulings interpret the text in force for their year.</b> Reassessment was rewritten by the Finance Act, 2021 and amended again '
             'in 2024 and 2026, so a ruling on "section 148" may concern wording that no longer exists in either Act. Each card lists the old '
             'section\'s amendment history; read it before carrying a ruling across.',
        search='A word-by-word comparison of the reassessment sections of India\'s Income-tax Act, 1961 (sections 147 to 153) with sections 279 to 286 of '
               'the Income-tax Act, 2025. Each section shows old and new text side by side with removed and added words highlighted, its amendment history '
               'and the court rulings that cite it. Parchment-toned study cards, like a legal redline.'),
    'tds': dict(
        title='Tax deducted and collected at source', nav='TDS and TCS', range=(192, 206), collapse=True,
        thesis='The 1961 Act gave each kind of payment its own section (salary, interest, rent, contractors, professional fees, and so on, '
               'sections 192 to 196D), each with its own rate, threshold and exceptions, and did the same for collection at source from section 206C. '
               'The 2025 Act puts the payments in tables: section 393 for deduction, section 394 for collection, with the shared rules in sections '
               '390 to 402. A card shows the rows of the table that carry the old section\'s text.',
        note='<b>Rates and thresholds change almost every year.</b> A ruling on a deduction section concerns the rate, threshold and wording in '
             'force for its year. The CBDT draft names table rows of the February 2025 draft Bill; the enacted table can number them differently. '
             'Where an old section\'s detailed conditions did not survive into the table, the card says so instead of forcing a match.',
        search='How each tax-deduction-at-source and tax-collection-at-source section of India\'s Income-tax Act, 1961 (sections 192 to 206C) maps onto '
               'the tables of sections 393 and 394 of the Income-tax Act, 2025, with old and new wording side by side, the table row that carries it, '
               'and the court rulings citing each old section. Collapsible parchment-toned study cards.'),
    'capital-gains': dict(
        title='Capital gains', nav='Capital gains', range=(45, 55), collapse=True,
        thesis='The charge on transfers of capital assets, the transfers that do not count, cost and its indexation, special cases such as '
               'depreciable assets and slump sales, and the exemptions for reinvesting a gain (sections 54 to 54GB). Most sections moved one to one '
               'and in order; the cards show how much the wording changed and where it did not survive.',
        note='<b>Rates, holding periods and indexation have changed repeatedly.</b> A ruling on these sections concerns the text in force for its '
             'year; each card lists the old section\'s amendment history.',
        search='A word-by-word comparison of the capital gains sections of India\'s Income-tax Act, 1961 (sections 45 to 55A) with the Income-tax '
               'Act, 2025: where each went, how its wording changed, its amendment history and the rulings citing it. Collapsible parchment-toned study cards.'),
}
LABEL_TONE = {'same': 'teal', 'same_wording': 'teal', 'minor': 'teal', 'reworded': 'ochre', 'rewritten': 'ochre',
              'moved_part': 'indigo', 'partial': 'ochre', 'not_found': 'terra', 'shared_only': 'muted', 'omitted': 'muted', 'new': 'sage',
              'little_kept': 'ochre'}
LITTLE_KEPT = 'Little wording kept; the draft agrees'
VERDICT = {'agree': 'Agrees with the CBDT draft mapping', 'agree_secondary': 'Draft mapping is among the places found',
           'differ': 'Differs from the CBDT draft mapping', 'setu_none': 'Draft mapping names a section Setu did not match',
           'setu_weak': 'Setu found only weak wording in common, elsewhere; the draft names another section',
           'weak_agree': "Setu's closest wording is where the draft points, but too little of the text survives to call it a match",
           'draft_target_omitted': 'The draft names a section since omitted from the 2025 Act (Finance Act, 2026)',
           'draft_dropped': 'Draft mapping: dropped (redundant or omitted)', 'draft_unread': 'Draft reference not read',
           'old_not_in_text': 'Not in the 1961 print'}
REVIEW = ('<div class="callout indigo"><b>How reliable is it?</b> Checked by hand on 10 December 2026 against both enacted texts, '
          'and updated on 18 December 2026 with opening-unit corroboration (<span class="mono">align v3</span>). Where Setu and '
          'the CBDT draft agree on a section (568 rows), 15 drawn at random were all right. On 73 hard rows (every earlier disagreement with the draft, '
          'and 20 drawn from rows labelled "No counterpart"), all 26 sections shown are right (0 wrong; precision 100%); the remaining rows are left blank '
          'and marked <i>weak</i>, with the closest wording named beside them. Weak and blank rows are where to check the draft and the text yourself. '
          'The method and the hand-checked rows are kept with the project.</div>')

CSS = """
:root{--bg:#E6E2D9;--card:#F2EFE8;--sec:#EBE7DE;--mast:#2A343B;--ink:#1F272D;--ink2:#4C5760;--mut:#6C767E;--hair:#D3CEC2;--strong:#B8B2A4;
--teal:#1A6B6D;--teal-s:#D6E7E6;--terra:#C0553A;--terra-s:#F2DDD6;--ochre:#B58129;--ochre-s:#F2E7CF;--sage:#4B7957;--sage-s:#DCE8DE;--indigo:#445B7E;--indigo-s:#DCE2EC}
*{box-sizing:border-box}html,body{max-width:100%;overflow-x:clip}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 'Plus Jakarta Sans',system-ui,-apple-system,sans-serif}
.mast{background:var(--mast);color:#F2EFE8;padding:14px 28px;display:flex;gap:14px 18px;align-items:baseline;flex-wrap:wrap}
.mast b{font:600 22px/1 Newsreader,Georgia,serif;letter-spacing:.2px}.mast a{color:#D6E7E6;text-decoration:none;font-size:14px}
.mast a.active{color:#FFFFFF;text-decoration:underline;text-underline-offset:4px;font-weight:600}.mast .sub{color:#B8B2A4;font-size:13px}
main{max-width:1240px;margin:0 auto;padding:24px 22px 60px}
.kicker{font:600 12px/1 'JetBrains Mono',ui-monospace,monospace;letter-spacing:.12em;text-transform:uppercase;color:var(--teal)}
h1{font:600 34px/1.15 Newsreader,Georgia,serif;margin:8px 0 10px}h2{font:600 24px/1.2 Newsreader,Georgia,serif;margin:0}
h3{font:600 17px/1.3 Newsreader,Georgia,serif;margin:14px 0 6px}
.thesis{max-width:840px;color:var(--ink2);font-size:16px}
.callout{background:var(--card);border-left:4px solid var(--ochre);padding:12px 16px;margin:14px 0;border-radius:4px;max-width:940px}
.callout.indigo{border-color:var(--indigo)}.callout.terra{border-color:var(--terra)}.callout.teal{border-color:var(--teal)}
.card{background:var(--card);border:1px solid var(--hair);border-radius:8px;padding:18px 20px;margin:18px 0}
.mono{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:13px}
.chip{display:inline-block;padding:2px 9px;border-radius:99px;font-size:12px;font-weight:600;white-space:nowrap}
.chip.teal{background:var(--teal-s);color:var(--teal)}.chip.ochre{background:var(--ochre-s);color:#7d5915}.chip.terra{background:var(--terra-s);color:#8f3a25}
.chip.indigo{background:var(--indigo-s);color:var(--indigo)}.chip.sage{background:var(--sage-s);color:var(--sage)}.chip.muted{background:var(--sec);color:var(--mut)}
.tbl-wrap{width:100%;overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}th{background:var(--sec);text-align:left;font-weight:600;color:var(--ink2);position:sticky;top:0}
th,td{padding:6px 8px;border-bottom:1px solid var(--hair);vertical-align:top}tr:hover td{background:#EEEAE2}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}.cols>div{background:#FAF8F3;border:1px solid var(--hair);border-radius:6px;padding:12px 14px;font-size:14px;max-height:560px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}
del{background:var(--terra-s);color:#8f3a25;text-decoration:line-through;text-decoration-thickness:1px}ins{background:var(--teal-s);color:#0f4f51;text-decoration:none}
.meta{color:var(--mut);font-size:13px}.stat{display:inline-block;margin:4px 22px 4px 0}.stat b{font:600 22px/1 'JetBrains Mono',monospace;display:block;color:var(--ink)}
details summary{cursor:pointer;color:var(--indigo);font-weight:600}a{color:var(--teal)}
.bar{display:flex;height:14px;border-radius:7px;overflow:hidden;margin:8px 0 4px;max-width:900px}.bar span{display:block}
.legend{display:flex;flex-wrap:wrap;gap:6px 14px}.legend span{font-size:13px;color:var(--ink2)}
input[type=search],input[type=date],input[type=number],select{padding:7px 10px;border:1px solid var(--strong);border-radius:6px;background:#FAF8F3;font:inherit;color:var(--ink);max-width:100%}
input[type=search]{width:min(320px,100%)}
.filters button,.mini-btn{border:1px solid var(--strong);background:var(--card);border-radius:99px;padding:4px 11px;margin:2px;font:inherit;font-size:13px;cursor:pointer;color:var(--ink)}
.filters button.on{background:var(--mast);color:#F2EFE8;border-color:var(--mast)}
.mini-btn:hover{background:var(--sec)}
.privacy-badge{display:inline-flex;align-items:center;gap:8px;background:var(--teal-s);color:var(--teal);border:1px solid var(--teal);border-radius:99px;padding:5px 14px;font:600 13px/1.2 'JetBrains Mono',ui-monospace,monospace;margin:6px 0 12px;max-width:100%}
.clock-grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;align-items:start}
.field{margin:10px 0}.field label{display:block;font-weight:600;font-size:13px;color:var(--ink2);margin-bottom:4px}
.field select,.field input[type=date],.field input[type=number]{width:100%}
.lookup-hit{background:#FAF8F3;border:1px solid var(--hair);border-radius:6px;padding:12px 14px;margin:10px 0}
.lookup-head{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;align-items:baseline}
.lookup-actions{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-top:8px;font-size:13px}
.deadline-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:12px 0}
.deadline-box{background:#FAF8F3;border:1px solid var(--hair);border-left:4px solid var(--teal);border-radius:6px;padding:12px 14px}
.deadline-date{font-size:20px;font-weight:600;color:var(--ink);margin-top:2px}
.step-list{list-style:none;padding:0;margin:12px 0;display:flex;flex-direction:column;gap:10px}
.step-item{background:#FAF8F3;border:1px solid var(--hair);border-radius:6px;padding:10px 14px}
.step-title{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:4px}
.step-body{font-size:14px;color:var(--ink2)}
.gap-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:12px 0}
.gap-tile{background:#FAF8F3;border:1px solid var(--hair);border-radius:6px;padding:10px 12px}
.gap-tile b{display:block;font:600 20px/1.1 'JetBrains Mono',ui-monospace,monospace;color:var(--ink);margin:4px 0}
@media (max-width:820px){.mast{padding:12px 16px}main{padding:18px 14px 48px}.cols,.clock-grid{grid-template-columns:1fr}h1{font-size:27px}.chip{white-space:normal}.privacy-badge{border-radius:12px;font-size:12px}}
"""
FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?'
         'family=JetBrains+Mono:wght@400;600&family=Newsreader:opsz,wght@6..72,500;6..72,600&family=Plus+Jakarta+Sans:wght@400;600&display=swap">')
TONE_HEX = {'teal': '#1A6B6D', 'ochre': '#B58129', 'terra': '#C0553A', 'indigo': '#445B7E', 'sage': '#4B7957', 'muted': '#B8B2A4'}
CAVEATS = """
<div class="callout"><b>Not legal advice.</b> Setu shows where the text of each provision went and how its words changed. It does not say
what the law means, and a matching number is not a ruling that old case law still applies. Pending proceedings and earlier years stay under the
1961 Act (section 536 of the 2025 Act); check the enacted text before relying on anything here.</div>
<div class="callout indigo"><b>Tax year, not assessment year.</b> The 2025 Act counts time from the end of the <i>tax year</i> (the year the income
is earned), where the 1961 Act counted from the end of the <i>assessment year</i>, the year after. A limit that reads "four years" in the new
Act can be the same moment as "three years" in the old one. Setu treats both terms as "tax year" when deciding whether wording is the same,
and the differences shown below keep the original words.</div>
"""


def db():
    c = sqlite3.connect(f'file:{T.DATA / "setu.sqlite"}?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    return c


def page(title: str, body: str, search: str, *, slug: str = 'index.html', desc: str = '') -> str:
    description = desc or search
    canon = f'{SITE_BASE}/' if slug == 'index.html' else f'{SITE_BASE}/{slug}'
    og_img = f'{SITE_BASE}/og-card.png'
    nav_items = [
        ('index.html', 'Concordance'),
        ('clock.html', 'Clock Explorer'),
        *[(f'{k}.html', v['nav']) for k, v in CHAPTERS.items()],
    ]
    nav_html = ''.join(
        f'<a href="{href}"{" class=\"active\"" if href == slug else ""}>{html.escape(label)}</a>'
        for href, label in nav_items
    ) + f'<a href="{KARKAARAN_URL}" target="_blank" rel="noopener">Kar aur Kaaran ↗</a>'
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{html.escape(title)}</title>\n'
        f'<meta name="description" content="{html.escape(description)}">\n'
        f'<link rel="canonical" href="{html.escape(canon)}">\n'
        '<meta property="og:type" content="website">\n'
        '<meta property="og:site_name" content="Setu">\n'
        f'<meta property="og:title" content="{html.escape(title)}">\n'
        f'<meta property="og:description" content="{html.escape(description)}">\n'
        f'<meta property="og:url" content="{html.escape(canon)}">\n'
        f'<meta property="og:image" content="{html.escape(og_img)}">\n'
        '<meta name="twitter:card" content="summary_large_image">\n'
        f'<meta name="twitter:title" content="{html.escape(title)}">\n'
        f'<meta name="twitter:description" content="{html.escape(description)}">\n'
        f'<meta name="twitter:image" content="{html.escape(og_img)}">\n'
        f'<meta name="claude:search" content="{html.escape(search)}">{FONTS}<style>{CSS}</style></head><body>'
        f'<div class="mast"><b>Setu</b><span class="sub">Income-tax Act, 1961 ↔ Income-tax Act, 2025</span>'
        f'{nav_html}</div><main>{body}</main></body></html>'
    )


def chip(label: str) -> str:
    tone = LABEL_TONE.get(label, 'muted')
    text = LITTLE_KEPT if label == 'little_kept' else align.LABELS.get(label, 'Omitted in the 1961 Act' if label == 'omitted' else label)
    return f'<span class="chip {tone}">{html.escape(text)}</span>'


def clean(s: str) -> str:
    s = norm.MARKERS.sub('', s)
    return re.sub(r'[ \t]+', ' ', s)


def word_diff(a: str, b: str) -> tuple[str, str]:
    ta, tb = re.findall(r'\S+|\n', clean(a)), re.findall(r'\S+|\n', clean(b))
    ka = [re.sub(r'[^\w§]', '', t.lower()) or t for t in ta]
    kb = [re.sub(r'[^\w§]', '', t.lower()) or t for t in tb]
    sm = difflib.SequenceMatcher(None, ka, kb, autojunk=False)
    oa, ob = [], []
    def j(ts):
        return ' '.join(html.escape(t) for t in ts).replace(' \n ', '\n').replace('\n ', '\n')
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal':
            oa.append(j(ta[i1:i2])); ob.append(j(tb[j1:j2]))
        else:
            if i2 > i1:
                oa.append(f'<del>{j(ta[i1:i2])}</del>')
            if j2 > j1:
                ob.append(f'<ins>{j(tb[j1:j2])}</ins>')
    return ' '.join(oa), ' '.join(ob)


def _itat_aggregates() -> dict:
    """Read ONLY verified aggregate timing statistics from KarKaaran's itat_headlines.json (read-only).
    Never reads or exposes individual case rows, party names, or bench members."""
    try:
        if _KARKAARAN_LEDGER.is_file():
            data = json.loads(_KARKAARAN_LEDGER.read_text(encoding='utf-8'))
            d = data.get('durations') or {}
            return {
                'orders': int(data['orders']),
                'durations': {
                    k: {'n': int(d[k]['n']), 'median_years': float(d[k]['median_years']), 'p90_years': float(d[k]['p90_years'])}
                    for k in (
                        'assessment_year_start_to_ao_order',
                        'ao_order_to_cita_order',
                        'order_appealed_against_to_itat_order',
                        'assessment_year_start_to_itat_order',
                    )
                },
            }
    except Exception:
        pass
    return _ITAT_AGG_FALLBACK


def data_gap_section(counts: dict) -> str:
    """Aggregate-only methodology note on what is public vs. the CIT(A) / NFAC data gap."""
    agg = _itat_aggregates()
    dur = agg['durations']
    ao_cita = dur['ao_order_to_cita_order']
    ay_ao = dur['assessment_year_start_to_ao_order']
    ord_itat = dur['order_appealed_against_to_itat_order']
    ay_itat = dur['assessment_year_start_to_itat_order']
    return f"""
<section class="card" id="data-gap">
<div class="kicker">Methodology · Open data boundaries</div>
<h2>What is public — and the CIT(A) / NFAC data gap</h2>
<p>Setu is built strictly from public, checkable texts: the enacted <b>Income-tax Act, 1961</b> and <b>Income-tax Act, 2025</b>
(each as amended by the Finance Act, 2026), the CBDT's February 2025 draft navigator, and public <b>Supreme Court and High Court judgments</b>
({counts['citations']:,} section-level citations indexed across our corpus; ITAT orders are counted only and never named).</p>
<p><b>Why first-appellate orders are missing:</b> Between an Assessing Officer's order and the Income Tax Appellate Tribunal (ITAT) sits the
first appellate authority — the <b>Commissioner of Income-tax (Appeals) [CIT(A)] / National Faceless Appeal Centre (NFAC)</b>. Unlike Supreme Court,
High Court, and ITAT orders, CIT(A) and NFAC orders are <b>largely absent from bulk open public records</b>. Open legal datasets therefore observe
only the fraction of disputes that survive all the way to ITAT or the courts (survivorship bias), leaving first-stage administrative outcomes
unmeasured in the public record.</p>
<p class="meta"><b>Observed aggregate timing (survivorship sample, not a census):</b> From companion project
<a href="{KARKAARAN_URL}" target="_blank" rel="noopener">Kar aur Kaaran</a>'s aggregate ledger of <b>{agg['orders']:,} ITAT orders</b>
(aggregates only — zero individual case rows, zero party names, zero bench members):</p>
<div class="gap-grid">
  <div class="gap-tile"><span class="meta">AY start → AO order (n = {ay_ao['n']:,})</span><b>{ay_ao['median_years']:.1f} yrs</b><span class="meta">median · 90th pct: {ay_ao['p90_years']:.1f} yrs</span></div>
  <div class="gap-tile"><span class="meta">AO order → CIT(A) order (n = {ao_cita['n']:,})</span><b>{ao_cita['median_years']:.1f} yrs</b><span class="meta">median · 90th pct: {ao_cita['p90_years']:.1f} yrs</span></div>
  <div class="gap-tile"><span class="meta">Order appealed → ITAT order (n = {ord_itat['n']:,})</span><b>{ord_itat['median_years']:.1f} yrs</b><span class="meta">median · 90th pct: {ord_itat['p90_years']:.1f} yrs</span></div>
  <div class="gap-tile"><span class="meta">AY start → ITAT order (n = {ay_itat['n']:,})</span><b>{ay_itat['median_years']:.1f} yrs</b><span class="meta">median · 90th pct: {ay_itat['p90_years']:.1f} yrs</span></div>
</div>
<p class="meta"><b>Caveats:</b> This is a skewed sample (not a national census), and CIT(A) durations are observed <i>only</i> for disputes that
subsequently reached the ITAT — never quote these figures as CIT(A)/NFAC's overall record. Explore the sourced 43-body tax-state mandate map,
deadwood register, and full methodology at <a href="{KARKAARAN_URL}" target="_blank" rel="noopener">Kar aur Kaaran (sanh2o.github.io/kar-kaaran)</a>.</p>
</section>"""


def clock_page(c) -> str:
    """Zero-upload, 100% browser-local 1961 <-> 2025 Transition & Statutory Clock Explorer."""
    built = c.execute("SELECT v FROM meta WHERE k='built'").fetchone()[0][:10]
    agg = _itat_aggregates()
    ao_cita = agg['durations']['ao_order_to_cita_order']
    ay_itat = agg['durations']['assessment_year_start_to_itat_order']
    fy_opts = '\n'.join(
        f'<option value="{y}"{" selected" if y == 2025 else ""}>'
        + (f'Tax Year {y}-{str(y + 1)[-2:]} (Income-tax Act, 2025)' if y >= 2026 else f'FY {y}-{str(y + 1)[-2:]} / AY {y + 1}-{str(y + 2)[-2:]} (Income-tax Act, 1961)')
        + '</option>'
        for y in range(2018, 2029)
    )
    quick = [
        ('148', '148 ↔ 280'), ('148A', '148A ↔ 281'), ('149', '149 ↔ 282'), ('153', '153 ↔ 286'),
        ('154', '154 ↔ 287'), ('249', '249 ↔ 358'), ('253', '253 ↔ 362'), ('260A', '260A ↔ 365'),
        ('263', '263 ↔ 377'), ('268A', '268A ↔ 373'), ('197', '197 ↔ 395'), ('206C', '206C ↔ 394'),
    ]
    quick_html = ''.join(f'<button type="button" data-sec="{s}">{lbl}</button>' for s, lbl in quick)
    body = f"""
<div class="kicker">Browser-local statutory tool · built {html.escape(built)}</div>
<h1>1961 ↔ 2025 Transition &amp; Statutory Clock Explorer</h1>
<div class="privacy-badge" role="status">● Runs 100% in your browser — zero bytes uploaded</div>
<p class="thesis">Look up any section across the Income-tax Act, 1961 and the Income-tax Act, 2025, check which Act governs a given year under the
1 April 2026 transition rule, and step through cited statutory limitation windows and CBDT departmental appeal thresholds. No inputs leave your
device; no backend, cookies, or case storage exist.</p>

<div class="callout"><b>Verify official text; not legal advice.</b> This explorer applies simplified general statutory clocks from the enacted texts
as amended by the Finance Act, 2026. Exclusions of time (court stays, Transfer Pricing references, valuation, special audit), condonation of delay,
search/block assessments, and older Finance Act transitional rules can change the actual deadline. Always verify against the official gazette text
and a qualified practitioner.</div>

<div class="clock-grid">
  <section class="card" id="lookup-panel">
    <div class="kicker">1 · Section bridge (reads local rows.json)</div>
    <h2>Look up a section</h2>
    <div class="field">
      <label>Start from Act</label>
      <div class="filters" id="act-toggle">
        <button type="button" data-act="1961" class="on">Income-tax Act, 1961</button>
        <button type="button" data-act="2025">Income-tax Act, 2025</button>
      </div>
    </div>
    <div class="field">
      <label for="sec-q">Section number or heading keyword</label>
      <input type="search" id="sec-q" placeholder="e.g. 148, 282, 197, 206C, appeal" autocomplete="off">
    </div>
    <div class="field">
      <label>Quick picks (procedural, transition &amp; TDS/TCS)</label>
      <div class="filters" id="quick-secs">{quick_html}</div>
    </div>
    <div id="sec-out" aria-live="polite"></div>
  </section>

  <section class="card" id="clock-panel">
    <div class="kicker">2 · Transition &amp; limitation clock</div>
    <h2>Compute statutory window</h2>
    <div class="field" id="wrap-fy">
      <label for="fy-select">Financial Year / Tax Year</label>
      <select id="fy-select">{fy_opts}</select>
    </div>
    <div class="field">
      <label for="clock-type">Statutory clock / proceeding</label>
      <select id="clock-type">
        <option value="reassessment">Reassessment chain (148A / 148 / 149 / 153(2) ↔ 281 / 280 / 282 / 286(1) Sl.4)</option>
        <option value="regular_assessment">Regular assessment completion (153(1) ↔ 286(1) Table Sl.1)</option>
        <option value="cita_appeal">First appeal to CIT(A) / JCIT(A) (249(2) ↔ 358(3))</option>
        <option value="itat_appeal">Second appeal to ITAT (253(3) ↔ 362(3))</option>
        <option value="hc_appeal">Appeal to High Court (260A(2) ↔ 365(2))</option>
        <option value="rectification">Rectification of mistake (154(7)–(8) ↔ 287(8)–(9))</option>
        <option value="revision">Revision by PCIT/CIT &amp; Assessee (263(2) / 264(3) ↔ 377(4) / 378(3))</option>
      </select>
    </div>
    <div class="field" id="wrap-threshold">
      <label for="threshold-50l">Alleged escaped income threshold (for 149 / 282)</label>
      <select id="threshold-50l">
        <option value="lt50">Under ₹50 lakh (standard window: 3y / 3y3m from AY end ↔ 4y / 4y3m from TY end)</option>
        <option value="gte50">₹50 lakh or more with asset/entry evidence (extended: 5y / 5y3m ↔ 6y / 6y3m)</option>
      </select>
    </div>
    <div class="field" id="wrap-event-date">
      <label for="event-date" id="lbl-event-date">Notice / order date</label>
      <input type="date" id="event-date">
      <div class="meta" id="hint-event-date" style="margin-top:4px"></div>
    </div>
    <div class="field">
      <label for="check-date">Compare deadlines against check date (local browser date)</label>
      <input type="date" id="check-date">
    </div>
  </section>
</div>

<div id="act-banner" class="callout indigo"></div>

<section class="card" aria-live="polite">
  <div class="kicker">3 · Cited statutory output</div>
  <h2>Calculated deadlines &amp; step-by-step reasoning</h2>
  <div id="clock-results" class="deadline-grid"></div>
  <h3>Step-by-step statutory trace</h3>
  <ol id="clock-steps" class="step-list"></ol>
  <h3>Explicit simplifications &amp; caveats</h3>
  <ul id="clock-caveats" class="meta" style="margin:6px 0 0;padding-left:20px"></ul>
</section>

<section class="card" id="monetary-panel">
  <div class="kicker">4 · Departmental appeal thresholds · 1961 s.268A ↔ 2025 s.373</div>
  <h2>CBDT monetary-limit reference (Circular No. 09/2024)</h2>
  <p class="meta">Under <b>1961 s.268A</b> (<b>2025 s.373</b>), CBDT <b>Circular No. 09/2024</b> (dated 17 September 2024, amending Circular No. 5/2024
  dated 15 March 2024) sets tax-effect thresholds below which the <i>Income-tax Department</i> shall not file appeals. These limits do <b>not</b>
  restrict taxpayer appeals, and merits-based exceptions in paras 3.1 and 3.2 of Circular No. 5/2024 override the limits.</p>
  <div class="field" style="max-width:340px">
    <label for="tax-effect">Optional local check: disputed tax effect (₹ lakh)</label>
    <input type="number" id="tax-effect" min="0" step="1" placeholder="e.g. 75 (for ₹75 lakh)">
  </div>
  <div class="tbl-wrap">
    <table>
      <thead><tr><th>Appellate forum</th><th>Departmental tax-effect limit</th><th>Check result</th></tr></thead>
      <tbody id="mon-body"></tbody>
    </table>
  </div>
</section>

<div class="callout teal"><b>Statutory clock vs. observed real-world delay:</b> Statutory filing deadlines are measured in days or months, whereas
in <a href="{KARKAARAN_URL}" target="_blank" rel="noopener">Kar aur Kaaran</a>'s aggregate sample of {agg['orders']:,} ITAT orders (survivorship
sample, not a census), the median observed gap from AO order to CIT(A) order was <b>{ao_cita['median_years']:.1f} years</b> and from AY start to
ITAT order was <b>{ay_itat['median_years']:.1f} years</b>. See the <a href="index.html#data-gap">CIT(A) / NFAC data-gap note</a> for full caveats.</div>

<script src="clock.js"></script>
"""
    return page(
        'Setu — 1961 ↔ 2025 Transition & Statutory Clock Explorer',
        body,
        'Browser-local Income-tax Act 1961 to 2025 transition checker, section lookup, reassessment and appeal limitation calculator, and CBDT '
        'Circular 09/2024 departmental appeal monetary-limit reference. Runs 100% in your browser with zero bytes uploaded.',
        slug='clock.html',
        desc='Free browser-local statutory transition and limitation-clock explorer for India\'s Income-tax Act, 1961 and Income-tax Act, 2025: '
             'reassessment windows, CIT(A)/ITAT/HC appeal deadlines, and CBDT monetary limits with exact section citations. Zero bytes uploaded.',
    )


def render() -> None:
    site = T.DATA / 'site'
    site.mkdir(parents=True, exist_ok=True)
    with db() as c:
        (site / 'index.html').write_text(index_page(c, site), encoding='utf-8')
        (site / 'clock.html').write_text(clock_page(c), encoding='utf-8')
        for slug, ch in CHAPTERS.items():
            (site / f'{slug}.html').write_text(chapter_page(c, slug, ch), encoding='utf-8')
    csv_ = T.DATA / 'export' / 'concordance_1961_to_2025.csv'
    if csv_.exists():
        (site / csv_.name).write_bytes(csv_.read_bytes())
    for asset in ('clock.js', 'og-card.png'):
        src_asset = ASSETS_DIR / asset
        if src_asset.exists():
            (site / asset).write_bytes(src_asset.read_bytes())


def _counts(c):
    return json.loads(c.execute("SELECT v FROM meta WHERE k='counts'").fetchone()[0])


def index_page(c, site) -> str:
    counts = _counts(c)
    heads = {r['pid']: r['heading'] for r in c.execute('SELECT pid, heading FROM provision')}
    nav = {r['old']: dict(r) for r in c.execute('SELECT * FROM nav_check')}
    rc = defaultdict(Counter)
    for r in c.execute('SELECT act, num, court, COUNT(*) n FROM ruling_cite GROUP BY act, num, court'):
        rc[(r['act'], r['num'])][{'Supreme Court': 'sc', 'Bombay HC': 'hc', 'High Court': 'hc'}.get(r['court'], 'o')] += r['n']
    sm = {r['old_pid']: dict(r) for r in c.execute('SELECT * FROM section_map')}
    rows = []
    see = {r['pid']: r['see'] for r in c.execute("SELECT pid, see FROM provision WHERE kind='schedule'")}
    for p in c.execute("SELECT * FROM provision WHERE act='a61' AND kind='section' ORDER BY ord"):
        r = sm.get(p['pid'])
        lab = align.shown_label(r) if r else ('omitted' if p['status'] == 'omitted' else 'not_found')
        if r and r['weak'] and nav.get(p['num'], {}).get('verdict') == 'weak_agree':
            lab = 'little_kept'
        prim = r['primary_pid'] if r and not r['weak'] else None
        closest = r['primary_pid'].split(':', 1)[1] if r and r['weak'] and r['primary_pid'] else ''
        others = [q for q, s in json.loads(r['targets'])] if r and not r['weak'] else []
        nv = nav.get(p['num'], {})
        k = ('a61', p['num'].replace('-', ''))
        rows.append([p['num'], p['heading'], prim.split(':', 1)[1] if prim else '', heads.get(prim, '') if prim else '',
                     [q.split(':', 1)[1] for q in others if q != prim][:4], lab, round((r['kept'] if r else 0) * 100),
                     nv.get('draft', ''), nv.get('verdict', ''), rc[k]['sc'], rc[k]['hc'], closest, see.get(prim, '') if prim else ''])
    rows.sort(key=lambda x: parse.num_key(x[0]))
    (site / 'rows.json').write_text('[\n' + ',\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n]\n', encoding='utf-8')
    labs = Counter(r[5] for r in rows)
    order = ['same', 'same_wording', 'minor', 'reworded', 'rewritten', 'moved_part', 'partial', 'little_kept', 'shared_only', 'not_found', 'omitted']
    bar = ''.join(f'<span style="width:{labs[l] / len(rows) * 100:.2f}%;background:{TONE_HEX[LABEL_TONE[l]]};opacity:{0.55 + 0.45 * (i % 2)}" title="{html.escape(align.LABELS.get(l, l))}: {labs[l]}"></span>'
                  for i, l in enumerate(order) if labs[l])
    legend = ''.join(f'<span>{chip(l)} {labs[l]}</span>' for l in order if labs[l])
    navc = counts['navigator']
    body = f"""
<div class="kicker">Open concordance · built {html.escape(c.execute("SELECT v FROM meta WHERE k='built'").fetchone()[0][:10])}</div>
<h1>Where every section of the 1961 Act went</h1>
<p class="thesis">The Income-tax Act, 2025 replaced the Income-tax Act, 1961 on 1 April 2026 and renumbered almost everything. Sixty years of rulings
are filed under the old numbers. Setu pairs each section of the old Act with the text that carries it in the new one, says how much the wording
changed, and counts the rulings that cited it. Every pairing comes from comparing the two enacted texts, as amended by the Finance Act, 2026;
no language model is involved.</p>
<div><span class="stat"><b>{counts['sections_1961']}</b>sections in the 1961 print</span><span class="stat"><b>{counts['sections_2025']}</b>sections in the 2025 Act</span>
<span class="stat"><b>{sum(1 for r in rows if r[2])}</b>paired with a 2025 provision</span>
<span class="stat"><b>{navc.get('agree', 0) + navc.get('agree_secondary', 0)}</b>agree with the CBDT draft mapping</span><span class="stat"><b>{navc.get('differ', 0) + navc.get('setu_none', 0) + navc.get('setu_weak', 0)}</b>disagree or weak, listed below</span></div>
<div class="bar">{bar}</div><div class="legend">{legend}</div>
{CAVEATS}
{REVIEW}
<div class="card"><div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap"><input type="search" id="q" placeholder="Section number or words in the heading">
<span class="filters" id="f"><button data-v="" class="on">All</button><button data-v="differ">Disagrees with draft mapping</button><button data-v="weak">Weak pairing</button><button data-v="not_found">No counterpart</button><button data-v="rewritten">Rewritten</button></span></div>
<p class="meta">CBDT draft mapping: the department's navigator from the February 2025 draft Bill, which was withdrawn and re-introduced with changes, so
a disagreement can be a renumbering between draft and Act as well as an error on either side. {('Not found in the 2025 source text: sections ' + ', '.join(counts['missing_2025']) + '. ') if counts['missing_2025'] else ''}<button id="copycsv" class="chip indigo" style="border:0;cursor:pointer;font:inherit;font-size:12px;font-weight:600">Copy the table as CSV</button></p>
<div class="tbl-wrap" style="max-height:70vh;overflow:auto"><table><thead><tr><th>1961</th><th>Heading (1961)</th><th>2025</th><th>Heading (2025)</th><th>Change</th><th class="mono">Text found</th><th>CBDT draft</th><th>Rulings SC / HC</th></tr></thead><tbody id="tb"><tr><td colspan="8" class="meta" id="ld">Loading the table…</td></tr></tbody></table></div></div>
{data_gap_section(counts)}
<script>
{{
let R=[];
const L={json.dumps({k: [LABEL_TONE.get(k, 'muted'), v] for k, v in {**align.LABELS, 'omitted': 'Omitted in the 1961 Act', 'little_kept': LITTLE_KEPT}.items()})};
const V={json.dumps(VERDICT)};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]);
let filt='';
function draw(){{const q=document.getElementById('q').value.trim().toLowerCase();
const DV=['differ','setu_none','setu_weak'];
document.getElementById('tb').innerHTML=R.filter(r=>(!q||r[0].toLowerCase()===q||(r[0]+' '+r[1]+' '+r[2]+' '+r[3]).toLowerCase().includes(q))&&(!filt||r[5]===filt||(filt==='differ'&&DV.includes(r[8]))||(filt==='weak'&&r[11]))).map(r=>{{
const l=L[r[5]]||['muted',r[5]];const dv=DV.includes(r[8]);
return `<tr><td class="mono">${{esc(r[0])}}</td><td>${{esc(r[1])}}</td><td class="mono">${{esc(r[2])}}${{r[12]?'<div class="meta">with section '+esc(r[12])+'</div>':''}}${{r[11]?'<div class="meta" title="Wording in common, too little or too generic to call it the counterpart">closest wording: '+esc(r[11])+' (weak)</div>':''}}${{r[4].length?'<div class="meta">also '+esc(r[4].join(', '))+'</div>':''}}</td><td>${{esc(r[3])}}</td>
<td><span class="chip ${{l[0]}}">${{esc(l[1])}}</span></td><td class="mono">${{r[5]==='omitted'?'':r[6]+'%'}}</td>
<td class="mono" title="${{esc(V[r[8]]||'')}}">${{esc(r[7])}}${{dv?' <span class="chip terra">≠</span>':''}}</td><td class="mono">${{r[9]}} / ${{r[10]}}</td></tr>`}}).join('');}}
document.getElementById('q').oninput=draw;
document.querySelectorAll('#f button').forEach(b=>b.onclick=()=>{{document.querySelectorAll('#f button').forEach(x=>x.classList.remove('on'));b.classList.add('on');filt=b.dataset.v;draw();}});
fetch('rows.json').then(r=>r.json()).then(d=>{{R=d;draw();}}).catch(()=>{{document.getElementById('ld').textContent='The table could not be loaded (rows.json). Open the page from its site folder or the published copy.';}});
const cb=document.getElementById('copycsv');
cb.onclick=()=>fetch('concordance_1961_to_2025.csv').then(r=>r.text()).then(t=>navigator.clipboard.writeText(t)).then(()=>{{cb.textContent='Copied: paste into a spreadsheet';}}).catch(()=>{{cb.textContent='Copy refused by this browser';}});
}}
</script>"""
    return page(
        'Setu — Income-tax Act 1961 to 2025 concordance',
        body,
        'A searchable table pairing every section of India\'s Income-tax Act, 1961 with the section of the Income-tax Act, 2025 that carries its text. '
        'Type a section number or heading words, filter by kind of change or by disagreement with the tax department\'s draft mapping, and see how many '
        'court rulings cite each old section. A calm parchment-toned reference table with coloured labels, like a section mapping or old-to-new navigator.',
        slug='index.html',
        desc='Open, zero-LLM concordance pairing every section of India\'s Income-tax Act, 1961 with the Income-tax Act, 2025 (in force 1 April 2026), '
             'with word-level diffs, CBDT draft checks, SC/HC ruling counts, and a browser-local limitation-clock explorer.',
    )


def chapter_sections(c, ch: dict) -> list[str]:
    if ch.get('old'):
        return ch['old']
    lo, hi = ch['range']
    nums = [r['num'] for r in c.execute("SELECT num FROM provision WHERE act='a61' AND kind='section' AND status != 'omitted'")]
    return sorted((n for n in nums if lo <= parse.num_key(n)[0] <= hi), key=parse.num_key)


def chapter_page(c, slug: str, ch: dict) -> str:
    src, parsed = {}, {}
    for a in ('a61', 'a25'):
        src[a], ps, _ = parse.parse_source(a)   # same units as the build (schedules split into rows); unit text = its own lines only
        parsed.update({p.pid: p for p in ps})
    prov = {r['pid']: dict(r) for r in c.execute('SELECT * FROM provision')}
    pairs = defaultdict(dict)   # old pid -> new uid -> best containment
    for r in c.execute('SELECT pid, best, contain FROM unit_map WHERE best IS NOT NULL'):
        pairs[r['pid']][r['best']] = max(pairs[r['pid']].get(r['best'], 0), r['contain'])
    for r in c.execute('SELECT old_uid, new_uid, contain FROM unit_pair WHERE contain >= 0.15'):
        o = r['old_uid'].split('|')[0]
        pairs[o][r['new_uid']] = max(pairs[o].get(r['new_uid'], 0), r['contain'])
    sm = {r['old_pid']: dict(r) for r in c.execute('SELECT * FROM section_map')}
    nav = {r['old']: dict(r) for r in c.execute('SELECT * FROM nav_check')}
    nums = chapter_sections(c, ch)
    cards, where = [], Counter()
    for num in nums:
        pid = f'a61:{num}'
        p = prov.get(pid)
        if not p or pid not in parsed:
            continue
        r = sm.get(pid) or {}
        weak = r.get('weak')
        new_pid = r.get('primary_pid')
        where[(new_pid.split(':', 1)[1] if new_pid and not weak else '—')] += 1
        q = prov.get(new_pid) if new_pid else None
        old_txt = parse.provision_text(src['a61'], parsed[pid])
        new_txt, part = '', ''
        if q:
            new_txt, part = _matching_text(src['a25'], parsed[new_pid], new_pid, pairs[pid], r.get('label') == 'rewritten')
        da, dbb = word_diff(old_txt, new_txt) if q else (html.escape(clean(old_txt)), '')
        notes = c.execute('SELECT num, text FROM footnote WHERE pid=? ORDER BY rowid', (pid,)).fetchall()
        hist = ''.join(f'<li class="meta">{html.escape(n["text"][:400])}{"…" if len(n["text"]) > 400 else ""}</li>' for n in notes)
        others = [t for t, s_ in json.loads(r['targets'])] if r and not weak else []
        also = ', '.join(t.split(':', 1)[1] for t in others if t != new_pid)
        nv = nav.get(num, {})
        rw = json.loads(r['rewrite']) if r and r.get('rewrite') else None
        hm = json.loads(r['heading_match']) if r and r.get('heading_match') else None
        how = (f"{round(r['kept'] * 100)}% of the old section's phrases are found in the new Act" if r and r.get('kept') else '')
        if hm:
            how = f"paired by its heading (the same words in both Acts); {round(r['kept'] * 100)}% of its phrases are found in the new Act"
        elif rw and r.get('label') == 'rewritten':
            how = f"matched on vocabulary (cosine {rw['cosine']}) and heading (overlap {rw['heading']}), since few phrases survive"
        lab = align.shown_label(r) if r else ('not_found')
        weak_note = ''
        if weak and q and nv.get('verdict') == 'weak_agree':
            lab = 'little_kept'
            weak_note = (f'<div class="callout" style="margin:8px 0"><b>Little of the wording survives.</b> The closest wording is in section {html.escape(q["num"])}, '
                         'which is also where the CBDT draft points; too little of the old text is there to call it a match by wording alone. '
                         'The part shown on the right is the closest; read it with the draft\'s reference above.</div>')
        elif weak and q:
            weak_note = (f'<div class="callout terra" style="margin:8px 0"><b>No counterpart shown.</b> The closest wording is in section {html.escape(q["num"])}, '
                         + ('but it is wording another old section owns more strongly' if weak == 'shared' else 'but too little of the text survives there')
                         + '; it is shown on the right for comparison only. Check the CBDT draft mapping above and the 2025 text.</div>')
        rul = ruling_block(c, 'a61', num, f'section {num} of the 1961 Act')
        rul_new = ruling_block(c, 'a25', q['num'], f'section {q["num"]} of the 2025 Act', compact=True) if q and not weak else ''
        target = ('section ' + html.escape(q['num'])) if q and not weak else '—'
        side = (('s.' + html.escape(q['num']) + ' · ' + html.escape(q['heading']) + html.escape(part)) if q else 'no counterpart found')
        if weak and q:
            side = 'closest wording, s.' + html.escape(q['num']) + ' · ' + html.escape(q['heading']) + html.escape(part)
        cols = f"""<div class="cols"><div><div class="kicker" style="margin-bottom:6px">Income-tax Act, 1961 · s.{html.escape(num)}</div>{da}</div>
<div><div class="kicker" style="margin-bottom:6px">Income-tax Act, 2025 · {side}</div>{dbb}</div></div>
<p class="meta"><del>struck</del> words are not in the new text; <ins>highlighted</ins> words are new. Cross-reference numbers changed throughout, so they show as changes.</p>"""
        if ch.get('collapse'):
            cols = f'<details><summary>Old and new text, word by word</summary>{cols}</details>'
        cards.append(f"""
<div class="card" id="s{html.escape(num)}">
<div class="kicker">1961 section {html.escape(num)} → 2025 {target}</div>
<h2>{html.escape(p['heading'])}</h2>
<p>{chip(lab)} <span class="meta">{html.escape(how)}{(' · also in ' + html.escape(also)) if also else ''}</span></p>
<p class="meta">CBDT draft mapping: <span class="mono">{html.escape(nv.get('draft', '—'))}</span> · {html.escape(VERDICT.get(nv.get('verdict', ''), ''))}</p>
{shared_note(r, q, nv) if not weak else ''}{weak_note}
{cols}
{('<details><summary>Amendment history of the old section (' + str(len(notes)) + ' footnotes)</summary><ul>' + hist + '</ul></details>') if notes else ''}
{rul}{rul_new}
</div>""")
    counts = _counts(c)
    n_cite = sum(c.execute("SELECT COUNT(*) FROM ruling_cite WHERE act='a61' AND num=?", (n.replace('-', ''),)).fetchone()[0] for n in nums)
    dest = ', '.join(f's.{k} ({v})' for k, v in where.most_common() if k != '—')
    toc = ' · '.join(f'<a href="#s{html.escape(n)}" class="mono">{html.escape(n)}</a>' for n in nums)
    body = f"""<div class="kicker">Chapter study</div><h1>{html.escape(ch['title'])}</h1><p class="thesis">{html.escape(ch['thesis'])}</p>
<p class="meta">{len(nums)} sections of the 1961 Act. Where their text is now: {html.escape(dest)}{f"; no counterpart shown for {where['—']}" if where.get('—') else ''}.
Rulings and orders in the corpus citing them: {n_cite:,}.</p>
<p class="meta">{toc}</p>
{CAVEATS}
<div class="callout terra">{ch['note']}</div>
{''.join(cards)}
<p class="meta">Sources: Income-tax Act, 1961 and Income-tax Act, 2025, each as amended by the Finance Act, 2026 (incometaxindia.gov.in prints);
CBDT navigator for the February 2025 draft Bill; rulings from the TeraBharat corpus ({counts['citations']:,} citations of either Act).
Built {html.escape(c.execute("SELECT v FROM meta WHERE k='built'").fetchone()[0])}.</p>"""
    return page(
        f'Setu — {ch["title"]}',
        body,
        ch['search'],
        slug=f'{slug}.html',
        desc=f'{ch["title"]}: word-by-word comparison between India\'s Income-tax Act, 1961 and Income-tax Act, 2025, with amendment history and Supreme Court / High Court citations.',
    )


def _matching_text(src25: str, prov, new_pid: str, pair: dict, whole: bool) -> tuple[str, str]:
    """The part of the new provision that carries the old text: the units it was paired with. A table row replaces the
    whole table when the row was matched; the whole provision when it was rewritten or every unit matched."""
    units = prov.units
    keep = [i for i in range(len(units)) if f'{new_pid}|{i}' in pair]
    kids = defaultdict(list)
    for i, u in enumerate(units):
        if u.parent is not None:
            kids[u.parent].append(i)
    out = []
    for i in keep:
        if units[i].parent is not None and units[i].parent in keep:
            continue          # shown through its parent, unless the parent is replaced below
        if i in kids:
            rows = [k for k in kids[i] if k in keep or pair.get(f'{new_pid}|{k}', 0) >= 0.10]
            if rows:
                out.extend(sorted(set([kids[i][0]] + rows)))   # the table's opening words, then the matched rows
                continue
        out.append(i)
    out = sorted(set(out))
    if whole or not out or (len(out) >= len(units) and not kids):
        return parse.provision_text(src25, prov), ''
    lab = ', '.join(f'({units[i].label})' if units[i].label else 'the opening' for i in out)
    return '\n'.join(parse.unit_text(src25, units[i]) for i in out), f' · showing {lab}, the part that matches'


def ruling_block(c, act: str, num: str, what: str, compact: bool = False) -> str:
    rs = [dict(r) for r in c.execute('SELECT * FROM ruling_cite WHERE act=? AND num=? ORDER BY court, date DESC, title', (act, num.replace('-', '')))]
    if not rs:
        return '' if compact else f'<p class="meta">No rulings in the corpus cite {html.escape(what)}.</p>'
    by = Counter(r['court'] or 'other documents' for r in rs)
    named = [r for r in rs if r['court'] in rulings.NAMED_COURTS]
    named.sort(key=lambda r: (r['court'] != 'Supreme Court', -int(rulings.year_of(r) or 0), r.get('text_date') or r['date'] or '', r['title']))
    summary = ', '.join(f'{n:,} {k}' for k, n in by.most_common())
    if compact:
        items = ''.join(_ruling_li(r) for r in named[:8])
        return f'<h3>Already citing the new section</h3><p class="meta">{len(rs)} documents ({html.escape(summary)}).</p><ul>{items}</ul>'
    items = ''.join(_ruling_li(r) for r in named[:40])
    more = f'<p class="meta">… and {len(named) - 40:,} more named rulings (full list in the database).</p>' if len(named) > 40 else ''
    itat = by.get('ITAT', 0)
    return (f'<h3>Rulings citing {html.escape(what)}</h3><p class="meta">{len(rs):,} documents: {html.escape(summary)}.'
            f'{" Tribunal orders are counted, not named." if itat else ""}</p>'
            f'<details><summary>Supreme Court and High Court rulings ({len(named):,})</summary><ul>{items}</ul>{more}</details>')


PAN_RE = re.compile(r'\b[A-Z]{5}\d{4}[A-Z]\b')


def _scrub_pan(s: str) -> str:
    return PAN_RE.sub('[PAN redacted]', s)


def _ruling_li(r) -> str:
    t = _scrub_pan(re.sub(r'^(Supreme Court|Bombay High Court|High Court)\s+—\s+', '', r['title'] or ''))
    yr = r.get('text_date') or rulings.year_of(r)   # a full date when read from the judgment itself
    q = f'<div class="meta">“…{html.escape(_scrub_pan(r["quote"][:260]))}…”</div>' if r.get('quote') else ''
    link = f'<a href="{html.escape(r["url"])}" rel="noopener">{html.escape(t[:140] or r["sha"][:10])}</a>' if r['url'] else html.escape(t[:140])
    return f'<li><span class="mono">{html.escape(r["court"])}{(" " + yr) if yr else ""}</span> · {link}{q}</li>'


def shared_note(r: dict, q, nv: dict) -> str:
    if not (r.get('shared_with') and q):
        return ''
    other, new = html.escape(r['shared_with'].split(':', 1)[1]), html.escape(q['num'])
    if nv.get('verdict') in ('differ', 'setu_none'):
        return (f'<div class="callout terra" style="margin:8px 0"><b>Weak match.</b> The text in common is wording that old section {other} also uses, '
                f'and new section {new} mainly carries section {other}. The CBDT draft mapping points elsewhere; treat this pairing as doubtful.</div>')
    return f'<p class="meta">New section {new} also carries old section {other} (more of its text comes from there).</p>'
