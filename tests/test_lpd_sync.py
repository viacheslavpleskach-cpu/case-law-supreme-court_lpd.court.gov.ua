"""Офлайн-тести нормалізації в lpd_sync.build(): номери справ і позначка відступу за текстом.

Автор: В'ячеслав Плескач
Запуск: python3 -m unittest discover -s tests (з кореня репозиторію)
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import lpd_sync as L  # noqa: E402


def raw(poz):
    return {'categories': [], 'documents': [], 'positions': poz}


def poz(i, title, text, case='910/9841/20', mark=None):
    return {'id': i, 'title': title, 'text': text, 'mark': mark, 'categories': [],
            'documents': [{'id': i * 10, 'caseNumber': case, 'court_id': 1, 'date': '2021-12-17'}]}


class NormSprava(unittest.TestCase):
    def test_homohlify(self):
        self.assertEqual(L.norm_sprava('990SСGС/11/24'), '990SCGC/11/24')

    def test_kyrylychnyi_sufiks_ne_zminiuietsia(self):
        self.assertEqual(L.norm_sprava('587/1382/15-ц'), '587/1382/15-ц')
        self.assertEqual(L.norm_sprava('910/9841/20'), '910/9841/20')
        self.assertIsNone(L.norm_sprava(None))


class VidstupZaTekstom(unittest.TestCase):
    def setUp(self):
        self._palaty = L.load_palaty
        L.load_palaty = lambda: ({}, set())

    def tearDown(self):
        L.load_palaty = self._palaty

    def test_nazva_vidstupleno(self):
        rows, _, _ = L.build(raw([poz(11476, 'ВІДСТУПЛЕНО! Щодо повноважень судів', 'Текст.')]), {})
        self.assertEqual(rows[0]['poznachka'], L.MARK['modified'])
        self.assertTrue(rows[0]['poznachka_za_tekstom'])

    def test_tekst_vidstupleno_vid_vkazanoho(self):
        t = 'Висновок. Постановою від 30.08.2024 у справі № 911/1766/22 ОП КГС ВС відступлено від вказаного висновку.'
        rows, _, _ = L.build(raw([poz(1, 'Щодо угоди', t)]), {})
        self.assertTrue(rows[0]['poznachka_za_tekstom'])

    def test_pozytsiia_z_vidstupom_ne_pozn(self):
        t = 'ВП ВС відступила від висновку КАС ВС, викладеного у постанові від 13 липня 2023 року.'
        rows, _, _ = L.build(raw([poz(2, 'Щодо окладу', t)]), {})
        self.assertIsNone(rows[0]['poznachka'])
        self.assertFalse(rows[0]['poznachka_za_tekstom'])

    def test_poznachka_lpd_ne_pidminiuietsia(self):
        rows, _, _ = L.build(raw([poz(3, 'ВІДСТУПЛЕНО! Щодо', 'т', mark='indented')]), {})
        self.assertEqual(rows[0]['poznachka'], L.MARK['indented'])
        self.assertFalse(rows[0]['poznachka_za_tekstom'])

    def test_nomer_u_rishenni(self):
        rows, _, _ = L.build(raw([poz(4, 'Щодо', 'т', case='990SСGС/11/24')]), {})
        self.assertEqual(rows[0]['rishennia'][0]['sprava'], '990SCGC/11/24')


if __name__ == '__main__':
    unittest.main()
