"""Score a concordance CSV against the hand-checked gold set: python3 -I tests/score_gold.py [csv] [--rows]

Correct: the section shown is among the gold targets (a schedule counts as its operative section and the other way round),
or gold says no counterpart and none is shown. Wrong: a section shown that gold does not accept. Missed: gold names a
counterpart, none shown (weak pairings are not shown as counterparts; they are listed as 'closest wording').
"""
from pathlib import Path
import csv
import json
import sys

HERE = Path(__file__).resolve().parent
GOLD = HERE / 'gold_2026-12-10.json'
CSV = Path.home() / 'tbdata' / 'setu' / 'export' / 'concordance_1961_to_2025.csv'


def score(csv_path=CSV, gold_path=GOLD) -> dict:
    gold = json.loads(Path(gold_path).read_text())['rows']
    with open(csv_path, encoding='utf-8') as f:
        rows = {r['section_1961']: r for r in csv.DictReader(f)}
    out = dict(correct=0, wrong=0, missed=0, rows={})
    for old, g in gold.items():
        r = rows.get(old, {})
        shown = r.get('section_2025', '')
        shown_set = {shown, r.get('schedule_of_section_2025', '')} - {''}
        truth = set(g['truth'])
        if not truth:
            v = 'correct' if not shown else 'wrong'
        elif not shown:
            v = 'missed'
        else:
            v = 'correct' if shown_set & truth else 'wrong'
        out[v] += 1
        out['rows'][old] = dict(verdict=v, shown=shown, truth=sorted(truth), set=g['set'], closest=r.get('closest_wording_2025', ''))
    n = len(gold)
    shown_n = sum(1 for x in out['rows'].values() if x['shown'])
    right_shown = sum(1 for x in out['rows'].values() if x['shown'] and x['verdict'] == 'correct')
    out['n'] = n
    out['accuracy'] = round(out['correct'] / n, 3)
    out['precision_shown'] = round(right_shown / shown_n, 3) if shown_n else None
    for s in ('disagree', 'sample'):
        sub = [x for x in out['rows'].values() if x['set'] == s]
        out[f'accuracy_{s}'] = round(sum(x['verdict'] == 'correct' for x in sub) / len(sub), 3)
    return out


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    res = score(args[0] if args else CSV)
    if '--rows' in sys.argv:
        for k, x in res['rows'].items():
            print(f"{k:8} {x['verdict']:8} shown={x['shown'] or '—':8} closest={x['closest'] or '—':8} truth={','.join(x['truth']) or 'none'}")
    print(json.dumps({k: v for k, v in res.items() if k != 'rows'}))
