# Setu — Income-tax Act, 1961 ↔ Income-tax Act, 2025 Bridge

An open, deterministic bridge between India's **Income-tax Act, 1961** and the **Income-tax Act, 2025** (in force **1 April 2026**).

For every section of the 1961 Act, Setu shows where its text went in the 2025 Act, how much the wording changed (word-level redlines), whether the CBDT's draft mapping agrees, and how many Supreme Court and High Court rulings cited it — plus a **100% browser-local Transition & Statutory Clock Explorer** (`clock.html`).

**Live site:** https://sanh2o.github.io/setu/ · **Companion project:** [Kar aur Kaaran](https://sanh2o.github.io/kar-kaaran/)

## First working version / How this began

When the Income-tax Act, 2025 was enacted to take effect on 1 April 2026, almost every section number changed — while sixty years of judicial precedent, forms, and practitioner memory remain filed under the 1961 numbering. Commercial publishers sell cross-reference tables, but taxpayers, small-practice chartered accountants, students, and journalists needed an open, checkable bridge built straight from the enacted statutory texts.

- **8 December 2026 (v1):** Built the first end-to-end deterministic parser and phrase-containment aligner over the enacted incometaxindia.gov.in prints of both Acts (as amended by the Finance Act, 2026), with exact character offsets, zero language models, CBDT navigator checks, and a reassessment chapter study (147–153 ↔ 279–286).
- **10 December 2026 (v2):** Hand-checked 73 hard rows (every earlier disagreement with the CBDT draft plus a random sample of "No counterpart" rows) and recorded the benchmark in `tests/gold_2026-12-10.json`. Split schedules and section tables (s.393, s.394) into rows, added heading-match rescue and weak-pairing suppression, and added chapter studies for TDS/TCS (192–206C) and capital gains (45–55A).
- **18 December 2026 (v3):** Added opening-unit corroboration (`align.opening_rescue`), resolving the last two gold-set errors (`197 → 395` and `206C → 394` with 26/26 shown gold rows right and 0 disagreements with the CBDT draft); added the zero-upload client-side **Transition & Statutory Clock Explorer** (`clock.html`); and documented the **CIT(A) / NFAC open-data gap** using aggregate-only timing statistics.

## What is in this release (built 2026-12-18)

- **Full concordance (`site/index.html`, `site/rows.json`, `site/concordance_1961_to_2025.csv`):** 914 sections of the 1961 Act (94 printed as omitted) mapped against all 537 sections and 16 schedules of the 2025 Act, with **568** rows agreeing with the CBDT draft navigator and **0** direct disagreements.
- **Zero-upload Transition & Statutory Clock Explorer (`site/clock.html`, `site/clock.js`):** 100% browser-local tool to look up sections in either direction, check the 1 April 2026 savings boundary (`2025 s.536(2)(c)` / `s.3(1)`), compute cited reassessment, assessment, rectification, revision, and appeal limitation dates, and check CBDT Circular No. 09/2024 departmental monetary limits (`1961 s.268A` ↔ `2025 s.373`). **Zero bytes uploaded; no backend, cookies, or case storage.**
- **Chapter studies with word-level redlines:**
  - `site/reassessment.html` — Reassessment (147–153 ↔ 279–286)
  - `site/tds.html` — TDS and TCS (192–206C ↔ s.393 / s.394 tables and s.390–402)
  - `site/capital-gains.html` — Capital gains (45–55A)
- **Public rulings index:** 77,254 document×section citations across the corpus. Supreme Court and High Court judgments are named (public records); ITAT orders are counted only and never named.

## How it works (zero LLM, evidence-first)

1. **Deterministic text alignment:** Every sub-section/clause/table-row of the 1961 Act is scored against every unit of the 2025 Act by rarity-weighted 4-gram phrase containment after documented normalisation (`setu/norm.py`: format, compact citation style, cross-reference numbers → `§`, and `assessment year` / `previous year` → `tax year`).
2. **Word-level labels & rescues:** Units are labelled from `Identical text` down to `Partly kept` / `No counterpart found`. Rewritten sections use TF-IDF cosine + heading overlap (`align.rescue`), opening-unit corroboration (`align.opening_rescue`), and mutual-best heading match with translated section numbers (`align.heading_rescue`). Weak or shared-boilerplate matches are never presented as counterparts — they stay visibly marked *weak* beside the CBDT draft reference.
3. **Disagreement is a feature:** The CBDT's February 2025 draft navigator maps to the withdrawn first Bill; where Setu and the draft differ or a match is weak, both are shown side by side. See [`docs/METHOD.md`](docs/METHOD.md), [`docs/DECISIONS.md`](docs/DECISIONS.md), and [`docs/REVIEW_2026-12-10.md`](docs/REVIEW_2026-12-10.md).

## Limitations & the CIT(A) / NFAC data gap

- **Not legal advice.** Setu compares statutory wording; it does not interpret the law, and a matching section number does not guarantee that older case law survives unchanged. Always verify against the official gazette text.
- **Tax year vs. assessment year shift:** Because the 2025 Act counts limitation from the end of the *tax year* rather than the *assessment year*, identical calendar limits read one year longer in 2025 wording (e.g., `1961 s.149` "three years and three months" ↔ `2025 s.282` "four years and three months").
- **Known weak chapters:** Consolidated faceless-scheme powers (`142B`, `151A`, `157A`, `231`, `264A`, `264B`, `293D` → `2025 s.532`) and rewritten charity provisions (`11–13`, `115BBI` → Chapter XVII-B registered non-profit organisations) stay visibly marked *weak* with the draft reference beside them.
- **CIT(A) / NFAC data gap:** First-appellate orders of CIT(A) and the National Faceless Appeal Centre (NFAC) are largely absent from bulk open public records. Any open litigation analysis therefore observes only disputes that reach the ITAT or courts (survivorship bias). On `index.html#data-gap`, Setu reports only verified aggregate timing medians from [Kar aur Kaaran](https://sanh2o.github.io/kar-kaaran/) (zero individual case rows, zero party names, zero bench members).

## Run locally & verify

The static site in `site/` is completely standalone and requires no build step or backend:

```sh
python3 -m http.server -d site 8000
# Open http://localhost:8000/ (Concordance) or http://localhost:8000/clock.html (Clock Explorer)
```

Run the synthetic unit test suite (requires only Python 3 standard library):

```sh
python3 -I tests/test_setu.py
```

Re-score the shipped CSV export against the 73 hand-checked gold rows:

```sh
python3 -I tests/score_gold.py site/concordance_1961_to_2025.csv --rows
```

*(Note: Re-running `setu_cli.py build` from raw official PDFs requires the local extracted-text corpus and citation database, which are not bundled in this repository; the pre-built concordance CSV, JSON, and static HTML pages are committed in `site/`.)*

## Reporting corrections

Spot a wrong pairing, a table-row discrepancy, or a statutory clock edge case? Open an issue using the **Section Mapping Correction** or **Feedback** form — citing only public statutory text or public judgments (never upload private tax notices or personal details).

## Licences

- **Code:** MIT License
- **Concordance exports & documentation:** Creative Commons Attribution 4.0 International (CC BY 4.0)
- **Quoted statutory text:** Reproduced from Government of India publications for reference and verification; not covered by either licence. See [`LICENSE`](LICENSE).
