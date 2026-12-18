"""Rulings that cite a section of either Act, from Distill's Library citation map, with the exact citation in the text.

The Library decides which Act a citation belongs to (its own heuristics); Setu keeps the quote and its offsets in
the ruling's text so a reader can check it. Only Supreme Court and High Court rulings are listed by name in pages
meant for others; tribunal (ITAT) orders are counted, never named (their anonymisation is not yet reliable).
"""
from __future__ import annotations
from collections import defaultdict
import re

from . import text as T

VERSION = 2   # 2: judgment dates read from the text when the Library has none (date_from_text)
NAMED_COURTS = ('Supreme Court', 'Bombay HC', 'High Court')
ACTS = {'it1961': 'a61', 'it2025': 'a25'}


def key_num(key: str) -> str:
    """Library key ('s80IA', 's148A') -> section number without hyphens ('80IA', '148A')."""
    return key[1:] if key.startswith('s') else key


def collect() -> list[dict]:
    agg: dict = {}
    with T.library() as c:
        for r in c.execute("SELECT src, act, key, raw FROM cites WHERE kind='section' AND act IN ('it1961','it2025')"):
            k = (r['src'], ACTS[r['act']], key_num(r['key']))
            a = agg.get(k)
            if a is None:
                agg[k] = a = dict(sha=r['src'], act=k[1], num=k[2], n=0, raw=r['raw'])
            a['n'] += 1
    meta = T.doc_meta({k[0] for k in agg})
    out = []
    for a in agg.values():
        m = meta.get(a['sha'], {})
        a.update(court=m.get('court') or '', date=m.get('date') or '', title=m.get('title') or '', url=m.get('url') or '')
        out.append(a)
    return out


def locate(rows: list[dict], courts=NAMED_COURTS) -> int:
    """Add start/end/quote for the first occurrence of each citation in the ruling's text (named courts only)."""
    by_doc = defaultdict(list)
    for r in rows:
        if r['court'] in courts:
            by_doc[r['sha']].append(r)
    found = 0
    for sha, rs in by_doc.items():
        try:
            txt = T.distill_text(sha)
        except OSError:
            continue
        dated = None if any(r['date'] for r in rs) else date_from_text(txt)
        for r in rs:
            if dated:
                r['text_date'], r['date_start'], r['date_end'] = dated
            i = txt.find(r['raw'])
            if i < 0:
                continue
            r['start'], r['end'] = i, i + len(r['raw'])
            a, b = max(0, i - 160), min(len(txt), i + len(r['raw']) + 160)
            r['quote'] = re.sub(r'\s+', ' ', txt[a:b]).strip()
            found += 1
    return found


def year_of(r: dict) -> str:
    m = (re.search(r'(19|20)\d\d', r.get('date') or '') or re.search(r'(19|20)\d\d', r.get('text_date') or '')
         or re.search(r'\((19|20)\d\d\)|\[(19|20)\d\d\]', r.get('title') or ''))
    return re.search(r'(19|20)\d\d', m.group(0)).group(0) if m else ''


MONTHS = {m: i for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september',
                                      'october', 'november', 'december'], 1)}
_MON = r'(January|February|March|April|May|June|July|August|September|October|November|December)'
_DAY = r'(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:day\s+of\s+)?'
_WORDY = _DAY + _MON + r',?\s*(\d{4})'                      # 7TH FEBRUARY, 2013 / 5 th AUGUST, 2016 / 19th July, 2005
_US = _MON + r'\s+(\d{1,2})\s*,\s*(\d{4})'                    # March 5, 2019 (Supreme Court: "NEW DELHI; MARCH 05, 2019")
_NUM = r'(\d{1,2})[./-](\d{1,2})[./-](\d{4})'               # 12.03.2021 / 12/03/2021
LABELLED = re.compile(r'(?im)^[ \t]*(?:(?:(?:judgment|order)\s+)?(?:pronounced\s+on|date\s+of\s+(?:pronouncement|judgment|order|decision))\s*[:;.\-–]*'
                      r'|(?:dated|date)\s*[:\-–]+)\s*(?:' + _WORDY + r'|' + _NUM + r'|' + _US + r')')
# at the start of a line, and "Dated"/"Date" only with a colon ("DATED : 7TH FEBRUARY, 2013"): not "order dated 28 June 2006"
SCR_HEAD = re.compile(r'(?im)^[ \t]*' + _US + r'\.?[ \t]*$')   # Supreme Court Reports: "DECEMBER 2, 1997" alone under the parties
SC_END = re.compile(r'new\s+delhi\s*[;,.]?\s*(?:' + _US + r'|' + _WORDY + r'|' + _NUM + r')', re.I)


def _iso(g) -> str | None:
    """From the groups of LABELLED / SC_END (wordy day-month-year, numeric d.m.y, or month-day-year) to YYYY-MM-DD."""
    g = list(g)
    try:
        if g[0] and g[1]:            # wordy
            d, m, y = int(g[0]), MONTHS[g[1].lower()], int(g[2])
        elif g[3]:                   # numeric
            d, m, y = int(g[3]), int(g[4]), int(g[5])
        elif g[6]:                   # month day, year
            m, d, y = MONTHS[g[6].lower()], int(g[7]), int(g[8])
        else:
            return None
    except (KeyError, ValueError, TypeError):
        return None
    if not (1 <= d <= 31 and 1 <= m <= 12 and 1950 <= y <= 2026):
        return None
    return f'{y:04d}-{m:02d}-{d:02d}'


def date_from_text(txt: str) -> tuple[str, int, int] | None:
    """The date a judgment was given, read from its own text, with the offsets of the words read.

    Order of trust: 'Pronounced on ...' (a judgment reserved earlier is dated by its pronouncement), then a labelled
    'Dated'/'Date' at the start of a line in the opening 5,000 characters (Bombay High Court orders: 'DATED : 7TH
    FEBRUARY, 2013'), then a date alone on a line in the first 1,500 (Supreme Court Reports: 'DECEMBER 2, 1997'), then
    the sign-off 'NEW DELHI; MARCH 05, 2019' in the last 3,000. Dates inside sentences ('notice dated ...') are not taken.
    """
    head = txt[:5000]
    best = None
    for m in LABELLED.finditer(head):
        iso = _iso(m.groups()[:6] + m.groups()[6:9]) if len(m.groups()) >= 9 else None
        if not iso:
            continue
        rank = 0 if 'pronounced' in m.group(0)[:40].lower() else 1   # 'JUDGMENT PRONOUNCED ON :' too
        if best is None or rank < best[0]:
            best = (rank, iso, m.start(), m.end())
            if rank == 0:
                break
    if best:
        return best[1], best[2], best[3]
    for m in SCR_HEAD.finditer(txt[:1500]):
        iso = _iso((None, None, None, None, None, None) + m.groups())
        if iso:
            return iso, m.start(), m.end()
    tail_at = max(0, len(txt) - 3000)
    found = None
    for m in SC_END.finditer(txt, tail_at):
        g = m.groups()
        iso = _iso((g[3], g[4], g[5], g[6], g[7], g[8], g[0], g[1], g[2]))   # SC_END: month-day-year, wordy, numeric
        if iso:
            found = (iso, m.start(), m.end())
    return found
