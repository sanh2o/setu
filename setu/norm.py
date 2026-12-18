"""Text normalisation for comparing provisions. Three levels, each documented so a label can say what was ignored.

level 1 'format': footnote markers ("76[", "]"), "[***]", quotes, dashes, case and whitespace.
level 2 'style': also the drafting-style change of the 2025 Act ("clause (b) of sub-section (3) of section 148A" is
          written "section 148A(3)(b)"), every cross-reference number (section, sub-section, clause, chapter numbers
          become "§", since the whole Act was renumbered), and the renamed terms in RENAMED.
"""
import re

VERSION = 1

# Terms the 2025 Act renamed. Keep this list short and sourced: each entry changes what counts as "same wording".
RENAMED = [
    (r'\bassessment years?\b', 'tax year'),      # 2025 Act s.3: "tax year" replaces both
    (r'\bprevious years?\b', 'tax year'),
]

MARKERS = re.compile(r'\d+[a-z]?\s?\[|\[\*+\]|[\[\]]|\*')
QUOTES = str.maketrans({'“': '"', '”': '"', '‘': "'", '’': "'", '—': '-', '–': '-', '\xad': '-', ' ': ' '})
WS = re.compile(r'\s+')
NUM = r'(?:\d{1,3}(?:-?[A-Za-z]{1,5})?|[ivxl]+(?:-[a-z]{1,2})?)(?![a-z0-9])'
BR = r'\((?:\d{1,3}[a-z]{0,4}|[a-z]{1,4}|[ivxl]{1,6})\)'


def level1(s: str) -> str:
    s = s.translate(QUOTES)
    s = MARKERS.sub('', s)
    s = re.sub(r'(\w)-\s*\n\s*(\w)', r'\1-\2', s)       # a hyphen split across lines
    s = WS.sub(' ', s).strip().lower()
    s = re.sub(r'\s+([,.;:)])', r'\1', s)
    s = re.sub(r'\(\s+', '(', s)
    return s


def _compact(m):
    """'clause (b) of sub-section (3) of section 148a' -> 'section 148a(3)(b)'."""
    parts = re.findall(r'(sub-clause|clause|sub-section|item|section)\s*(' + BR + r'|' + NUM + r')', m.group(0))
    sec = next((v for k, v in parts if k == 'section'), None)
    rest = [v if v.startswith('(') else f'({v})' for k, v in reversed(parts) if k != 'section']
    return f'section {sec}' + ''.join(rest)


CHAIN = re.compile(r'(?:(?:sub-clause|clause|item|sub-section)\s*' + BR + r'\s+of\s+(?:the\s+)?)+section\s+' + NUM + r'\b')
XREF = re.compile(r'\b(sections?|sub-sections?|clauses?|sub-clauses?|chapters?|schedules?|rules?|items?)\s+'
                  r'((?:' + NUM + r'(?:' + BR + r')*|' + BR + r')(?:\s*(?:,|and|or|to)\s*(?:' + NUM + r'(?:' + BR + r')*|' + BR + r'))*)')


def level2(s: str) -> str:
    s = level1(s)
    s = CHAIN.sub(_compact, s)
    s = XREF.sub(lambda m: m.group(1) + ' §', s)
    for pat, rep in RENAMED:
        s = re.sub(pat, rep, s)
    return WS.sub(' ', s).strip()


def words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9§]+(?:[-'][a-z0-9]+)*|[^\sa-z0-9]", s)


def shingles(ws: list[str], n: int = 4) -> set:
    toks = [w for w in ws if w.isalnum() or w == '§' or '-' in w]
    if len(toks) < n:
        return {tuple(toks)} if toks else set()
    return {tuple(toks[i:i + n]) for i in range(len(toks) - n + 1)}
