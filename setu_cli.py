#!/usr/bin/env python3
"""Setu command line. Run from anywhere: python3 -I ~/projects/Setu/main/setu_cli.py <command>

  build [--force]       parse, align, link rulings, write ~/tbdata/setu/ (skipped if nothing changed)
  status                what the last build produced
  section <num> [--new] one section: where it went (or, with --new, where a 2025 section came from)
"""
from pathlib import Path
import argparse
import json
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from setu import build, text as T  # noqa: E402


def status() -> None:
    r = build.last_run()
    if not r:
        print('never built')
        return
    print(f"last build {r['finished']} ({r['seconds']}s), fingerprint {r['fingerprint']}, current {build.fingerprint()}")
    print(json.dumps(r['counts'], indent=1))
    print(f"pages: {T.DATA / 'site'}  exports: {T.DATA / 'export'}")


def section(num: str, new: bool) -> None:
    c = sqlite3.connect(f'file:{T.DATA / "setu.sqlite"}?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    if new:
        p = c.execute("SELECT * FROM provision WHERE pid=?", (f'a25:{num}',)).fetchone()
        print(f"2025 s.{num}: {p['heading'] if p else 'not found'}")
        for r in c.execute("SELECT n.uid, n.best, n.contain, n.label, u.label ul FROM new_unit n JOIN unit u ON u.uid=n.uid WHERE n.pid=?", (f'a25:{num}',)):
            print(f"  ({r['ul'] or '-'}) <- {r['best'] or '—'}  contain {r['contain']}  {r['label']}")
        return
    p = c.execute("SELECT * FROM provision WHERE pid=?", (f'a61:{num}',)).fetchone()
    if not p:
        print('not in the 1961 print')
        return
    m = c.execute("SELECT * FROM section_map WHERE old_pid=?", (p['pid'],)).fetchone()
    nv = c.execute("SELECT * FROM nav_check WHERE old=?", (num,)).fetchone()
    print(f"1961 s.{num}: {p['heading']} [{p['status']}]")
    if m:
        print(f"  -> {m['primary_pid']}  {m['label']}  kept {m['kept']}  targets {m['targets']}  rewrite {m['rewrite']}")
    if nv:
        print(f"  CBDT draft: {nv['draft']} ({nv['verdict']})")
    for r in c.execute("SELECT u.label, m.best, m.contain, m.ratio, m.label lab FROM unit_map m JOIN unit u ON u.uid=m.uid WHERE m.pid=?", (p['pid'],)):
        print(f"  ({r['label'] or '-'}) -> {r['best'] or '—'}  contain {r['contain']} ratio {r['ratio']}  {r['lab']}")
    n = c.execute("SELECT court, COUNT(*) FROM ruling_cite WHERE act='a61' AND num=? GROUP BY court", (num.replace('-', ''),)).fetchall()
    print('  rulings:', ', '.join(f'{k or "other"} {v}' for k, v in n) or 'none')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['build', 'status', 'section'])
    ap.add_argument('arg', nargs='?')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--new', action='store_true')
    a = ap.parse_args()
    if a.cmd == 'build':
        build.run(force=a.force)
    elif a.cmd == 'status':
        status()
    else:
        section(a.arg, a.new)


if __name__ == '__main__':
    main()
