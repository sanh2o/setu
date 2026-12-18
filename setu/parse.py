"""Split an Act into provisions (sections, schedules) and units (sub-sections, clauses of a definitions section).

Input: the text Distill extracted from the incometaxindia.gov.in print of the Act. Every provision, unit and footnote
keeps exact character offsets into that string, so a page can quote it and a check can re-verify the quote.

The print's layout:
- every page starts with "Income Tax Department" / "Ministry of Finance, Government of India" and some end with
  "Downloaded/Printed on ..." / "Page n of m": boilerplate, skipped;
- a section is a heading line ("Income escaping assessment.") followed by "147. If any income ...";
- footnotes sit at the bottom of a page after a blank line ("74. Ins. by Act No. 4 of 2026, w.r.e.f. 1-4-2021.")
  and are referred to in the body by markers such as "76[not being less than ...]";
- schedules follow the sections ("SCHEDULE II" in the 2025 Act, "THE SECOND SCHEDULE" in the 1961 Act).
"""
from __future__ import annotations
from dataclasses import dataclass, field
import re

from . import text as T

VERSION = 3   # 2: "94 ." (space before the full stop); 3: schedules split into table rows, "[See section N]", "443.[***]" omitted

BOILER = re.compile(r'^(?:Income Tax Department|Ministry of Finance, Government of India|Downloaded/Printed on .*|Page \d+ of \d+)\s*$')
PAGE_START = re.compile(r'^Income Tax Department\s*$')
PAGE_END = re.compile(r'^Downloaded/Printed on .*$')
MARK = r'(?:\d+[a-z]?\s?\[|\[)?'   # a footnote marker ("75[", "75 [") or a bare "[" (Finance Act 2026 insertions)
SEC = re.compile(r'^' + MARK + r'(\d{1,3}(?:-?[A-Z]{1,5})?) ?\.(?:\s+|\xad|(?=\d+[a-z]?\[|[\[(A-Z]))(\S.*)$')   # "94 . (1)" occurs in the 2025 print
FOOT_START = re.compile(r'^(?:(\d+[a-z]?)\.\s+\S|\*\s*\S)')
FOOT_WORDS = re.compile(r'\b(?:Ins|Subs?|Omit|omtt)\.|\b(?:Omitted|Inserted|Substituted|Re-?numbered|Renumbered)\s+by\b|\bAssented\b|Act No\.|w\.\s?r?\.?\s?e\.\s?f\.')
CHAPTER = re.compile(r'^\[?' + MARK + r'CHAPTER\s+([IVXL]+(?:-?[A-Z]{1,3})?)\s*\]?\s*$')
SCHED_25 = re.compile(r'^\[?' + MARK + r'SCHEDULE\s+([IVXL]+)\s*\]?\s*$')
SCHED_61 = re.compile(r'^\[?' + MARK + r'THE\s+([A-Z]+)\s+SCHEDULE\s*\]?\s*$')
OMITTED_STARS = re.compile(r'(?:\d+[a-z]?\s?)?\[\*+\]\s*\.?')   # "443.9[***]": omitted by the Finance Act, 2026
SEE = re.compile(r'\[?\s*See\s+sections?\s+(\d{1,3}(?:-?[A-Z]{1,5})?)')
ROW = re.compile(r'^\s{0,3}(\d{1,3})\.\s+(\S.*)$')            # a table row or numbered paragraph at the left margin (layout text)
SUBROW = re.compile(r'^\s{6,20}\(([ivx]{1,5})\)\s+(\S.*)$')           # a sub-row "(ii)" of a section table (layout text)
TABLE_LINE = re.compile(r'^\s*TABLE\s*$', re.I)
ROMANS = ['i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii', 'xiii', 'xiv', 'xv']
PART_LINE = re.compile(r'^\s*PART\s+([A-Z]{1,2})\b')
PART = re.compile(r'^[A-Z]{1,2}\.\s*—')   # part headings inside a chapter: "D.—Special provisions ..."
AS_UNDER = re.compile(r'\bas under\s*:?', re.I)
CLOSE_QUOTE = re.compile(r"['’\"”]\s*\.?\s*\]?\s*$")
SUBSEC = re.compile(r'^' + MARK + r'\((\d{1,3}[A-Z]{0,4})\)(?:\s+\S|\()')
WRAP_TAIL = re.compile(r'(?:sub-section|sub-sections|clause|clauses|sub-clause|section|sections|and|or|of|under|in|to|with|by|,|the)\s*$', re.I)
ORDINAL = {w: i for i, w in enumerate('FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH ELEVENTH TWELFTH THIRTEENTH FOURTEENTH FIFTEENTH'.split(), 1)}
ROMAN = {'I': 1, 'V': 5, 'X': 10, 'L': 50}


def roman(s: str) -> int:
    n = 0
    for a, b in zip(s, s[1:] + ' '):
        v = ROMAN[a]
        n += -v if ROMAN.get(b, 0) > v else v
    return n


@dataclass
class Line:
    i: int          # line number (0-based)
    start: int      # offset of first char
    end: int        # offset after last char (newline excluded)
    s: str          # the line text
    kind: str = ''  # '', 'blank', 'boiler', 'foot'
    page: int = 0


@dataclass
class Unit:
    label: str
    lines: list = field(default_factory=list)
    parent: int | None = None   # a table row: index of the unit (whole schedule or sub-section) that also holds its text

    @property
    def start(self): return self.lines[0].start

    @property
    def end(self): return self.lines[-1].end


@dataclass
class Provision:
    act: str
    num: str
    kind: str                 # 'section' | 'schedule'
    heading: str
    chapter: str
    chapter_title: str
    start: int
    end: int = 0
    lines: list = field(default_factory=list)   # body lines (no boilerplate, footnotes or blanks)
    units: list = field(default_factory=list)
    footnotes: list = field(default_factory=list)  # (num, start, end, text)
    status: str = 'in_force'
    order: int = 0
    see: str = ''             # a schedule's operative section ("[See section 11]" -> '11')

    @property
    def pid(self): return f'{self.act}:{self.num}'


def split_lines(text: str) -> list[Line]:
    out, pos, page = [], 0, 0
    for i, s in enumerate(text.split('\n')):
        ln = Line(i, pos, pos + len(s), s.rstrip())
        if PAGE_START.match(ln.s):
            page += 1
        ln.page = page
        if not ln.s.strip():
            ln.kind = 'blank'
        elif BOILER.match(ln.s.strip()) or re.fullmatch(r'\d+[a-z]?\s*\[?', ln.s.strip()):
            ln.kind = 'boiler'   # page furniture, or a footnote marker printed on a line of its own ("74")
        out.append(ln)
        pos += len(s) + 1
    # Footnote zones: from a footnote-looking line that follows a blank line to the end of the page. A footnote that
    # quotes the earlier wording ("... read as under :" then '...') can run onto the next page; the zone then continues
    # there until the line that closes the quotation.
    in_zone, quoting, spill, after_spill = False, False, False, False
    for k, ln in enumerate(out):
        if ln.kind == 'boiler':
            if in_zone and quoting:
                spill = True
            in_zone = False
            continue
        if ln.kind == 'blank':
            continue
        if spill:
            ln.kind = 'foot'
            if CLOSE_QUOTE.search(ln.s):
                spill = quoting = False
                after_spill = True
            continue
        if after_spill:   # a page that starts with a footnote's continuation may hold only footnotes
            after_spill = False
            if FOOT_START.match(ln.s) and (ln.s.startswith('*') or FOOT_WORDS.search(ln.s[:200])):
                in_zone = True
        if not in_zone and k and out[k - 1].kind == 'blank' and FOOT_START.match(ln.s) and (ln.s.startswith('*') or FOOT_WORDS.search(ln.s[:200])) and not _looks_like_section(out, k):
            in_zone = True
        if in_zone:
            ln.kind = 'foot'
            if re.match(r'^(\d+[a-z]?)\.\s', ln.s):
                quoting = False
            if AS_UNDER.search(ln.s):
                quoting = True
                tail = ln.s[AS_UNDER.search(ln.s).end():]
                if CLOSE_QUOTE.search(tail) and len(tail.strip()) > 3:
                    quoting = False
            elif quoting and CLOSE_QUOTE.search(ln.s):
                quoting = False
    return out


def _prev_content(lines, k):
    j = k - 1
    while j >= 0 and lines[j].kind in ('blank', 'boiler'):
        j -= 1
    return j


def _is_heading(s: str, relaxed: bool = False) -> bool:
    s = s.strip()
    if not s or len(s) > 260 or SEC.match(s) or SUBSEC.match(s):
        return False
    if s.startswith(('(', 'Provided', 'Explanation')):
        return False
    if s.startswith(('"', '“')) and len(s) > 120:
        return False
    if relaxed:   # no closing full stop (e.g. "Special provision for minimum alternate tax ..."): short and capitalised
        return len(s) < 150 and (s[0].isupper() or s[0] in '"“[') and not re.search(r'[,;—-]$|\b(?:of|and|or|the|to|in|for|by|under|with)$', s)
    return bool(re.search(r'[.:]\]?$|\.\s*\]$', s)) and (len(s) < 160 or s.endswith('.'))


def _looks_like_section(lines, k) -> bool:
    j = _prev_content(lines, k)
    return bool(SEC.match(lines[k].s)) and j >= 0 and lines[j].kind == '' and _is_heading(lines[j].s) and not FOOT_WORDS.search(lines[k].s[:60])


def _heading_lines(lines, j):
    """The heading ends at line j; take up to two earlier lines that continue it (no terminal punctuation before them)."""
    first = j
    for _ in range(2):
        p = _prev_content(lines, first)
        if p < 0 or lines[p].kind:
            break
        t = lines[p].s.strip()
        if re.search(r'[.:;\]—)"”\'’]$', t) or t.startswith('(') or CHAPTER.match(t) or t.isupper() or len(t) > 200 or PART.match(t):
            break
        first = p
    return first


def parse_act(act: str, text: str, layout: str | None = None) -> tuple[list[Provision], dict]:
    lines = split_lines(text)
    provs: list[Provision] = []
    seen: dict[str, Provision] = {}
    stats = {'duplicates': [], 'rejected': [], 'lines': len(lines), 'foot_lines': sum(1 for l in lines if l.kind == 'foot')}
    last_key = None
    chapter, chapter_title = '', ''
    cur: Provision | None = None
    in_schedules = False
    sched_re = SCHED_25 if act == 'a25' else SCHED_61

    def close(p):
        if p and p.lines:
            p.end = p.lines[-1].end

    k = 0
    while k < len(lines):
        ln = lines[k]
        if ln.kind:
            k += 1
            continue
        s = ln.s.strip()
        m_ch = CHAPTER.match(s)
        if m_ch:
            close(cur)
            cur = None
            in_schedules = False
            chapter = m_ch.group(1)
            last_key = None
            title = []
            j = k + 1
            while j < len(lines) and (lines[j].kind or (lines[j].s.strip().isupper() and not SEC.match(lines[j].s))):
                if not lines[j].kind:
                    title.append(lines[j].s.strip())
                j += 1
            chapter_title = ' '.join(title)
            k = j
            continue
        m_sc = sched_re.match(s)
        if m_sc:
            close(cur)
            num = m_sc.group(1)
            num = f'Sch-{num}' if act == 'a25' else f'Sch-{_roman_of(ORDINAL.get(num, 0))}'
            in_schedules = True
            cur = Provision(act, num, 'schedule', s.strip('[]'), 'Schedules', '', ln.start, order=len(provs))
            if num in seen:
                stats['duplicates'].append(num)
                cur = None
            else:
                seen[num] = cur
                provs.append(cur)
            k += 1
            continue
        if not in_schedules:
            m = SEC.match(ln.s)
            j = _prev_content(lines, k)
            ok = False
            if m and j >= 0 and lines[j].kind == '' and not FOOT_WORDS.search(m.group(2)[:30] if not m.group(2).startswith('[') else ''):
                key = num_key(m.group(1))
                # numbers rise within a chapter (tables inside sections number their rows 1., 2., ...)
                # (the print is not always in order: 1961 section 150 comes before 149)
                rising = m.group(1) not in seen and (last_key is None or last_key[0] - 5 <= key[0] <= last_key[0] + 15)
                if _is_heading(lines[j].s):
                    ok = rising
                elif _is_heading(lines[j].s, relaxed=True):
                    ok = m.group(1) not in seen and last_key is not None and key > last_key and key[0] <= last_key[0] + 1
                if m and not ok and _is_heading(lines[j].s, relaxed=True):
                    stats['rejected'].append((k, m.group(1)))
            if ok:
                last_key = num_key(m.group(1))
                close(cur)
                if cur and cur.lines and cur.lines[-1].i == j:   # the heading line was taken as body of the previous one
                    cur.lines.pop()
                    close(cur)
                h0 = _heading_lines(lines, j)
                if cur:
                    while cur.lines and cur.lines[-1].i >= h0:
                        cur.lines.pop()
                    close(cur)
                heading = ' '.join(lines[x].s.strip() for x in range(h0, j + 1) if not lines[x].kind)
                num = m.group(1)
                p = Provision(act, num, 'section', heading, chapter, chapter_title, lines[h0].start, order=len(provs))
                body = m.group(2)
                if re.match(r'^\[?\s*Omitted\b', body) or re.match(r'^\[Omitted', body) or OMITTED_STARS.fullmatch(body.strip()):
                    p.status = 'omitted'
                if num in seen:
                    stats['duplicates'].append(num)
                    cur = None
                    k += 1
                    continue
                seen[num] = p
                provs.append(p)
                cur = p
                cur.lines.append(ln)
                k += 1
                continue
        if cur is not None:
            cur.lines.append(ln)
        k += 1
    close(cur)
    for p in provs:
        p.units = split_units(p)
        p.footnotes = footnotes_for(p, lines)
        if p.kind == 'schedule':
            m = SEE.search(' '.join(l.s for l in p.lines[:3]))
            p.see = m.group(1) if m else ''
    if layout:
        stats['schedule_rows'] = schedule_rows(act, provs, text, layout)
        stats['section_table_rows'] = section_table_rows(act, provs, text, layout)
    return provs, stats


def parse_source(act: str) -> tuple[str, list[Provision], dict]:
    """Distill's text of an Act and its provisions, with schedules split into rows (the units every caller must share)."""
    text = T.distill_text(T.SOURCES[act])
    provs, st = parse_act(act, text, T.layout_text(T.SOURCES[act]))
    return text, provs, st


def schedule_rows(act: str, provs: list[Provision], text: str, layout: str) -> dict:
    """Split each schedule into its table rows (or numbered paragraphs), one unit per row.

    Distill's text prints a table cell by cell, so a nested table's "1." looks like a row of the outer one. The layout
    text (pdftotext -layout) keeps columns: an outer row's number sits at the left margin, a nested table's numbers are
    indented. Rows are read there (numbers rising by one; a "PART B" line may restart them at 1), then found in
    Distill's text by the row number and the first words of its first cell, in order; failing that, by a line holding only
    the number (Distill sometimes prints several row numbers before their cells). Offsets stay Distill's. A row not found
    joins the row before it. Returns rows found per schedule. Row boundaries serve alignment, not quotation: a row unit
    can carry a stray header cell or the next row's number.
    """
    sched_re = SCHED_25 if act == 'a25' else SCHED_61
    lay = layout.replace('\x0c', '').split('\n')
    heads = []
    for i, l in enumerate(lay):
        m = sched_re.match(l.strip())
        if m:
            g = m.group(1)
            heads.append((i, f'Sch-{g}' if act == 'a25' else f'Sch-{_roman_of(ORDINAL.get(g, 0))}'))
    spans, prev = {}, -1
    for p in provs:
        if p.kind != 'schedule':
            continue
        k = next((k for k, (i, nm) in enumerate(heads) if nm == p.num and i > prev), None)
        if k is None:
            continue
        end = next((i for i, _ in heads[k + 1:] if i > heads[k][0]), len(lay))
        spans[p.num] = (heads[k][0], end)
        prev = heads[k][0]
    out = {}
    for p in provs:
        if p.kind != 'schedule' or p.num not in spans or not p.lines:
            continue
        a, b = spans[p.num]
        rows, expect, part, new_part, notes = [], 1, '', False, False
        for i in range(a + 1, b):
            line = lay[i]
            pm = PART_LINE.match(line)
            if pm:
                part, new_part = pm.group(1), True
                continue
            if rows and re.match(r'^\s{0,3}Notes?\s*[:.—-]?\s*$', line):
                notes = True
                break
            m = ROW.match(line)
            if not m or FOOT_WORDS.search(m.group(2)[:80]):
                continue
            n = int(m.group(1))
            if n == expect or (n == 1 and new_part):
                rows.append((part, n, re.split(r'\s{3,}', m.group(2).strip())[0]))
                expect, new_part = n + 1, False
        lo, hi = p.lines[0].start, p.lines[-1].end
        pos, found = lo, []
        for part, n, cell in rows:
            toks = re.findall(r'\S+', cell)
            mm = None
            for k in (3, 2, 1):
                if len(toks) >= k:
                    pat = rf'(?m)^[ \t]*{n}\.[ \t]*(?:\n[ \t]*){{0,3}}' + r'\s+'.join(re.escape(t) for t in toks[:k])
                    mm = re.compile(pat).search(text, pos, hi)
                    if mm:
                        break
            if not mm:   # the cell was printed further on ("28.\n\n29.\n\n30.\n\nAny income ..."): take the bare number line
                mm = re.compile(rf'(?m)^[ \t]*{n}\.[ \t]*$').search(text, pos, hi)
            if mm:
                found.append((mm.start(), f'Part {part} row {n}' if part else f'row {n}'))
                pos = mm.end()
        if notes:
            mm = re.compile(r'(?m)^[ \t]*Notes?\s*[:.—-]?[ \t]*$').search(text, pos, hi)
            if mm:
                found.append((mm.start(), 'notes'))
        if not found:
            continue
        units, k = [Unit('', [])], 0
        for ln in p.lines:
            while k < len(found) and ln.start >= found[k][0]:
                units.append(Unit(found[k][1], []))
                k += 1
            units[-1].lines.append(ln)
        # no whole-schedule parent: a schedule is a list of separate items, and the whole of it would out-score every
        # row (2026-12-10: exact-row agreement with the draft fell from 50 to 30 with one)
        p.units = [u for u in units if u.lines]
        out[p.num] = sum(1 for u in p.units if u.label.startswith(('row', 'Part')))
    return out


def _roman_of(n: int) -> str:
    out = ''
    for v, r in ((10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I')):
        while n >= v:
            out += r
            n -= v
    return out


def num_key(num: str) -> tuple:
    m = re.match(r'(\d+)-?([A-Z]*)', num)
    return (int(m.group(1)), m.group(2))


def _lab(s):
    m = re.match(r'(\d+)([A-Z]*)$', s)
    return (int(m.group(1)), m.group(2)) if m else (0, s)


def split_units(p: Provision) -> list[Unit]:
    if not p.lines:
        return []
    if p.kind == 'schedule':
        # blocks separated by blank lines in the source would need the blank lines; schedules are column-split tables,
        # so v1 keeps one unit per schedule and lets containment find old text inside it
        return [Unit('', list(p.lines))]
    units: list[Unit] = []
    first = SEC.match(p.lines[0].s)
    rest = first.group(2) if first else p.lines[0].s
    m1 = re.match(MARK + r'\((\d{1,3}[A-Z]{0,4})\)(?:\s|\()', rest)
    cur = Unit(m1.group(1) if m1 else '', [p.lines[0]])
    last = _lab(cur.label) if m1 else (0, '')
    units.append(cur)
    for prev, ln in zip(p.lines, p.lines[1:]):
        m = SUBSEC.match(ln.s)
        if m and not WRAP_TAIL.search(prev.s):
            lab = _lab(m.group(1))
            ok = (lab[0] == last[0] and lab[1] > last[1]) or (last[0] < lab[0] <= last[0] + 3)
            if ok:
                cur = Unit(m.group(1), [ln])
                units.append(cur)
                last = lab
                continue
        cur.lines.append(ln)
    return units


def footnotes_for(p: Provision, lines: list[Line]) -> list[tuple]:
    """Footnotes whose marker ("76[") appears in this provision's body on the same page."""
    if not p.lines:
        return []
    pages = {}
    for ln in p.lines:
        for m in re.finditer(r'(\d+[a-z]?)\[', ln.s):
            pages.setdefault(ln.page, set()).add(m.group(1))
    out = []
    for pg, nums in pages.items():
        notes = _page_notes(lines, pg)
        for n, st, en, t in notes:
            if n in nums:
                out.append((n, st, en, t))
    return out


_NOTE_CACHE: dict = {}


def _page_notes(lines, pg):
    key = (id(lines), pg)
    if key in _NOTE_CACHE:
        return _NOTE_CACHE[key]
    notes, cur = [], None
    for ln in lines:
        if ln.page != pg:
            if ln.page > pg:
                break
            continue
        if ln.kind != 'foot':
            continue
        m = re.match(r'^(\d+[a-z]?)\.\s', ln.s)
        if m:
            cur = [m.group(1), ln.start, ln.end, ln.s.strip()]
            notes.append(cur)
        elif cur:
            cur[2] = ln.end
            cur[3] += ' ' + ln.s.strip()
    res = [tuple(n) for n in notes]
    _NOTE_CACHE[key] = res
    return res


def unit_text(text: str, u: Unit) -> str:
    return '\n'.join(text[l.start:l.end] for l in u.lines)


def provision_text(text: str, p: Provision) -> str:
    return '\n'.join(text[l.start:l.end] for l in p.lines)


def _find_rows(text: str, rows: list, lo: int, hi: int, bare: bool = True) -> list:
    """Find layout rows (label, kind, number, first cell) in Distill's text between lo and hi, in order: (offset, label)."""
    pos, found = lo, []
    for label, kind, n, cell in rows:
        toks = re.findall(r'\S+', cell)
        lead = rf'(?m)^[ \t]*{n}\.[ \t]*(?:\n[ \t]*){{0,3}}' if kind == 'row' else rf'(?m)^[ \t]*\({n}\)[ \t]*(?:\n[ \t]*){{0,2}}'
        mm = None
        for k in (3, 2, 1):
            if len(toks) >= k:
                mm = re.compile(lead + r'\s+'.join(re.escape(t) for t in toks[:k])).search(text, pos, hi)
                if mm:
                    break
        if not mm and bare and kind == 'row':
            mm = re.compile(rf'(?m)^[ \t]*{n}\.[ \t]*$').search(text, pos, hi)
        if mm:
            found.append((mm.start(), label))
            pos = mm.end()
    return found


def section_table_rows(act: str, provs: list[Provision], text: str, layout: str) -> dict:
    """Split the tables inside sections (TDS in 2025 s.393, TCS in s.394, amortisation in s.52 ...) into rows and sub-rows.

    In the layout text a section starts at the left margin ("393. (1) ..."), a table after a line "TABLE", its rows at the
    left margin ("5. Interest") and sub-rows indented ("(i) Any income by way of interest on securities"). Each row or
    sub-row becomes a unit labelled after the sub-section that holds the table: "1 row 5(i)". Rows are found in Distill's
    text in order, as for schedules. Returns rows found per section.
    """
    lay = layout.replace('\x0c', '').split('\n')
    out, cursor = {}, 0
    for p in provs:
        if p.kind != 'section' or p.status == 'omitted' or not any(TABLE_LINE.match(l.s) for l in p.lines):
            continue
        start_re = re.compile(rf'^\s{{0,3}}\[?{re.escape(p.num)}\s?\.')
        first_word = (re.findall(r'[A-Za-z]{4,}', p.heading) or [''])[0]
        def find(frm):
            for i in range(frm, len(lay)):
                if start_re.match(lay[i]):
                    prev = ' '.join(lay[j] for j in range(max(0, i - 3), i + 1))
                    if not first_word or first_word in prev:
                        return i
            return None
        a = find(cursor)
        if a is None:
            a = find(0)
        if a is None:
            continue
        cursor = a + 1
        nxt = next((q for q in provs[provs.index(p) + 1:] if q.kind == 'section'), None)
        b = None
        if nxt:
            nre = re.compile(rf'^\s{{0,3}}\[?{re.escape(nxt.num)}\s?\.')
            b = next((i for i in range(a + 1, min(len(lay), a + 4000)) if nre.match(lay[i])), None)
        b = b or min(len(lay), a + 1500)
        rows, expect, in_table, cur_row, sub_expect = [], 1, False, None, 0
        for i in range(a + 1, b):
            line = lay[i]
            if TABLE_LINE.match(line):
                in_table, expect, cur_row = True, 1, None
                continue
            if not in_table:
                continue
            m = ROW.match(line)
            if m and int(m.group(1)) == expect and not FOOT_WORDS.search(m.group(2)[:80]):
                n = int(m.group(1))
                cur_row, expect, sub_expect = n, n + 1, 0
                rows.append((f'row {n}', 'row', n, re.split(r'\s{3,}', m.group(2).strip())[0]))
                continue
            sm = SUBROW.match(line)
            if sm and cur_row is not None and sub_expect < len(ROMANS) and sm.group(1) == ROMANS[sub_expect]:
                rows.append((f'row {cur_row}({sm.group(1)})', 'sub', sm.group(1), re.split(r'\s{3,}', sm.group(2).strip())[0]))
                sub_expect += 1
        if not rows:
            continue
        found = _find_rows(text, rows, p.lines[0].start, p.lines[-1].end, bare=False)
        if not found:
            continue
        units, k = [], 0
        for u in p.units:
            inside = [f for f in found[k:] if u.start <= f[0] <= u.end]
            if not inside:
                units.append(Unit(u.label, u.lines, None))
                continue
            pi = len(units)
            units.append(Unit(u.label, u.lines, None))         # the whole sub-section stays a unit; its rows point to it
            cur = Unit(f'{u.label} opening'.strip(), [], pi)
            kids = [cur]
            for ln in u.lines:
                while k < len(found) and ln.start >= found[k][0]:
                    cur = Unit(f'{u.label} {found[k][1]}'.strip(), [], pi)
                    kids.append(cur)
                    k += 1
                cur.lines.append(ln)
            units.extend(x for x in kids if x.lines)
        p.units = units
        out[p.num] = len(found)
    return out
