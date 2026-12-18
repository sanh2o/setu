"""Tests: python3 -I tests/test_setu.py (from main/). Each synthetic case is a quirk found in the real prints."""
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from setu import align, deptmap, norm, parse, report, rulings, text as T  # noqa: E402
import score_gold  # noqa: E402

PAGE = 'Income Tax Department\n\nMinistry of Finance, Government of India\n'


def doc(*parts):
    return ''.join(parts)


class TestParse(unittest.TestCase):
    def sections(self, txt, act='a25'):
        provs, st = parse.parse_act(act, txt)
        return {p.num: p for p in provs}, st, txt

    def test_heading_then_number(self):
        P, _, _ = self.sections(doc(PAGE, 'Short title.\n1. (1) This Act may be called the Test Act.\n(2) It extends to India.\n',
                                    'Definitions.\n2. In this Act,—\n(1) "a" means b;\n'))
        self.assertEqual(sorted(P), ['1', '2'])
        self.assertEqual([u.label for u in P['1'].units], ['1', '2'])

    def test_footnote_zone_is_not_body(self):
        txt = doc(PAGE, 'Income escaping assessment.\n147. If any income 76[not being less] has escaped assessment.\n\n',
                  '76. Ins. by Act No. 4 of 2026, w.e.f. 1-3-2026.\n', PAGE, 'Issue of notice.\n148. (1) Before making the assessment.\n')
        P, _, src = self.sections(txt, 'a61')
        body = parse.provision_text(src, P['147'])
        self.assertNotIn('Ins. by Act', body)
        self.assertEqual(P['147'].footnotes[0][0], '76')

    def test_footnote_quote_spills_to_next_page(self):
        txt = doc(PAGE, 'Return of income.\n139. (1) Every person shall file.\n\n',
                  '54. Sub. by Act No. 4 of 2026. Prior to its substitution, Explanation 2 read as under :\n',
                  'Ministry of Finance, Government of India\n', "'Explanation 2.—In this sub-section, \"due date\" means,—\n",
                  "(a) the 31st day of October.'\n", '55. Ins. by Act No. 7 of 2025.\n', PAGE, 'Advance tax.\n140. (1) Tax shall be paid.\n')
        P, _, src = self.sections(txt, 'a61')
        self.assertNotIn('due date', parse.provision_text(src, P['139']))
        self.assertNotIn('Ins. by', parse.provision_text(src, P['139']))
        self.assertIn('140', P)

    def test_table_rows_are_not_sections(self):
        txt = doc(PAGE, 'Charge.\n45. (1) Tax at the rates in the Table:\n1st April, 2012.\n10. Laying a pipeline.\n',
                  '1st April, 2014.\n11. Setting up a plant.\nIncome.\n46. (1) Income shall be.\n')
        P, st, _ = self.sections(txt)
        self.assertEqual(sorted(P), ['45', '46'])

    def test_bare_bracket_no_space_and_soft_hyphen(self):
        txt = doc(PAGE, 'Fee.\n427.(1) Without prejudice.\nFee for return.\n428.Without prejudice to this Act.\n',
                  '[Contravention of order.]\n429.\xadWhoever contravenes.\n')
        P, _, _ = self.sections(txt)
        self.assertEqual(sorted(P), ['427', '428', '429'])

    def test_space_before_full_stop(self):   # 2025 sections 94 and 95 are printed "94 . (1)"
        txt = doc(PAGE, 'Deductions.\n93. (1) The income.\n', PAGE, 'Amounts not deductible.\n94 . (1) Irrespective of section 93.\n(2) The provisions.\n',
                  PAGE, 'Profits chargeable to tax.\n95 . The provision of section 38.\n')
        P, _, _ = self.sections(txt)
        self.assertEqual(sorted(P, key=parse.num_key), ['93', '94', '95'])
        self.assertEqual([u.label for u in P['94'].units], ['1', '2'])

    def test_print_out_of_order(self):   # 1961 print has section 150 before 149
        txt = doc(PAGE, 'Sanction.\n148A. (1) Before.\nProvision for cases.\n150.(1) Notwithstanding.\nTime limit for notices.\n149. (1) No notice.\n')
        P, _, _ = self.sections(txt, 'a61')
        self.assertEqual(sorted(P, key=parse.num_key), ['148A', '149', '150'])

    def test_wrapped_citation_is_not_a_subsection(self):
        txt = doc(PAGE, 'Notice.\n148. (1) A copy of the order passed under sub-section\n(3) of section 148A shall be given.\n(2) The return.\n')
        P, _, _ = self.sections(txt, 'a61')
        self.assertEqual([u.label for u in P['148'].units], ['1', '2'])

    def test_marker_alone_on_a_line(self):
        txt = doc(PAGE, 'Income escaping assessment.\n147. If any income has escaped.\n', PAGE, '74\n\n[Assessing Officer.\n\n147A.Notwithstanding anything.\n')
        P, _, src = self.sections(txt, 'a61')
        self.assertIn('147A', P)
        self.assertNotIn('74', parse.provision_text(src, P['147']))

    def test_stars_only_section_is_omitted(self):   # 2025 s.443 and s.447 print "443.9[***]" (omitted by the Finance Act, 2026)
        P, _, _ = self.sections(doc(PAGE, 'Penalty in respect of certain income.\n443.9[***]\nPenalty for benefits.\n444. (1) A penalty.\n'))
        self.assertEqual(P['443'].status, 'omitted')
        self.assertEqual(P['444'].status, 'in_force')

    def test_heading_does_not_take_last_table_line(self):   # 2025 s.395 read "(b) 20% of ... rupees.\" Certificates."
        P, _, _ = self.sections(doc(PAGE, 'Collection.\n394. (1) Tax at the rate:\n(b) 20% of amount exceeding ten lakh rupees."\n',
                                    'Certificates.\n395. (1) Where the Assessing Officer is satisfied.\n'))
        self.assertEqual(P['395'].heading, 'Certificates.')

    def test_schedule_rows_from_layout(self):
        # Distill prints cells one per line, so a nested table's "1." looks like an outer row; the layout indents it
        txt = doc(PAGE, 'SCHEDULE II\n[See section 11]\nINCOME NOT TO BE INCLUDED\nTable\n1.\n\nAgricultural income.\n\nNil.\n',
                  '2.\n\nAny sum received under a life insurance\npolicy.\nSl.\n1.\n1st April, 2003 to 31st\n2.\n1st April, 2012\n',
                  '3.\n\nAny payment from a provident fund\n(a) conditions.\n')
        lay = ('                 SCHEDULE II\n                 [See section 11]\n'
               '1.             Agricultural income.                       Nil.\n'
               '2.             Any sum received under a life insurance     (a) The insurance policies\n'
               '                                                    1.   1st April, 2003 to 31st Premium\n'
               '                                                    2.   1st April, 2012 to 31st Premium\n'
               '3.    Any payment from a provident fund to which         (a) conditions\n')
        provs, st = parse.parse_act('a25', txt, lay)
        P = {p.num: p for p in provs}
        self.assertEqual(P['Sch-II'].see, '11')
        self.assertEqual([u.label for u in P['Sch-II'].units], ['', 'row 1', 'row 2', 'row 3'])
        self.assertIn('2003', parse.unit_text(txt, P['Sch-II'].units[2]))   # the nested table stays inside row 2

    def test_section_table_rows_keep_parent(self):
        txt = doc(PAGE, 'Tax to be deducted at source.\n393. (1) Where any income specified in the Table below is paid,—\nTABLE\n',
                  '1. Commission or brokerage\n(i) Any income by way of commission for insurance business.\n',
                  '(ii) Any income by way of brokerage.\n2. Rent\n(i) Any income by way of rent.\n(2) Where any sum is paid to a non-resident.\n')
        lay = ('Tax to be deducted at source.\n393. (1) Where any income specified in the Table below is paid,—\n                TABLE\n'
               '1. Commission or brokerage\n            (i) Any income by way of commission for insurance       Any person.\n'
               '           (ii) Any income by way of brokerage.                  Specified person.\n'
               '2. Rent\n            (i) Any income by way of rent.                           Any person.\n'
               '      (2) Where any sum is paid to a non-resident.\n')
        provs, st = parse.parse_act('a25', txt, lay)
        u = {p.num: p for p in provs}['393'].units
        self.assertEqual([x.label for x in u], ['1', '1 opening', '1 row 1', '1 row 1(i)', '1 row 1(ii)', '1 row 2', '1 row 2(i)', '2'])
        self.assertEqual([x.parent for x in u], [None, 0, 0, 0, 0, 0, 0, None])


class TestNavigator(unittest.TestCase):
    def test_targets_of_a_cell(self):
        self.assertEqual(deptmap.new_bases('29, 30, 31, 32'), ['29', '30', '31', '32'])
        self.assertEqual(deptmap.new_bases('393(1)[Table: S.No. 5(ii) & 5(iii)] , 393(4)[Table: S.No. 7]'), ['393'])
        self.assertEqual(deptmap.new_bases('Schedule II(Table: S. No. 1)'), ['Sch-II'])
        self.assertEqual(deptmap.new_bases('48, Schedule IX'), ['48', 'Sch-IX'])
        self.assertEqual(deptmap.new_bases('Redundant'), [])
        self.assertEqual(deptmap.sched_row('Schedule III(Table: S. No. 8)'), '8')

    def test_cell_printed_around_its_row(self):   # the right-hand cell of 193 sits one line above and one below its row
        pad = ' ' * 100
        lay = ('  192A    Payment of accumulated balance.' + ' ' * 60 + '393(1)[Table: S.No. 4(iv)]\n'
               + pad + '393(1)[Table: S.No. 5(i)],\n'
               ' 193     Interest on Securities.\n'
               + pad + '393(4)[Table: S.No. 6]\n'
               + pad + '393(1)[Table: S.No. 7],\n'
               ' 194     Dividends.\n'
               + pad + '393(4)[Table: S.No.10]\n')
        rs = {r['old_ref']: r for r in deptmap.parse_rows(lay)}
        self.assertEqual(rs['193']['new_ref'], '393(1)[Table: S.No. 5(i)], 393(4)[Table: S.No. 6]')
        self.assertEqual(rs['194']['new_ref'], '393(1)[Table: S.No. 7], 393(4)[Table: S.No.10]')
        self.assertEqual(rs['192A']['new_all'], ['393'])


class TestRulingDates(unittest.TestCase):   # forms seen in the corpus (2026-12-10)
    def d(self, t):
        r = rulings.date_from_text(t)
        return r[0] if r else None

    def test_bombay_header(self):
        self.assertEqual(self.d('CORAM :\n\nJ.P. DEVADHAR AND\nM.S. SANKLECHA, JJ.\n\nDATED :\n\n7TH FEBRUARY, 2013\n\nP.C. :-'), '2013-02-07')
        self.assertEqual(self.d('CORAM : M.S. SANKLECHA &\nA.K. MENON, J.J.\nDATED : 5 th AUGUST, 2016.\nP.C.'), '2016-08-05')
        self.assertEqual(self.d('CORAM: V. C. DAGA AND A. S. AGUIAR JJ.\nDate: 19th July, 2005.\nP. C.:'), '2005-07-19')

    def test_pronounced_beats_reserved_date(self):
        t = 'Date : 10 January 2022\nJUDGMENT PRONOUNCED ON : 22nd April, 2022\n'
        self.assertEqual(self.d(t), '2022-04-22')

    def test_supreme_court_reports_head(self):
        self.assertEqual(self.d('A\n\nCOMMISSIONER OF INCOME TAX\nv.\nP. MOHANAKALA\nMAY 15, 2007\n\nB\n[S.H. KAPADIA AND B. SUDERSHAN REDDY, JJ.)'), '2007-05-15')

    def test_dates_inside_sentences_are_not_taken(self):
        self.assertIsNone(self.d('The assessee replied to the notice\ndated 30.3.1994 and the order\ndated\n\n1st\n\nOctober 1971 was set aside.'))
        self.assertIsNone(self.d('Order dated 17.12.2009 passed by the Tribunal is challenged.'))

    def test_sign_off(self):
        self.assertEqual(self.d('x' * 4000 + '\n.....................J.\n(ASHOK BHUSHAN)\nNEW DELHI;\nMARCH 05, 2019.'), '2019-03-05')

    def test_ruling_pan_scrubbed(self):
        li = report._ruling_li(dict(
            court='Bombay HC', date='2025-01-01', text_date='', url='https://example.com/x.pdf', sha='abcdef1234',
            title='Bombay High Court — ABC LTD ABCDE1234F (2025)',
            quote='Notice for PAN ABCDE1234F under section 148',
        ))
        self.assertNotIn('ABCDE1234F', li)
        self.assertIn('[PAN redacted]', li)


class TestNorm(unittest.TestCase):
    def test_chain_and_xref(self):
        self.assertEqual(norm.level2('under clause (b) of sub-section (3) of section 148A, for the assessment year'),
                         'under section § for the tax year'.replace('§ for', '§, for'))

    def test_roman_numeral_does_not_eat_next_word(self):
        self.assertIn('issue a notice', norm.level2('subject to section\n148A, issue a notice'))

    def test_markers_removed(self):
        self.assertEqual(norm.level1('76[not being less] than'), 'not being less than')


class TestAlignLabels(unittest.TestCase):
    def u(self, s):
        t2 = norm.level2(s)
        return dict(t1=norm.level1(s), t2=t2, w2=norm.words(t2))

    def test_same_wording_ignores_xrefs_and_years(self):
        a = self.u('the Assessing Officer may, subject to sections 148 to 153, reassess for the assessment year')
        b = self.u('the Assessing Officer may, subject to sections 280 to 286, reassess for the tax year')
        self.assertEqual(align.label(a, b, 1.0)[0], 'same_wording')

    def test_one_long_unmatched_unit_does_not_sink_the_section(self):   # 1961 s.14A, s.80D, s.263 read "No counterpart" in v1
        self.assertEqual(align.section_label({'minor': 3.0, 'partial': 1.0, 'not_found': 4.5}, 8.5), 'partial')
        self.assertEqual(align.section_label({'reworded': 5.0, 'not_found': 4.0}, 9.0), 'reworded')
        self.assertEqual(align.section_label({'partial': 1.0, 'not_found': 9.0}, 10.0), 'not_found')

    def test_heading_numbers_translated(self):   # 1961 s.271DA "... section 269ST" is 2025 s.451 "... section 186"
        a = align.head_tokens('Penalty for failure to comply with provisions of section 269ST.', {'269st': '186'})
        self.assertEqual(a, align.head_tokens('Penalty for failure to comply with provisions of section 186.'))
        self.assertNotEqual(a, align.head_tokens('Penalty for failure to comply with provisions of section 185.'))

    def test_opening_corroborates_vocabulary(self):
        # Secondary sub-section (2A) won on verbatim rule-making text (-> 400), while opening (1) + whole-section
        # vocabulary independently point to 395 with margin >= REWRITE_MARGIN.
        sm_rows = [
            dict(pid='a61:197', primary='a25:400', label='partial', kept=0.205, targets=[('a25:400', 0.164)],
                 rewrite=dict(score=0.224, cosine=0.208, heading=0.25, margin=0.078, candidate='a25:395')),
            # A not_found row must NOT be promoted by opening_rescue (keeps dropped/obsolete sections unshown)
            dict(pid='a61:999', primary=None, label='not_found', kept=0.0, targets=[],
                 rewrite=dict(score=0.18, cosine=0.25, heading=0.0, margin=0.06, candidate='a25:289')),
        ]
        unit_rows = [
            dict(uid='a61:197|0', pid='a61:197'),
            dict(uid='a61:197|2', pid='a61:197'),
            dict(uid='a61:999|0', pid='a61:999'),
        ]
        pairs = [('a61:197|0', 'a25:395|0', 0.118), ('a61:197|2', 'a25:400|3', 0.546), ('a61:999|0', 'a25:289|0', 0.11)]
        n = align.opening_rescue(sm_rows, unit_rows, pairs)
        self.assertEqual(n, 1)
        self.assertEqual(sm_rows[0]['primary'], 'a25:395')
        self.assertEqual(sm_rows[0]['targets'][0][0], 'a25:395')
        self.assertIsNone(sm_rows[1]['primary'])


DB = T.DATA / 'setu.sqlite'


@unittest.skipUnless(DB.exists(), 'no build yet')
class TestRealBuild(unittest.TestCase):
    """Regression on the real build: pairings checked by hand on 2026-12-08."""
    @classmethod
    def setUpClass(cls):
        cls.c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)

    def primary(self, n):
        r = self.c.execute('SELECT primary_pid, label, shared_with FROM section_map WHERE old_pid=?', (f'a61:{n}',)).fetchone()
        return r

    def test_reassessment_chain(self):
        for old, new in (('147', '279'), ('148', '280'), ('148A', '281'), ('149', '282'), ('150', '283'), ('151', '284'), ('152', '285'), ('153', '286')):
            self.assertEqual(self.primary(old)[0], f'a25:{new}', old)

    def test_rewritten_sections(self):
        for old, new in (('43B', '37'), ('43C', '40'), ('64', '99'), ('40A', '36')):
            p = self.primary(old)
            self.assertEqual((p[0], p[1]), (f'a25:{new}', 'rewritten'), old)

    def test_shared_wording_flagged(self):   # 151A went to s.532 (schemes); its wording matches 135A's successor s.260
        self.assertEqual(self.primary('151A')[2], 'a61:135A')
        self.assertEqual(self.c.execute("SELECT weak FROM section_map WHERE old_pid='a61:151A'").fetchone()[0], 'shared')

    def test_paired_by_heading(self):   # 2026-12-10 review: wrong in v1, right by heading (all agree with the CBDT draft)
        for old, new in (('80U', '154'), ('115BAB', '201'), ('275A', '473'), ('278AA', '486'), ('284', '504'), ('271DA', '451'), ('80-IB', '141')):
            self.assertEqual(self.primary(old)[0], f'a25:{new}', old)

    def test_opening_subsection_leads(self):   # 194C's definitions went to 402, its rule to the s.393 table
        self.assertEqual(self.primary('194C')[0], 'a25:393')

    def test_tds_certificate_and_tcs_table(self):   # 2026-12-18 opening corroboration: 197 -> 395, 206C -> 394
        self.assertEqual(self.primary('197')[0], 'a25:395')
        self.assertEqual(self.primary('206C')[0], 'a25:394')
        for old in ('197', '206C'):
            self.assertIsNone(self.c.execute('SELECT weak FROM section_map WHERE old_pid=?', (f'a61:{old}',)).fetchone()[0], old)

    def test_boilerplate_of_obsolete_sections_is_weak(self):   # fringe benefit tax 'Assessment' is not 2025 s.270 (that is s.143's)
        for old in ('115WE', '115P', '245L'):
            self.assertEqual(self.c.execute('SELECT weak FROM section_map WHERE old_pid=?', (f'a61:{old}',)).fetchone()[0], 'shared', old)

    def test_schedule_and_its_section(self):   # 33AB went to s.48 with Schedule IX; 10(5), travel concession, to Schedule III row 8
        self.assertEqual(self.primary('33AB')[0], 'a25:48')
        self.assertEqual(self.c.execute("SELECT see FROM provision WHERE pid='a25:Sch-IX'").fetchone()[0], '48')
        self.assertEqual(self.c.execute("SELECT verdict FROM nav_unit WHERE old_unit='a61:10|(5)'").fetchone()[0], 'agree')

    def test_navigator_cells_read(self):   # v1 read 'Interest' as the draft target of 193
        r = self.c.execute("SELECT draft, verdict FROM nav_check WHERE old='193'").fetchone()
        self.assertIn('393(1)', r[0])
        self.assertNotEqual(r[1], 'differ')
        n = dict(self.c.execute('SELECT verdict, COUNT(*) FROM nav_check GROUP BY verdict').fetchall())
        self.assertLessEqual(n.get('differ', 0), 3)

    def test_gold_set(self):   # tests/gold_2026-12-10.json: 73 rows read by hand; floors updated after 2026-12-18 fix
        res = score_gold.score()
        self.assertGreaterEqual(res['precision_shown'], 0.90, res)
        self.assertEqual(res['wrong'], 0, {k: v for k, v in res['rows'].items() if v['verdict'] == 'wrong'})
        self.assertGreaterEqual(res['correct'], 42)

    def test_coverage(self):
        n25 = self.c.execute("SELECT COUNT(*) FROM provision WHERE act='a25' AND kind='section'").fetchone()[0]
        n61 = self.c.execute("SELECT COUNT(*) FROM provision WHERE act='a61' AND kind='section'").fetchone()[0]
        self.assertEqual(n25, 537)          # 536 plus 354A (inserted by the Finance Act, 2026)
        self.assertGreaterEqual(n61, 900)


if __name__ == '__main__':
    unittest.main(verbosity=1)
