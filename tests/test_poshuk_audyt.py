"""Офлайн-тести за аудитом «Судова практика у документах ВРП» (раунд 1, уточнення раунду 2): № 10–14.

Автор: В'ячеслав Плескач. З 20.12.2026. Запуск з кореня репозиторію: python3 -I -m unittest discover -s tests
Без мережі: штучна база позицій у тимчасовій теці (poshuk.ROOT підміняється) і функції vidstup_zviazky.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import poshuk as P  # noqa: E402
import vidstup_zviazky as V  # noqa: E402


def ns(**kw):
    base = dict(bez_kolehii=False, haluz='', typ='', pidtyp='', riven=None, sud='', rubryka='', sprava='',
                poznachka=False, limit=5, dajdzhesty=False, tekst=False, zapyt='')
    base.update(kw)
    return SimpleNamespace(**base)


def baza(t, pozytsii):
    os.makedirs(os.path.join(t, 'data'), exist_ok=True)
    with open(os.path.join(t, 'data', 'pozytsii.jsonl'), 'w', encoding='utf-8') as f:
        for r in pozytsii:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')


def pozytsiia(i, rishennia, riven=2, riven_nazva='Велика Палата', sud='КАС'):
    return dict(id=i, riven=riven, riven_nazva=riven_nazva, sud=sud, nazva='тест', tekst='тест', poznachka='',
                link=f'https://lpd.court.gov.ua/legal-position/{i}', rubryky=[], rishennia=rishennia)


def vyvid(t, a, f=None):
    out = io.StringIO()
    with patch.object(P, 'ROOT', t), patch.object(P, 'load_klas', return_value={}), contextlib.redirect_stdout(out):
        (f or P.search_positions)(a, P.patterns(a.zapyt) if a.zapyt else [])
    return out.getvalue()


class N10DruheRishennia(unittest.TestCase):
    """№ 10: збіг за --sprava друкується окремо; роль за порядком не присвоюється."""

    def test_zbih_b_bez_roli_a(self):
        with tempfile.TemporaryDirectory() as t:
            baza(t, [pozytsiia(1, [dict(sprava='100/01', data='2020-01-01', edrsr='A'),
                                   dict(sprava='200/02', data='2021-01-01', edrsr='B')])])
            v = vyvid(t, ns(sprava='200/02'))
        self.assertIn('збіг за --sprava: 2021-01-01 № 200/02', v)
        self.assertIn('B', v)
        self.assertNotIn('основн', v.lower())
        self.assertIn('роль у позиції не визначено', v)

    def test_pidtverdzhena_rol(self):
        """Другий приклад раунду 2: роль A підтверджено полем бази (постанова, якою відступлено)."""
        with tempfile.TemporaryDirectory() as t:
            baza(t, [pozytsiia(2, [dict(sprava='100/01', data='2022-01-01', edrsr='A', vidstup=True),
                                   dict(sprava='200/02', data='2021-01-01', edrsr='B')])])
            v = vyvid(t, ns(sprava='100/01'))
        self.assertIn('роль: постанова, якою відступлено від позиції', v)


class N11Sufiks(unittest.TestCase):
    def test_matrytsia(self):
        self.assertEqual([P.case_match('111/22' + s, '111/22-ц') for s in ('-к', '-c', '', '-ц')],
                         [False, True, True, True])

    def test_nepovnyi_zbih_poznachenyi(self):
        self.assertEqual(P.case_match_detail('111/22', '111/22-ц'), (True, True))
        self.assertEqual(P.case_match_detail('111/22-ц', '111/22-ц'), (True, False))
        self.assertEqual(P.case_match_detail('111/22-к', '111/22-ц'), (False, False))

    def test_p14(self):
        self.assertTrue(P.case_match('990SCGC/11/24', '990SСGС/11/24'))

    def test_nepovnyi_u_vyvodi(self):
        with tempfile.TemporaryDirectory() as t:
            baza(t, [pozytsiia(3, [dict(sprava='111/22-ц', data='2022-01-01', edrsr='C')])])
            v = vyvid(t, ns(sprava='111/22'))
        self.assertIn('неповний збіг', v)


class NomerSpravy(unittest.TestCase):
    """24.12.2026 (повний аудит 23.12.2026, № 2): «№ …», «справа № …» — той самий запит; 0 за --sprava — з поясненням."""
    def pusk(self, sprava):
        with tempfile.TemporaryDirectory() as t:
            baza(t, [pozytsiia(3, [dict(sprava='111/22/23-ц', data='2022-01-01', edrsr='C')])])
            out = io.StringIO()
            with patch.object(P, 'ROOT', t), patch.object(P, 'load_klas', return_value={}), contextlib.redirect_stdout(out), \
                    patch.object(sys, 'argv', ['poshuk.py', '--sprava', sprava]):
                try:
                    P.main()
                except SystemExit as e:
                    return str(e)
            return out.getvalue()

    def test_rivnist(self):
        etalon = self.pusk('111/22/23-ц')
        self.assertIn('Знайдено позицій: 1', etalon)
        for z in ('№ 111/22/23-ц', '№111/22/23-ц', 'справа № 111/22/23-ц', 'у справі № 111/22/23-ц', '«111/22/23-ц»'):
            self.assertEqual(self.pusk(z), etalon, z)

    def test_nul_i_pomylky(self):
        self.assertIn('не означає', self.pusk('111/99/23'))
        self.assertIn('«111/22/23-ц»', self.pusk('111/22/2023-ц'))
        for z in ('', 'абв', '111/22/23, 111/23/23', '111/22/23 111/23/23'):
            self.assertIn('--sprava', self.pusk(z), z)
        for n in ('990SCGC/12/24', '1-кп-2223/24', '10/б-711'):
            self.assertEqual(P.nomer_spravy('справа № ' + n), n)


class N12Sklad(unittest.TestCase):
    """№ 12: рівень позиції ≠ склад акта; склад — для кожного рішення з джерелом або «не визначено»."""

    def test_riven_i_sklad_okremo(self):
        with tempfile.TemporaryDirectory() as t:
            baza(t, [pozytsiia(13725, [
                dict(sprava='380/14631/25', data='2026-11-25', sud='КАС', sklad='колегія', sklad_dzherelo='шапка рішення'),
                dict(sprava='990/156/23', data='2024-07-11', sud='Велика Палата', sklad=None, sklad_dzherelo=None)])])
            v = vyvid(t, ns(sprava='380/14631/25'))
        self.assertIn('рівень позиції: Велика Палата', v)
        self.assertNotIn('Велика Палата | КАС', v)
        self.assertIn('склад: колегія (джерело: шапка рішення)', v)
        with tempfile.TemporaryDirectory() as t:
            baza(t, [pozytsiia(13725, [
                dict(sprava='990/156/23', data='2024-07-11', sud='Велика Палата', sklad=None, sklad_dzherelo=None)])])
            v = vyvid(t, ns(sprava='990/156/23'))
        self.assertIn('склад не визначено', v)


class N13Vidstup(unittest.TestCase):
    """№ 13: факт відступу й ідентифікація акта — окремо; недатований збіг з двома постановами — обидві, «ймовірно»."""

    def riadky(self):
        zminena = dict(id=1, poznachka='Змінено (від позиції відступлено)', riven=4, riven_nazva='Палата', sud='КАС',
                       tekst='Від цього висновку відступлено.', nazva='x',
                       rishennia=[dict(id=11, sprava='100/1/20', data='2020-01-01', sklad='палата')])
        z_vidstupom = dict(id=2, poznachka='З відступом', riven=2, riven_nazva='Велика Палата', sud='КАС', nazva='y',
                           tekst='Велика Палата відступила від висновку, викладеного у постанові у справі № 100/1/20.',
                           rishennia=[dict(id=21, sprava='300/3/22', data='2022-05-05', sklad='ВП')])
        insha = dict(id=3, poznachka='', riven=4, riven_nazva='Палата', sud='КАС', nazva='z', tekst='',
                     rishennia=[dict(id=31, sprava='100/1/20', data='2021-03-03', sklad='колегія', doc_id=7)])
        return [zminena, z_vidstupom, insha]

    def test_nedatovanyi_dva_kandydaty(self):
        rows = self.riadky()
        V.link_indented(rows, cache_dir=None, online=False, log=lambda *x: None)
        v = rows[1]['vidstupleno_vid']
        self.assertTrue(v, rows[1])
        x = v[0]
        self.assertEqual(x['nadiinist'], 'підтверджено')          # факт відступу — з тексту позиції
        self.assertEqual(x['akt'], 'ймовірно')                    # акт без дати не ідентифіковано
        self.assertEqual({k['data'] for k in x['kandydaty']}, {'2020-01-01', '2021-03-03'})

    def test_datovanyi_odyn(self):
        rows = self.riadky()
        rows[1]['tekst'] = 'Велика Палата відступила від висновку, викладеного у постанові від 01.01.2020 у справі № 100/1/20.'
        V.link_indented(rows, cache_dir=None, online=False, log=lambda *x: None)
        x = rows[1]['vidstupleno_vid'][0]
        self.assertEqual((x['akt'], x['data']), ('ідентифіковано', '2020-01-01'))

    def test_staryi_zapys_u_vyvodi(self):
        """Дані, зібрані до 20.12.2026 (без поля akt), --id показує як неперевірену ідентифікацію."""
        with tempfile.TemporaryDirectory() as t:
            r = pozytsiia(5, [dict(sprava='300/3/22', data='2022-05-05')])
            r['poznachka'] = 'З відступом'
            r['vidstupleno_vid'] = [dict(sprava='100/1/20', data='2021-03-03', sklad='колегія', sud='КАС',
                                         dzherelo='текст позиції', nadiinist='підтверджено')]
            baza(t, [r])
            out = io.StringIO()
            with patch.object(P, 'ROOT', t), patch.object(P, 'load_klas', return_value={}), contextlib.redirect_stdout(out):
                P.show_id(SimpleNamespace(id=[5]))
        self.assertIn('акт не перевірено', out.getvalue())


class N14Dajdzhesty(unittest.TestCase):
    def kataloh(self, t, z_tekstom=True):
        os.makedirs(os.path.join(t, 'dajdzhesty', 'tekst'))
        json.dump([dict(id='d1', sud='КАС', typ='Огляд', rik='2025', nazva='Огляд 1', dzherelo='u1', pdf=''),
                   dict(id='d2', sud='КАС', typ='Огляд', rik='2024', nazva='Огляд 2', dzherelo='u2', pdf='')],
                  open(os.path.join(t, 'dajdzhesty', 'katalog.json'), 'w', encoding='utf-8'))
        with open(os.path.join(t, 'dajdzhesty', 'zmist_usi.tsv'), 'w', encoding='utf-8') as f:
            f.write('id\tsud\ttyp\trik\tdajdzhest\tstorinka\tpunkt\n')
            f.write('d1\tКАС\tОгляд\t2025\tОгляд 1\t3\tСтрок звернення до суду\n')
        if z_tekstom:
            import gzip
            with gzip.open(os.path.join(t, 'dajdzhesty', 'tekst', 'd1.txt.gz'), 'wt', encoding='utf-8') as f:
                f.write('стор. 1\fстрок звернення до суду\f')

    def test_uspishnyi(self):
        with tempfile.TemporaryDirectory() as t:
            self.kataloh(t)
            v = vyvid(t, ns(zapyt='строк* звернення', dajdzhesty=True), P.search_digests)
        self.assertIn('Знайдено пунктів змісту: 1', v)
        self.assertIn('лише вказівка', v)

    def test_nesumisnyi_kliuch(self):
        a = ns(zapyt='строк*', dajdzhesty=True, sprava='200/02')
        self.assertEqual(P.nesumisni_z_dajdzhestamy(a), ['--sprava'])
        with patch.object(sys, 'argv', ['poshuk.py', 'строк*', '--dajdzhesty', '--sprava', '200/02']):
            with self.assertRaises(SystemExit) as e:
                P.main()
        self.assertIn('--sprava', str(e.exception))
        self.assertIn('несумісн', str(e.exception))

    def test_vidsutnii_fail_vydno(self):
        with tempfile.TemporaryDirectory() as t:
            self.kataloh(t)
            v = vyvid(t, ns(zapyt='строк*', dajdzhesty=True, tekst=True), P.search_digests)
        self.assertIn('без файлу тексту: 1 (d2)', v)


if __name__ == '__main__':
    unittest.main()


class Zviazky(unittest.TestCase):
    """lpd_sync.py --zviazky (з 20.12.2026): перерахунок зв'язків відступу без lpd; повторний запуск нічого не змінює."""

    def test_perepakhunok_i_povtor(self):
        import lpd_sync as L
        rows = N13Vidstup().riadky()
        for r in rows:
            r.update(link='', rubryky=[], rubryky_id=[], opublikovano='', stvoreno='', zmineno='', data_rishennia=None)
            for d in r['rishennia']:
                d.setdefault('edrsr', None)
        with tempfile.TemporaryDirectory() as t:
            data, views = os.path.join(t, 'data'), os.path.join(t, 'pokazhchyky')
            os.makedirs(data)
            with open(os.path.join(data, 'pozytsii.jsonl'), 'w', encoding='utf-8') as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + '\n')
            with patch.object(L, 'DATA', data), patch.object(L, 'VIEWS', views), patch.object(L, 'CACHE', os.path.join(t, 'cache')), \
                    contextlib.redirect_stdout(io.StringIO()):
                L.zviazky(SimpleNamespace(edrsr=None))
                pershyi = open(os.path.join(data, 'pozytsii.jsonl'), encoding='utf-8').read()
                L.zviazky(SimpleNamespace(edrsr=None))
                druhyi = open(os.path.join(data, 'pozytsii.jsonl'), encoding='utf-8').read()
            z = {json.loads(l)['id']: json.loads(l) for l in pershyi.splitlines()}
        self.assertEqual(pershyi, druhyi)
        # повний ланцюг: позиція «Змінено» #1 має одне рішення — акт ідентифіковано через неї
        x = z[2]['vidstupleno_vid'][0]
        self.assertEqual((x['akt'], x['dzherelo']), ('ідентифіковано', 'позиція #1 «Змінено»'))
        self.assertIn('akt', z[1]['vidstupleno_u'][0])
