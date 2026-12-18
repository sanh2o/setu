"""The CBDT navigator: a table mapping 1961 provisions to the February 2025 draft Income-tax Bill.

Source: "New Bill 2025 Navigator_V4.xlsx" printed to PDF (13 Feb 2025), held in Crawl as sha 55f4515a9e...
It maps to the *draft* Bill, which was withdrawn; the enacted Act (30 of 2025) came from the No. 2 Bill of
August 2025. So a row here is a hint, not ground truth: where it disagrees with the enacted text, Setu lists the
case and shows both.

Layout (pdftotext -layout): three columns. The old reference sits at the left (column < 24), the heading after it,
the draft reference at the right (column >= 90). A long right-hand cell is printed over several lines, vertically
centred on its row, so its first line can sit *above* the row's own line ("393(1)[Table: S.No. 5(i)]," above
"193  Interest on Securities.", "393(4)[Table: S.No. 6]" below). Lines holding only right-hand text are attached
to the nearest row; a tie goes to the row below when the fragment ends with "," or "&" (the cell continues down).
"""
from __future__ import annotations
import re

from . import text as T

VERSION = 2   # 2: multi-line right-hand cells; every target of a row, not only the first; schedule rows
OLD = re.compile(r'^\d{1,3}(?:-?[A-Z]{1,5})?(?:\s?\([^)]{1,12}\))*(?:\s?\(?[A-Za-z]+\)?)?$')
OLD_AT = re.compile(r'^\s{0,12}(\d{1,3}(?:-?[A-Z]{1,5})?(?:\([^)\s]{1,12}\))*(?:\s?\((?:Proviso|Explanation)[^)]*\))?)\.?(?=\s{2,}|\s*$|\d)')
RIGHT_COL = 90
DROPPED = ('Redundant', 'Omitted', 'Repealed')


def _right(line: str) -> str:
    """The text in the right-hand column of a line ('' if none)."""
    m = None
    for m_ in re.finditer(r'\s{2,}(\S)', line):
        if m_.start(1) >= RIGHT_COL:
            m = m_
            break
    if m is None:
        return line.strip() if (len(line) - len(line.lstrip())) >= RIGHT_COL else ''
    return line[m.start(1):].strip()


def rows() -> list[dict]:
    lay = T.layout_text(T.SOURCES['nav']).replace('\x0c', '')
    return parse_rows(lay)


def parse_rows(lay: str) -> list[dict]:
    lines = lay.split('\n')
    heads, frags = [], []           # (line index, old ref, heading, right text) / (line index, right-only text)
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s.startswith(('Section Mapping', 'Section Number', 'Income-tax Act, 1961', 'Page ')) or s == 'draft':
            continue
        m = OLD_AT.match(line)
        if m and OLD.match(m.group(1).replace(' ', '')):
            right = _right(line)
            mid = line[m.end():len(line) - len(right) if right and line.rstrip().endswith(right) else len(line)].strip()
            heads.append([i, m.group(1).replace(' ', ''), mid, [right] if right else []])
        else:
            right = _right(line)
            if right and (len(line) - len(line.lstrip())) >= RIGHT_COL - 10:
                frags.append((i, right))
    for i, txt in frags:
        # nearest row above and below
        above = max((h for h in heads if h[0] < i), key=lambda h: h[0], default=None)
        below = min((h for h in heads if h[0] > i), key=lambda h: h[0], default=None)
        da = i - above[0] if above else 1e9
        db = below[0] - i if below else 1e9
        to_below = db < da or (db == da and txt.rstrip().endswith((',', '&')))
        h = below if to_below else above
        if h is None:
            continue
        if to_below:
            h[3].insert(0, txt)
        else:
            h[3].append(txt)
    out = []
    for i, old, head, parts in heads:
        new = re.sub(r'\s+', ' ', ' '.join(parts)).strip()
        if not new:
            continue
        out.append(dict(line=i + 1, old_ref=old, old_base=old_base(old), heading=head, new_ref=new,
                        new_base=(new_bases(new) or [new.split()[0]])[0], new_all=new_bases(new), sched_row=sched_row(new)))
    return out


def old_base(ref: str) -> str:
    return re.match(r'\d{1,3}(?:-?[A-Z]{1,5})?', ref).group()


def new_bases(ref: str) -> list[str]:
    """Every 2025 section or schedule a draft reference names, in order: '393(1)[Table: S.No. 5(i)], 393(4)[...]' -> ['393'];
    '29, 30, 31, 32' -> all four; 'Schedule II(Table: S. No. 1)' -> ['Sch-II']; 'Redundant' -> []."""
    s = re.sub(r'\[\s*Table[^\]]*\]?', ' ', ref)            # '[Table: S.No. 5(ii) & 5(iii)]' (may hold parentheses)
    s = re.sub(r'\(\s*Table[^)]*\)?', ' ', s)                # '(Table: S. No. 1)'
    out = []
    for m in re.finditer(r'Schedule\s+([IVXL]+)\b|(?<![\w(.])(\d{1,3}[A-Z]?)(?![\w)])', s):
        b = f'Sch-{m.group(1)}' if m.group(1) else m.group(2)
        if b not in out:
            out.append(b)
    return out


def new_base(ref: str) -> str:
    b = new_bases(ref)
    return b[0] if b else (ref.split()[0] if ref else '')


def sched_row(ref: str) -> str:
    """'Schedule III(Table: S. No. 8)' -> '8' (the draft's row; only when the reference is a schedule)."""
    m = re.search(r'Schedule\s+[IVXL]+\s*\(\s*Table\s*:?\s*S\.?\s*No\.?\s*(\d{1,3})', ref)
    return m.group(1) if m else ''


def compare(nav: list[dict], sm: dict, see: dict | None = None, omitted25: set | None = None) -> list[dict]:
    """One verdict per old section named in the navigator (its own row, or its first sub-row).

    see: 2025 schedule -> its operative section ('Sch-VIII' -> '12'), so a pairing to the schedule agrees with a draft
    pointing at the section and the other way round. omitted25: 2025 sections omitted since (Finance Act, 2026).
    """
    see, omitted25 = see or {}, omitted25 or set()
    first: dict[str, list] = {}
    for r in nav:
        if r['old_ref'] == r['old_base'] or r['old_base'] not in first:
            first.setdefault(r['old_base'], []).append(r)
    out = []
    for b, rs in first.items():
        own = [r for r in rs if r['old_ref'] == r['old_base']] or rs[:1]
        news = []
        for r in own:
            for n in r.get('new_all') or [r['new_base']]:
                if n not in news:
                    news.append(n)
        dropped = any(w in r['new_ref'] for r in own for w in DROPPED)
        draft = [n for n in news if n not in DROPPED]
        ours = sm.get(f'a61:{b}')
        def norm(q):
            return {q, see[q]} if q in see else {q}
        if ours is None:
            verdict = 'old_not_in_text'
        elif not draft:
            verdict = 'draft_dropped' if dropped or not news else 'draft_unread'
        elif ours.get('weak') and ours['primary']:
            cl = norm(ours['primary'].split(':', 1)[1])
            if any(cl & norm(d) for d in draft):
                verdict = 'weak_agree'
            elif all(d in omitted25 for d in draft):
                verdict = 'draft_target_omitted'
            else:
                verdict = 'setu_weak'
        else:
            prim = ours['primary'].split(':', 1)[1] if ours['primary'] and not ours.get('weak') else None
            tg = set()
            for q, _ in ours['targets']:
                tg |= norm(q.split(':', 1)[1])
            first_d = norm(draft[0])
            if prim and norm(prim) & first_d:
                verdict = 'agree'
            elif prim and (norm(prim) & set(draft) or any(norm(prim) & norm(d) for d in draft)):
                verdict = 'agree_secondary'
            elif all(d in omitted25 for d in draft):
                verdict = 'draft_target_omitted'
            elif prim is None:
                verdict = 'setu_none'
            elif tg & set(draft):
                verdict = 'agree_secondary'
            else:
                verdict = 'differ'
        setu = ours['primary'].split(':', 1)[1] if ours and ours['primary'] and not ours.get('weak') else ''
        closest = ours['primary'].split(':', 1)[1] if ours and ours['primary'] and ours.get('weak') else ''
        out.append(dict(old=b, draft=' · '.join(r['new_ref'] for r in own), draft_line=own[0]['line'], setu=setu, closest=closest,
                        verdict=verdict))
    return out


def unit_checks(nav: list[dict], unit_best: dict) -> list[dict]:
    """Clause-level check where the draft names a schedule row ('10(5)' -> 'Schedule III(Table: S. No. 8)').

    unit_best: old unit key ('a61:10|(5)') -> the new unit Setu paired it with ('a25:Sch-III|row 8'), or None.
    """
    out = []
    for r in nav:
        if not r.get('sched_row') or not r['new_all'] or not r['new_all'][0].startswith('Sch-'):
            continue
        m = re.match(r'(\d{1,3}(?:-?[A-Z]{1,5})?)\(([0-9]{1,3}[A-Z]{0,4})\)', r['old_ref'])
        if not m:
            continue
        key = f'a61:{m.group(1)}|({m.group(2)})'
        want = f"a25:{r['new_all'][0]}|row {r['sched_row']}"
        got = unit_best.get(key, 'missing')
        verdict = 'agree' if got == want else ('no_unit' if got == 'missing' else ('setu_none' if got is None else
                  ('same_schedule' if got.split('|')[0] == want.split('|')[0] else 'differ')))
        out.append(dict(old_unit=key, draft_unit=want, setu_unit=got if got != 'missing' else '', verdict=verdict, line=r['line']))
    return out
