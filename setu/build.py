"""One full build: parse both Acts, align them, compare with the CBDT draft navigator, link rulings, write the database,
the CSV/JSON exports and the pages. Deterministic; skipped when inputs and code versions are unchanged.

Output (all under ~/tbdata/setu/, rebuildable): setu.sqlite, export/, site/, runs.jsonl (one line per run).
"""
from __future__ import annotations
from collections import Counter, defaultdict
import csv
import hashlib
import json
import os
import sqlite3
import time

from . import align, deptmap, norm, parse, rulings, text as T

SCHEMA = """
CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE source(role TEXT PRIMARY KEY, sha TEXT, title TEXT, url TEXT, chars INT);
CREATE TABLE provision(pid TEXT PRIMARY KEY, act TEXT, num TEXT, kind TEXT, heading TEXT, chapter TEXT, chapter_title TEXT,
                       status TEXT, ord INT, start INT, end INT, units INT, see TEXT);
CREATE TABLE unit(uid TEXT PRIMARY KEY, pid TEXT, label TEXT, start INT, end INT, parent INT);
CREATE TABLE footnote(pid TEXT, num TEXT, start INT, end INT, text TEXT);
CREATE TABLE unit_map(uid TEXT PRIMARY KEY, pid TEXT, best TEXT, best_pid TEXT, contain REAL, ratio REAL, label TEXT, weight REAL);
CREATE TABLE unit_pair(old_uid TEXT, new_uid TEXT, contain REAL);
CREATE TABLE new_unit(uid TEXT PRIMARY KEY, pid TEXT, best TEXT, contain REAL, label TEXT);
CREATE TABLE section_map(old_pid TEXT PRIMARY KEY, primary_pid TEXT, label TEXT, kept REAL, targets TEXT, mix TEXT, rewrite TEXT, units INT, shared_with TEXT,
                         weak TEXT, heading_match TEXT);
CREATE TABLE nav_row(line INT, old_ref TEXT, old_base TEXT, heading TEXT, new_ref TEXT, new_base TEXT);
CREATE TABLE nav_check(old TEXT PRIMARY KEY, draft TEXT, draft_line INT, setu TEXT, closest TEXT, verdict TEXT);
CREATE TABLE nav_unit(old_unit TEXT, draft_unit TEXT, setu_unit TEXT, verdict TEXT, line INT);
CREATE TABLE ruling_cite(sha TEXT, act TEXT, num TEXT, n INT, raw TEXT, court TEXT, date TEXT, title TEXT, url TEXT,
                         start INT, end INT, quote TEXT, text_date TEXT, date_start INT, date_end INT, PRIMARY KEY(sha, act, num));
CREATE INDEX rc_sec ON ruling_cite(act, num);
CREATE INDEX up_old ON unit_pair(old_uid);
"""


def fingerprint() -> str:
    h = hashlib.sha256()
    for k in sorted(T.SOURCES):
        h.update(T.SOURCES[k].encode())
    st = T.LIBRARY_DB.stat()
    h.update(f'{st.st_size}:{int(st.st_mtime)}'.encode())
    h.update(json.dumps([parse.VERSION, norm.VERSION, align.VERSION, deptmap.VERSION, rulings.VERSION, norm.RENAMED,
                         align.MINOR, align.REWORDED, align.MOVED, align.PARTIAL, align.KEPT_MIN, align.REWRITE_MIN, align.HEAD_MIN,
                         align.HEAD_MARGIN, 'shared1', 'weak1']).encode())
    return h.hexdigest()[:16]


def last_run() -> dict:
    p = T.DATA / 'runs.jsonl'
    if not p.exists():
        return {}
    lines = [l for l in p.read_text().splitlines() if l.strip()]
    return json.loads(lines[-1]) if lines else {}


def run(force: bool = False, log=print) -> dict:
    fp = fingerprint()
    prev = last_run()
    if not force and prev.get('fingerprint') == fp and prev.get('ok') and (T.DATA / 'setu.sqlite').exists():
        log(f'up to date (fingerprint {fp}, built {prev.get("finished")})')
        return prev
    t0 = time.time()
    started = time.strftime('%Y-%m-%dT%H:%M:%S')
    src, provs, pstats = {}, {}, {}
    for a in ('a61', 'a25'):
        src[a], provs[a], pstats[a] = parse.parse_source(a)
    log(f'parsed: 1961 {len(provs["a61"])} provisions, 2025 {len(provs["a25"])} ({time.time() - t0:.1f}s)')
    u61, u25 = align.units_of(src['a61'], provs['a61'], parents=False), align.units_of(src['a25'], provs['a25'])
    res = align.align(u61, u25)
    sm_rows = align.section_map(res['units'])
    heads = {p.pid: p.heading for a in provs for p in provs[a]}
    whole25 = [u for u in u25 if not u.get('parent')]   # each piece of text once (table rows are also inside their parent)
    align.rescue(sm_rows, align.cosine_all(align.provision_vectors(u61), align.provision_vectors(whole25)), heads)
    align.opening_rescue(sm_rows, res['units'], res['pairs'])
    align.mark_shared(sm_rows)
    by_pid = defaultdict(list)
    for u in u61 + whole25:
        by_pid[u['pid']].append(u)
    omitted25 = frozenset(p.pid for p in provs['a25'] if p.status == 'omitted')
    n_head = align.heading_rescue(sm_rows, heads, by_pid, omitted25)
    sm = {r['pid']: r for r in sm_rows}
    log(f'aligned: {len(u61)} old units, {len(u25)} new units, {n_head} re-paired by heading ({time.time() - t0:.1f}s)')
    nav = deptmap.rows()
    see = {p.num: p.see for p in provs['a25'] if p.kind == 'schedule' and p.see}
    om = {p.num for p in provs['a25'] if p.status == 'omitted'}
    align.mark_weak(sm_rows)
    first = {r['old']: r['verdict'] for r in deptmap.compare(nav, sm, see, om)}
    align.mark_weak(sm_rows, first)
    navc = deptmap.compare(nav, sm, see, om)
    ulabel = {f'{p.pid}|{i}': u.label for a in provs for p in provs[a] for i, u in enumerate(p.units)}
    ubest = {}
    for r in res['units']:
        k = f"{r['pid']}|({ulabel.get(r['uid'], '')})"
        ubest[k] = f"{r['best_pid']}|{ulabel.get(r['best'], '')}" if r['best'] else None
    navu = deptmap.unit_checks(nav, ubest)
    cites = rulings.collect()
    located = rulings.locate(cites)
    log(f'rulings: {len(cites)} citations, {located} located in text ({time.time() - t0:.1f}s)')

    T.DATA.mkdir(parents=True, exist_ok=True)
    tmp = T.DATA / 'setu.sqlite.tmp'
    if tmp.exists():
        tmp.unlink()
    c = sqlite3.connect(tmp)
    c.executescript(SCHEMA)
    meta = T.doc_meta(T.SOURCES.values())
    for role, sha in T.SOURCES.items():
        m = meta.get(sha, {})
        c.execute('INSERT INTO source VALUES (?,?,?,?,?)', (role, sha, m.get('title', ''), m.get('url', ''), m.get('chars')))
    for a, ps in provs.items():
        for p in ps:
            c.execute('INSERT INTO provision VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)', (p.pid, a, p.num, p.kind, _clean_heading(p.heading), p.chapter,
                      p.chapter_title, p.status, p.order, p.start, p.end, len(p.units), p.see))
            for i, u in enumerate(p.units):
                c.execute('INSERT INTO unit VALUES (?,?,?,?,?,?)', (f'{p.pid}|{i}', p.pid, u.label, u.start, u.end, u.parent))
            for n, s, e, t in p.footnotes:
                c.execute('INSERT INTO footnote VALUES (?,?,?,?,?)', (p.pid, n, s, e, t))
    c.executemany('INSERT INTO unit_map VALUES (:uid,:pid,:best,:best_pid,:contain,:ratio,:label,:weight)', res['units'])
    c.executemany('INSERT INTO unit_pair VALUES (?,?,?)', res['pairs'])
    c.executemany('INSERT INTO new_unit VALUES (:uid,:pid,:best,:contain,:label)', res['new_units'])
    for r in sm_rows:
        c.execute('INSERT INTO section_map VALUES (?,?,?,?,?,?,?,?,?,?,?)', (r['pid'], r['primary'], r['label'], r['kept'], json.dumps(r['targets']),
                  json.dumps(r['mix']), json.dumps(r.get('rewrite')), r['units'], r.get('shared_with'), r.get('weak'),
                  json.dumps(r['heading_match']) if r.get('heading_match') else None))
    c.executemany('INSERT INTO nav_row VALUES (:line,:old_ref,:old_base,:heading,:new_ref,:new_base)', nav)
    c.executemany('INSERT INTO nav_check VALUES (:old,:draft,:draft_line,:setu,:closest,:verdict)', navc)
    c.executemany('INSERT INTO nav_unit VALUES (:old_unit,:draft_unit,:setu_unit,:verdict,:line)', navu)
    c.executemany('INSERT INTO ruling_cite VALUES (:sha,:act,:num,:n,:raw,:court,:date,:title,:url,:start,:end,:quote,:text_date,:date_start,:date_end)',
                  [dict(r, start=r.get('start'), end=r.get('end'), quote=r.get('quote'), text_date=r.get('text_date'),
                        date_start=r.get('date_start'), date_end=r.get('date_end')) for r in cites])
    counts = dict(
        provisions_1961=len(provs['a61']), provisions_2025=len(provs['a25']),
        sections_1961=sum(p.kind == 'section' for p in provs['a61']), sections_2025=sum(p.kind == 'section' for p in provs['a25']),
        omitted_1961=sum(p.status == 'omitted' for p in provs['a61']),
        missing_2025=[str(i) for i in range(1, 537) if str(i) not in {p.num for p in provs['a25']}],
        section_labels=dict(Counter(r['label'] for r in sm_rows)), shared_wording=sum(1 for r in sm_rows if r.get('shared_with')), new_units=dict(Counter(r['label'] for r in res['new_units'])),
        weak=dict(Counter(r['weak'] for r in sm_rows if r.get('weak'))), heading_matched=n_head,
        schedule_rows={a: sum((pstats[a].get('schedule_rows') or {}).values()) for a in pstats},
        navigator=dict(Counter(r['verdict'] for r in navc)), navigator_rows=dict(Counter(r['verdict'] for r in navu)),
        rulings_dated=dict(library=len({r['sha'] for r in cites if r['date'] and r['court'] in rulings.NAMED_COURTS}),
                           from_text=len({r['sha'] for r in cites if r.get('text_date')}),
                           undated=len({r['sha'] for r in cites if r['court'] in rulings.NAMED_COURTS and not r['date'] and not r.get('text_date')})),
        citations=len(cites), citations_located=located,
    )
    for k, v in (('fingerprint', fp), ('built', started), ('counts', json.dumps(counts))):
        c.execute('INSERT INTO meta VALUES (?,?)', (k, v))
    c.commit()
    c.close()
    os.replace(tmp, T.DATA / 'setu.sqlite')
    export(provs, sm, navc, cites)
    from . import report
    report.render()
    out = dict(fingerprint=fp, started=started, finished=time.strftime('%Y-%m-%dT%H:%M:%S'), seconds=round(time.time() - t0, 1), ok=True, counts=counts)
    with open(T.DATA / 'runs.jsonl', 'a') as f:
        f.write(json.dumps(out) + '\n')
    log(f'built in {out["seconds"]}s: {json.dumps(counts["section_labels"])}')
    return out


def _clean_heading(h: str) -> str:
    return norm.MARKERS.sub('', h).strip().strip('[]').strip()


def export(provs, sm, navc, cites) -> None:
    ex = T.DATA / 'export'
    ex.mkdir(parents=True, exist_ok=True)
    heads = {p.pid: _clean_heading(p.heading) for a in provs for p in provs[a]}
    see = {p.pid: p.see for p in provs['a25'] if p.kind == 'schedule'}
    navd = {r['old']: r for r in navc}
    rc = defaultdict(Counter)
    for r in cites:
        rc[f"{r['act']}:{r['num']}"][_court_group(r['court'])] += 1
    rows = []
    for p in provs['a61']:
        if p.kind != 'section':
            continue
        r = sm.get(p.pid)
        nv = navd.get(p.num, {})
        k = f"a61:{p.num.replace('-', '')}"
        prim = r['primary'] if r and r['primary'] and not r.get('weak') else None
        rows.append(dict(
            section_1961=p.num, heading_1961=heads[p.pid], status_1961=p.status,
            section_2025=(prim.split(':', 1)[1] if prim else ''),
            heading_2025=(heads.get(prim, '') if prim else ''),
            schedule_of_section_2025=(see.get(prim, '') if prim else ''),
            also_in_2025='; '.join(q.split(':', 1)[1] for q, s in (r['targets'] if r else []) if q != (r['primary'] if r else None)),
            change=(align.shown_label(r) if r else ('omitted' if p.status == 'omitted' else '')),
            share_of_text_found=(r['kept'] if r else ''),
            closest_wording_2025=(r['primary'].split(':', 1)[1] if r and r.get('weak') and r['primary'] else ''),
            weak_reason=(r.get('weak') or '' if r else ''),
            paired_by_heading=('yes' if r and r.get('heading_match') else ''),
            cbdt_draft_mapping=nv.get('draft', ''), draft_check=nv.get('verdict', ''),
            shared_wording_with=((r.get('shared_with') or '').replace('a61:', '1961 s.') if r else ''),
            rulings_sc=rc[k]['SC'], rulings_hc=rc[k]['HC'], orders_itat=rc[k]['ITAT'],
        ))
    with open(ex / 'concordance_1961_to_2025.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (ex / 'concordance_1961_to_2025.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')


def _court_group(court: str) -> str:
    return {'Supreme Court': 'SC', 'Bombay HC': 'HC', 'High Court': 'HC', 'ITAT': 'ITAT'}.get(court, 'other')
