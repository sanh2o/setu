# Method

## Sources (by sha in `setu/text.py`)

| Role | Document | Note |
|---|---|---|
| a61 | Income-tax Act, 1961, as amended by Finance Act, 2026 (incometaxindia.gov.in print, extracted by Distill) | 913 sections parsed (93 printed as omitted); long-repealed sections such as 18–21 are not printed |
| a25 | Income-tax Act, 2025 (30 of 2025), as amended by Finance Act, 2026 | All 536 sections plus 354A (94 and 95 are printed "94 . (1)", with a space before the full stop) |
| nav | CBDT "New Bill 2025 Navigator V4" (13 Feb 2025): 1961 provisions → the **February 2025 draft Bill** | The draft was withdrawn; the Act came from the No. 2 Bill (Aug 2025), so numbers can differ |
| faq | CBDT FAQs on interplay and transition, 1961 → 2025 | Not used yet (for a "which Act applies" helper) |
| rulings | Distill's Library citation map (`cites`, act it1961/it2025) | 63k document×section citations; all 25k Supreme Court / High Court ones located in their texts. Dates the Library lacks are read from the judgment ("Pronounced on", "DATED :", the Supreme Court Reports head, the New Delhi sign-off), with offsets (`ruling_cite.text_date`, `date_start`, `date_end`) |

## Units

A provision is split into units at its numbered sub-sections ("(1)", "(2A)"), or at numbered clauses in a definitions
section. A "(3)" that only continues a wrapped citation ("under sub-section\n(3) of section 148A") is not a unit.

Tables. Distill's text prints a table cell by cell, so a nested table's "1." looks like a row of the outer one. The layout
text (`pdftotext -layout`, cached in `~/tbdata/setu/text/`) keeps columns: outer rows start at the left margin, nested
ones are indented. Rows are read there and found again in Distill's text by number and first words, so offsets stay
Distill's. Schedules become one unit per row ("row 8"; "PART B" restarts the numbering). Tables inside sections (2025
s.393, 394, 52 …) become rows and sub-rows ("1 row 5(i)") while the sub-section stays a unit too (the parent); an old
unit is paired with a row only when the row holds at least 80% of what its parent holds (TIGHT). On the 1961 side only
the rows count. A schedule's operative section comes from its "[See section N]".

## Labels (per unit, then per section by weight)

| Label | Rule |
|---|---|
| Identical text | equal after level-1 normalisation (footnote markers, quotes, dashes, case, spaces) |
| Same wording | equal after level-2 (also: compact citation style, every cross-reference number → §, `RENAMED` terms) |
| Minor changes | word-level similarity (difflib ratio on level-2 words) ≥ 0.90 |
| Reworded | ratio ≥ 0.60 |
| Text kept inside a larger or merged provision | ratio < 0.60 but ≥ 60% of the old unit's weighted phrases occur in the new unit |
| Partly kept | 25–60% of phrases occur |
| Rewritten | under 25% of the section's phrases survive, but one new section stands out on vocabulary (TF-IDF cosine) and heading overlap: score 0.6·cosine + 0.4·heading ≥ 0.35, ahead of the next by ≥ 0.05 |
| No counterpart found | none of the above |

A section is "Same wording" when ≥ 90% of its weight is identical or same-wording units. Otherwise: "No counterpart
found" when units with a counterpart hold under 25% of its weight, "Partly kept" under 50%, else the label holding most
weight among those units. "Text found" is the weighted share of the old section's phrases found anywhere in the new Act.
The section's 2025 provision is the one holding most of its text, unless the opening sub-section's target holds at least
half as much (OPENING): then that one. When a section has surviving text (`kept < 0.25`, not labelled "No counterpart
found" or "Rewritten") and its opening sub-section's strongest phrase match (`contain >= 0.10`) agrees with the
whole-section vocabulary+heading top candidate by a margin of at least `0.05` (`align.opening_rescue`, VERSION 3), that
corroborated target leads — preventing a secondary rule-making or boilerplate sub-section from pulling the pairing away
from the operative rule (1961 s.197 → 2025 s.395; 1961 s.206C → 2025 s.394).

**Heading match.** When a pairing is weak (no counterpart, partly kept, kept inside a larger provision, shared wording, or
under half the phrases found), a new section with the same heading takes over if each is the other's unique best by
heading words (overlap ≥ 0.75, ahead of the next by ≥ 0.10). Section numbers inside old headings are first translated
through Setu's own pairings ("section 269ST" → "section 186"). An identical heading, unique in both Acts, also overrides
a pairing that is not weak; in the whole Act that happens once (278AA → 486).

**Weak pairings** are not shown as the counterpart; the table names them as "closest wording":
- *closest*: labelled no counterpart; or matched on vocabulary alone ("Rewritten") while the CBDT draft maps elsewhere or
  drops the section;
- *shared*: the wording in common is wording another old section owns more strongly and the draft maps elsewhere or drops
  the section; or the draft drops the section and confirms the same new section as another's successor.
Where the draft points to the closest wording, the page says "Little wording kept; the draft agrees".

**Shared wording.** When the new section a pairing points to carries another old section more strongly (by ≥ 0.10 of
share), the pairing is flagged (`shared_with`). With the CBDT draft also disagreeing, pages call it a weak match
(example: 1961 s.151A went to s.532, the consolidated scheme-making power; its wording matches s.135A's successor s.260).
Otherwise it is usually a merge (1961 s.7 and s.8 → 2025 s.7).

## How good it is

Hand-checked on 2026-12-10: see `docs/REVIEW_2026-12-10.md`. After the 2026-12-18 opening-corroboration update
(`align.VERSION = 3`), all 26 shown pairings on the 73-row gold set are right (42 correct, 0 wrong, 31 unshown/weak;
precision 1.000) and zero shown pairings differ from the CBDT draft navigator (559 agree, 9 secondary).
`python3 -I tests/score_gold.py` rescores a build against the hand-checked rows.

## Known limits

- The faceless-scheme sections (142B, 151A, 157A, 231, 264A, 264B, 293D) were consolidated in 2025 s.532, whose wording is
  the same boilerplate as s.260 and s.245: weak, with the draft's 532 beside them.
- Charities (11 to 13, 115BBI) were rewritten as "registered non-profit organisation" (Chapter XVII-B): too little
  wording survives to pair them.

- "Tax year" replaces both "previous year" and "assessment year", but the assessment year is the year *after* the tax
  year: periods counted from it look one year longer in the new Act (1961 s.149 "three years and three months" = 2025
  s.282 "four years and three months"). Labels cannot see this; the pages say so.
- Provisions turned into tables in the 2025 Act (TDS rates in s.393, exemptions in Schedules II–VII) match poorly at
  unit level.
- The 1961 print's chapter labels follow the print order, which is not the Act's order; do not rely on `chapter` for a61.
- Rulings interpret the text in force for their year. A ruling on s.148 before the Finance Act, 2021 concerns a different
  section 148.
