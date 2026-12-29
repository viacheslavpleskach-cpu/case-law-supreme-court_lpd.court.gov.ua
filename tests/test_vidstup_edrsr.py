"""Офлайн-тести vidstup_edrsr.py: пошук за номером справи без суфікса (замість edrsr.py — підставний скрипт).

Автор: В'ячеслав Плескач
Запуск: python3 -m unittest discover -s tests (з кореня репозиторію)
"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import vidstup_edrsr as V  # noqa: E402

EDRSR = '''import csv, os, sys
a = sys.argv
P = ['doc_id', 'cause_num', 'adjudication_date', 'court_code', 'judgment_form']
R = %r
if a[1] == 'meta':
    w = csv.writer(open(a[a.index('--out') + 1], 'w', encoding='utf-8', newline=''), delimiter='\\t')
    w.writerow(P); w.writerows(R)
else:
    os.makedirs('texts')
    for r in csv.DictReader(open('k.tsv', encoding='utf-8'), delimiter='\\t'):
        open('texts/' + r['doc_id'] + '.txt', 'w', encoding='utf-8').write('ПОСТАНОВА ' + 'текст ' * 50)
'''


def poshuk(riadky, *zapyty):
    """riadky: (doc_id, номер, дата, код суду, форма); zapyty: (справа, дата) → (зв'язки після доповнення, кеш)."""
    with tempfile.TemporaryDirectory() as t:
        e, k = os.path.join(t, 'edrsr.py'), os.path.join(t, 'kesh.csv')
        with open(e, 'w', encoding='utf-8') as f:
            f.write(EDRSR % (riadky,))
        z = [{'sprava': s, 'data': d, 'akt': 'не знайдено в базі'} for s, d in zapyty]
        V.dopovnyty([{'vidstupleno_vid': z}], k, e, lambda t: 'колегія', log=lambda *a: None)
        return z, V.zavantazhyty(k)


class Zbih(unittest.TestCase):
    def test_zbih(self):
        for cn, ochik in (('921/310/16', 0), ('921/310/16-г/3', 1), ('921/310/16/2', 1), ('921/310/16(921/5/20)', 1),
                          ('921/310/160', None), ('921/310/1', None), ('1921/310/16', None)):
            self.assertEqual(V.zbih('921/310/16', V.norm(cn)), ochik, cn)
        self.assertEqual(V.zbih('757/34959/18', V.norm('757/34959/18–ц')), 1)      # тире замість дефіса
        self.assertIsNone(V.zbih('', '757/34959/18-ц'))


class Poshuk(unittest.TestCase):
    def test_921_310_16(self):
        (x,), _ = poshuk([('73794824', '921/310/16-г/3', '2018-04-19', '9911', 'Постанова'),
                          ('79290535', '921/310/16-г/3', '2019-01-15', '9911', 'Постанова'),
                          ('79290536', '921/310/16-г/3', '2019-01-15', '9911', 'Ухвала')], ('921/310/16', '2019-01-15'))
        self.assertEqual((x['doc_id'], x['sprava'], x['sud'], x['sklad'], x['akt']),
                         (79290535, '921/310/16-г/3', 'КГС', 'колегія', 'ідентифіковано (ЄДРСР)'))
        self.assertNotIn('sprava_u_teksti', x)       # у тексті номер був повний, суфікс відкинув vidstup_zviazky.py

    def test_nepovnyi_nomer_u_teksti(self):
        (x,), _ = poshuk([('1', '922/2416/17', '2019-01-15', '9911', 'Постанова')], ('922/2416', '2019-01-15'))
        self.assertEqual((x['sprava'], x['sprava_u_teksti']), ('922/2416/17', '922/2416'))

    def test_tochnyi_zbih_maie_perevahu(self):
        (x,), _ = poshuk([('1', '757/1/18-ц', '2019-01-15', '9931', 'Постанова'),
                          ('2', '757/1/18', '2019-01-15', '9931', 'Постанова')], ('757/1/18', '2019-01-15'))
        self.assertEqual(x['doc_id'], 2)

    def test_rizni_sufiksy_neodnoznachno(self):
        (x,), kesh = poshuk([('1', '757/1/18-ц', '2019-01-15', '9931', 'Постанова'),
                             ('2', '757/1/18-к', '2019-01-15', '9941', 'Постанова')], ('757/1/18', '2019-01-15'))
        self.assertFalse(x.get('doc_id'))
        self.assertIsNone(x['sud'])
        self.assertEqual(x['akt'], 'ймовірно')
        self.assertIn('різні справи (757/1/18-к, 757/1/18-ц)', x['rekvizyty'])
        self.assertEqual(kesh[('757/1/18', '2019-01-15')]['inshi_doc_id'], '1,2')

    def test_insha_data_ne_zbihaietsia(self):
        (x,), kesh = poshuk([('1', '757/1/18-ц', '2019-01-16', '9931', 'Постанова')], ('757/1/18', '2019-01-15'))
        self.assertFalse(x.get('doc_id'))
        self.assertTrue(kesh[('757/1/18', '2019-01-15')]['prymitka'].startswith('не знайдено'))


if __name__ == '__main__':
    unittest.main()
