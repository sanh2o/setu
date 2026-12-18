"""Pair the units of the 1961 Act with the units of the 2025 Act, and label how much the wording changed.

Exhaustive: every old unit is scored against every new unit that shares at least one four-word phrase (after
level-2 normalisation). The score is weighted containment: the share of the old unit's phrases, weighted by rarity,
that occur in the new unit. The best-scoring new unit is then compared word by word (difflib) to label the change.
No sampling, no embeddings, no language model.
"""
from __future__ import annotations
from collections import defaultdict
import difflib
import math
import re

from . import norm, parse

VERSION = 3   # 3: opening-unit corroboration with vocabulary+heading rescue; 2: section label from matched units only; heading match; weak pairings

# Thresholds (calibrated on the reassessment sections by hand; see docs/DECISIONS.md)
MINOR, REWORDED, MOVED, PARTIAL, NEW = 0.90, 0.60, 0.60, 0.25, 0.25
OPENING = 0.50          # the opening sub-section's target leads when it holds >= half the top target's share (1961 s.194C -> 393, not 402)
TIGHT = 0.80             # a table row replaces its parent as the match when it holds >= 80% of the parent's containment
KEPT_MIN = 0.25          # below this share of phrases kept, the section is matched on vocabulary and heading instead
REWRITE_MIN, REWRITE_MARGIN = 0.35, 0.05

LABELS = {
    'same': 'Identical text',
    'same_wording': 'Same wording (cross-references and renamed terms aside)',
    'minor': 'Minor changes in wording',
    'reworded': 'Reworded',
    'moved_part': 'Text kept inside a larger or merged provision',
    'partial': 'Partly kept',
    'rewritten': 'Rewritten: same subject, new wording',
    'not_found': 'No counterpart found',
    'shared_only': 'Only wording shared with other sections',
    'new': 'New: no counterpart in the 1961 Act',
}


def units_of(src: str, provs: list, parents: bool = True) -> list[dict]:
    """Comparable units. A split table keeps its whole unit (parent) and its rows; parents=False keeps only the rows
    (the old Act's side: each part of the old text is counted once)."""
    out = []
    for p in provs:
        if p.status == 'omitted':
            continue
        has_kids = {u.parent for u in p.units if u.parent is not None}
        for i, u in enumerate(p.units):
            if not parents and i in has_kids:
                continue
            raw = parse.unit_text(src, u)
            t1, t2 = norm.level1(raw), norm.level2(raw)
            w2 = norm.words(t2)
            sh = norm.shingles(w2)
            if len(sh) < 2:
                continue
            out.append(dict(uid=f'{p.pid}|{i}', pid=p.pid, num=p.num, label=u.label, start=u.start, end=u.end,
                            t1=t1, t2=t2, w2=w2, sh=sh, parent=f'{p.pid}|{u.parent}' if u.parent is not None else None,
                            has_kids=i in has_kids))
    return out


def _weights(*unit_lists):
    df = defaultdict(int)
    n = 0
    for ul in unit_lists:
        for u in ul:
            n += 1
            for s in u['sh']:
                df[s] += 1
    return {s: math.log(1 + n / d) for s, d in df.items()}


def _contain(src_units, dst_units, W):
    inv = defaultdict(list)
    for j, v in enumerate(dst_units):
        for s in v['sh']:
            inv[s].append(j)
    res = []
    for u in src_units:
        acc = defaultdict(float)
        tot = 0.0
        for s in u['sh']:
            w = W[s]
            tot += w
            for j in inv.get(s, ()):
                acc[j] += w
        res.append(({j: a / tot for j, a in acc.items()}, tot))
    return res


def label(u, v, c) -> tuple[str, float]:
    if v is None:
        return 'not_found', 0.0
    if u['t1'] == v['t1']:
        return 'same', 1.0
    if u['t2'] == v['t2']:
        return 'same_wording', 1.0
    r = difflib.SequenceMatcher(None, u['w2'], v['w2'], autojunk=False).ratio()
    if r >= MINOR:
        return 'minor', r
    if r >= REWORDED:
        return 'reworded', r
    if c >= MOVED:
        return 'moved_part', r
    if c >= PARTIAL:
        return 'partial', r
    return 'not_found', r


def align(old: list[dict], new: list[dict]) -> dict:
    W = _weights(old, [v for v in new if not v.get('has_kids')])   # rarity counted once per piece of text
    for v in new:
        for s_ in v['sh']:
            W.setdefault(s_, math.log(2))
    fwd = _contain(old, new, W)
    back = _contain(new, old, W)
    kids = defaultdict(list)
    idx = {v['uid']: j for j, v in enumerate(new)}
    for j, v in enumerate(new):
        if v.get('parent') in idx:
            kids[idx[v['parent']]].append(j)
    pairs, unit_rows = [], []
    for u, (scores, tot) in zip(old, fwd):
        best = max(scores.items(), key=lambda kv: (kv[1], -kv[0]), default=(None, 0.0))
        j, c = best
        if j in kids:   # tightest container: a row that holds most of what its table holds
            ck, k = max(((scores.get(k, 0.0), k) for k in kids[j]), default=(0.0, None))
            if k is not None and ck >= TIGHT * c:
                j, c = k, ck
        v = new[j] if j is not None and c > 0 else None
        lab, r = label(u, v, c)
        if lab == 'not_found':
            v = None if c < PARTIAL / 2 else v
        unit_rows.append(dict(uid=u['uid'], pid=u['pid'], best=v['uid'] if v else None, best_pid=v['pid'] if v else None,
                              contain=round(c, 4), ratio=round(r, 4), label=lab, weight=round(tot, 3)))
        for jj, cc in scores.items():
            if cc >= 0.10:
                pairs.append((u['uid'], new[jj]['uid'], round(cc, 4)))
    new_rows = []
    for v, (scores, tot) in zip(new, back):
        if v.get('has_kids'):
            continue
        j, c = max(scores.items(), key=lambda kv: (kv[1], -kv[0]), default=(None, 0.0))
        new_rows.append(dict(uid=v['uid'], pid=v['pid'], best=old[j]['uid'] if j is not None and c >= NEW else None,
                             contain=round(c, 4), label='new' if c < NEW else 'has_source', weight=round(tot, 3)))
    return dict(units=unit_rows, pairs=pairs, new_units=new_rows)


def section_map(unit_rows: list[dict]) -> list[dict]:
    """Roll unit results up to provisions: where each old provision's text went, and how it changed."""
    by = defaultdict(list)
    for r in unit_rows:
        by[r['pid']].append(r)
    out = []
    for pid, rows in by.items():
        tot = sum(r['weight'] for r in rows) or 1.0
        credit, labw = defaultdict(float), defaultdict(float)
        for r in rows:
            if r['best_pid']:
                credit[r['best_pid']] += r['weight'] * r['contain']
            labw[r['label']] += r['weight']
        targets = sorted(((q, c / tot) for q, c in credit.items()), key=lambda x: -x[1])
        kept = sum(c for _, c in targets)
        lead = min(rows, key=lambda r: int(r['uid'].rsplit('|', 1)[1]))['best_pid']   # where the opening sub-section went
        if targets and lead and lead != targets[0][0] and credit[lead] >= OPENING * credit[targets[0][0]]:
            targets.sort(key=lambda x: (x[0] != lead, -x[1]))
        out.append(dict(pid=pid, primary=targets[0][0] if targets else None, targets=[(q, round(s, 3)) for q, s in targets if s >= 0.05],
                        kept=round(kept, 3), label=section_label(labw, tot), mix={k: round(v / tot, 3) for k, v in labw.items()}, units=len(rows)))
    return out


def section_label(labw: dict, tot: float) -> str:
    """One label for a provision from its units' labels, weighted by each unit's phrase weight.

    'No counterpart found' only when units with a counterpart hold under a quarter of the weight; 'Partly kept' when
    they hold a quarter to a half; otherwise the label holding most weight among the units that have a counterpart.
    (Version 1 took the label with most weight overall, so one long unmatched sub-section, often an Explanation,
    labelled a whole section 'No counterpart found' while its other sub-sections were reworded: 1961 s.80D, s.263.)
    """
    if labw.get('same', 0) + labw.get('same_wording', 0) >= 0.9 * tot:
        return 'same_wording' if labw.get('same_wording', 0) else 'same'
    matched = {k: v for k, v in labw.items() if k != 'not_found'}
    mw = sum(matched.values())
    if mw < 0.25 * tot:
        return 'not_found'
    if mw < 0.5 * tot:
        return 'partial'
    return max(matched.items(), key=lambda kv: kv[1])[0]


STOP = set("""a an the of to in for by on or and with any such as be is are was were been which that this those these
shall may under where who whom whose from at it its his her their there than other not no all each every said being
having has have if so made make section sub-section clause sub-clause provision provisions act chapter""".split())


def _content(ws):
    return [w for w in ws if w.isalpha() and len(w) > 2 and w not in STOP]


def provision_vectors(units: list[dict]) -> dict:
    """Bag of content words and word pairs per provision, for matching provisions that were rewritten."""
    bags = defaultdict(lambda: defaultdict(float))
    for u in units:
        c = _content(u['w2'])
        b = bags[u['pid']]
        for w in c:
            b[w] += 1
        for a, z in zip(c, c[1:]):
            b[a + ' ' + z] += 1
    return bags


def cosine_all(old_bags: dict, new_bags: dict) -> dict:
    """Cosine similarity (log tf x idf) between every old and every new provision sharing a term."""
    n = len(old_bags) + len(new_bags)
    df = defaultdict(int)
    for bags in (old_bags, new_bags):
        for b in bags.values():
            for k in b:
                df[k] += 1
    def vec(b):
        v = {k: (1 + math.log(x)) * math.log(n / df[k]) for k, x in b.items()}
        norm_ = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {k: x / norm_ for k, x in v.items()}
    nv = {q: vec(b) for q, b in new_bags.items()}
    inv = defaultdict(list)
    for q, v in nv.items():
        for k, x in v.items():
            inv[k].append((q, x))
    out = {}
    for p, b in old_bags.items():
        acc = defaultdict(float)
        for k, x in vec(b).items():
            for q, y in inv.get(k, ()):
                acc[q] += x * y
        out[p] = dict(acc)
    return out


def heading_sim(a: str, b: str) -> float:
    def toks(s):
        s = norm.level1(s)
        return {w.rstrip('s') for w in re.findall(r'[a-z]+', s) if len(w) > 2 and w not in STOP}
    x, y = toks(a), toks(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def rescue(sm_rows: list[dict], cos: dict, headings: dict) -> None:
    """Sections whose phrases mostly did not survive: match on vocabulary (cosine) and heading, if one candidate stands out."""
    for r in sm_rows:
        if r['kept'] >= KEPT_MIN:
            continue
        cands = []
        for q, cs in cos.get(r['pid'], {}).items():
            h = heading_sim(headings.get(r['pid'], ''), headings.get(q, ''))
            cands.append((round(0.6 * cs + 0.4 * h, 4), q, round(cs, 3), round(h, 3)))
        cands.sort(reverse=True)
        if not cands:
            continue
        best = cands[0]
        second = cands[1][0] if len(cands) > 1 else 0.0
        r['rewrite'] = dict(score=best[0], cosine=best[2], heading=best[3], margin=round(best[0] - second, 4), candidate=best[1])
        if best[0] >= REWRITE_MIN and best[0] - second >= REWRITE_MARGIN:
            r['primary'] = best[1]
            r['label'] = 'rewritten'
            if best[1] not in [q for q, _ in r['targets']]:
                r['targets'] = [(best[1], 0.0)] + r['targets']


def opening_rescue(sm_rows: list[dict], unit_rows: list[dict], pairs: list[tuple]) -> int:
    """When a section keeps some text (label != not_found, kept < KEPT_MIN) but was pulled onto a secondary
    sub-section (e.g. rule-making power or shared default boilerplate), let the opening sub-section's best phrase
    match lead if whole-section vocabulary+heading (rescue()) independently picks the same target by >= REWRITE_MARGIN.

    Resolves 1961 s.197 -> 2025 s.395 (was 400 from rule-making sub-section (2A)) and 1961 s.206C -> 2025 s.394
    (was 398 from failure-consequence sub-sections shared with s.201), with zero other changes across the Act.
    """
    first_uid: dict[str, tuple[int, str]] = {}
    for u in unit_rows:
        idx = int(u['uid'].rsplit('|', 1)[1])
        pid = u['pid']
        if pid not in first_uid or idx < first_uid[pid][0]:
            first_uid[pid] = (idx, u['uid'])
    best_pair: dict[str, tuple[float, str]] = {}
    for ou, nu, cc in pairs:
        if cc > best_pair.get(ou, (0.0, ''))[0]:
            best_pair[ou] = (cc, nu.split('|', 1)[0])
    n = 0
    for r in sm_rows:
        rw = r.get('rewrite')
        if not rw or r['label'] in ('not_found', 'rewritten'):
            continue
        ou = first_uid.get(r['pid'], (None, None))[1]
        _, lead_pid = best_pair.get(ou, (0.0, ''))
        if lead_pid and lead_pid == rw['candidate'] and lead_pid != r['primary'] and rw['margin'] >= REWRITE_MARGIN:
            r['primary'] = lead_pid
            if lead_pid not in [q for q, _ in r['targets']]:
                r['targets'] = [(lead_pid, 0.0)] + r['targets']
            else:
                r['targets'].sort(key=lambda x: (x[0] != lead_pid, -x[1]))
            n += 1
    return n


def mark_shared(sm_rows: list[dict]) -> None:
    """Flag matches that rest on wording shared with another old section which owns the new text more strongly
    (e.g. 1961 s.151A and s.135A use the same scheme-making wording; new s.260 is 135A's successor)."""
    owner: dict = {}
    for r in sm_rows:
        for q, s in r['targets']:
            if s > owner.get(q, ('', 0.0))[1]:
                owner[q] = (r['pid'], s)
    for r in sm_rows:
        q = r['primary']
        if not q or r['label'] == 'rewritten':
            continue
        mine = dict(r['targets']).get(q, 0.0)
        o, s = owner.get(q, ('', 0.0))
        if o and o != r['pid'] and s >= mine + 0.10:
            r['shared_with'] = o


# Heading match: thresholds read on the 2026-12-10 gold set (tests/gold_2026-12-10.json); see docs/DECISIONS.md
XLATE = ('same', 'same_wording', 'minor', 'reworded', 'moved_part', 'partial', 'rewritten')   # pairings used to translate numbers
HEAD_MIN, HEAD_MARGIN = 0.75, 0.10


def head_tokens(h: str, xlate: dict | None = None) -> frozenset:
    """Content words of a heading (plural 's' dropped, RENAMED applied) and its section numbers ('#186').
    xlate maps old section numbers ('269st') to new ones, so 'provisions of section 269ST' can meet 'provisions of section 186'."""
    s = norm.level1(h)
    for pat, rep in norm.RENAMED:
        s = re.sub(pat, rep, s)
    if xlate:
        s = re.sub(r'\b(sections?)\s+(\d{1,3}(?:-?[a-z]{1,5})?)\b',
                   lambda m: f"{m.group(1)} {xlate.get(m.group(2).replace('-', ''), m.group(2))}", s)
    toks = set()
    for w in re.findall(r'\d{1,3}[a-z]{0,5}|[a-z]+', s):
        if w[0].isdigit():
            toks.add('#' + w)
        elif len(w) > 2 and w not in STOP:
            toks.add(w.rstrip('s'))
    return frozenset(toks)


def _jac(a, b) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def text_label(old_units: list[dict], new_units: list[dict]) -> tuple[str, float]:
    """Whole provision against whole provision, word by word (used when the pairing came from the heading)."""
    a = [w for u in old_units for w in u['w2']]
    b = [w for u in new_units for w in u['w2']]
    if not a or not b:
        return 'rewritten', 0.0
    r = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    return ('minor' if r >= MINOR else 'reworded' if r >= REWORDED else 'rewritten'), round(r, 4)


def heading_rescue(sm_rows: list[dict], heads: dict, units_by_pid: dict, omitted: frozenset = frozenset()) -> int:
    """Re-pair a weakly matched old section with the new section that carries its heading.

    Weak: labelled no counterpart, partly kept or kept inside a larger provision, flagged as shared wording, or under
    half its phrases found. The new section must be the old one's best heading match (token overlap >= HEAD_MIN, ahead of
    the next by >= HEAD_MARGIN) and the old one must be the new one's unique best. Section numbers in old headings are
    translated through this build's own pairings first (any label but no counterpart, not shared wording). An identical
    heading, unique in both Acts, also overrides a pairing that is not weak: in the whole Act this happens once,
    1961 s.278AA "Punishment not to be imposed in certain cases" -> 486, not 470 ("Penalty not to be imposed ..."). Fixed on the gold set: 80U->154, 115BAB->201, 275A->473,
    278AA->486, 284->504, 271DA->451 (via 269ST->186), 80-IB->141. Returns the number of sections re-paired.
    """
    conf = {}
    for r in sm_rows:
        q = r['primary']
        if r['label'] in XLATE and q and not r.get('shared_with') and not q.startswith('a25:Sch'):
            conf[r['pid'].split(':', 1)[1].lower().replace('-', '')] = q.split(':', 1)[1]
    old = {r['pid']: head_tokens(heads.get(r['pid'], ''), conf) for r in sm_rows}
    new = {q: head_tokens(h) for q, h in heads.items()
           if q.startswith('a25:') and not q.startswith('a25:Sch') and q not in omitted}
    inv = defaultdict(set)
    for p, t in old.items():
        for w in t:
            inv[w].add(p)
    best_old = {}
    for q, nt in new.items():
        sc = sorted(((_jac(old[p], nt), p) for p in set().union(*(inv.get(w, ()) for w in nt))), reverse=True)
        if sc:
            best_old[q] = (sc[0][1], sc[0][0] - (sc[1][0] if len(sc) > 1 else 0.0))
    ninv = defaultdict(set)
    for q, t in new.items():
        for w in t:
            ninv[w].add(q)
    n = 0
    for r in sm_rows:
        ot = old[r['pid']]
        weak = r['label'] in ('not_found', 'partial', 'moved_part') or r.get('shared_with') or r['kept'] < 0.5
        if len(ot) < 2:
            continue
        cands = sorted(((_jac(ot, new[q]), q) for q in set().union(*(ninv.get(w, ()) for w in ot))), reverse=True)
        if not cands:
            continue
        j, q = cands[0]
        j2 = cands[1][0] if len(cands) > 1 else 0.0
        bo = best_old.get(q, (None, 0))
        if j < HEAD_MIN or j - j2 < HEAD_MARGIN or bo[0] != r['pid'] or bo[1] <= 0 or q == r['primary']:
            continue
        if not weak and not (j == 1.0 and bo[1] > 0 and j2 < 1.0):
            continue
        lab, ratio = text_label(units_by_pid.get(r['pid'], []), units_by_pid.get(q, []))
        r['heading_match'] = dict(candidate=q, overlap=round(j, 3), margin=round(j - j2, 3), ratio=ratio, was=r['primary'], was_label=r['label'])
        r['primary'], r['label'] = q, lab
        if q not in [t for t, _ in r['targets']]:
            r['targets'] = [(q, 0.0)] + r['targets']
        r.pop('shared_with', None)
        n += 1
    return n


def mark_weak(sm_rows: list[dict], verdicts: dict | None = None) -> None:
    """Pairings not to present as the counterpart (the new section is kept as 'closest wording').

    'closest': labelled no counterpart, yet some wording is shared with a new section (v1 showed it as the counterpart;
    on the 2026-12-10 sample it was right in 3 of 15). 'shared': the wording in common is wording another old section owns
    more strongly, and the CBDT draft points elsewhere or drops the old section (1961 s.151A and the other faceless-scheme
    sections -> s.260; 80QQA -> 151, which carries 80QQB).
    """
    verdicts = verdicts or {}
    confirmed = {}   # new section -> the old section whose pairing to it the draft confirms
    for r in sm_rows:
        if r['primary'] and verdicts.get(r['pid'].split(':', 1)[1]) in ('agree', 'agree_secondary'):
            confirmed.setdefault(r['primary'], r['pid'])
    for r in sm_rows:
        r.pop('weak', None)
        v = verdicts.get(r['pid'].split(':', 1)[1])
        if v == 'draft_dropped' and r['primary'] in confirmed and confirmed[r['primary']] != r['pid']:
            # the draft drops this section and confirms the new one as another's successor: the common text is
            # boilerplate (1961 s.115WE fringe-benefit 'Assessment' -> 270, which is s.143's; s.115P/115QB/115TB -> 352)
            r['weak'] = 'shared'
            r.setdefault('shared_with', confirmed[r['primary']])
            continue
        if r['label'] == 'not_found' and r['primary']:
            r['weak'] = 'closest'
        elif r.get('shared_with') and v in ('differ', 'setu_none', 'draft_dropped'):
            r['weak'] = 'shared'
        elif r['label'] == 'rewritten' and not r.get('heading_match') and v in ('differ', 'setu_none', 'draft_dropped'):
            r['weak'] = 'closest'   # vocabulary alone, against the draft (2026-12-10: 16 such, e.g. 1961 s.243 -> 437, which is 244A's)


def shown_label(r: dict) -> str:
    """The label pages and exports show: a weak pairing is not presented as a change of wording."""
    if r.get('weak') == 'shared':
        return 'shared_only'
    if r.get('weak'):
        return 'not_found'
    return r['label']
