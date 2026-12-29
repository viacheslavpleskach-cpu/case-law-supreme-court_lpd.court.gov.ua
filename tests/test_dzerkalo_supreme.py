"""Офлайн-тест dzerkalo_supreme.py: новий дайджест, якого ще немає в каталозі, одразу має дату оприлюднення.

Автор: В'ячеслав Плескач
Запуск: python3 -m unittest discover -s tests (з кореня репозиторію)
"""
import contextlib, csv, gzip, io, json, os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import dzerkalo_supreme as D  # noqa: E402

PDF = 'https://court.gov.ua/storage/portal/supreme/ogliady/'
STARYI = {'id': 'aa', 'sud': 'КАС', 'typ': 'Тематичний', 'nazva': 'Старий', 'pdf': D.LPD_PDF + 'aa', 'dzherelo': PDF + 'Staryi.pdf'}
LPD = [{'digestId': 'bb', 'typeLabel': 'ККС • Періодичні огляди', 'title': ' Огляд ККС за листопад ', 'externalUrl': PDF + 'Novyi.pdf'},
       {'digestId': 'aa', 'typeLabel': 'КАС • Тематичні огляди', 'title': 'Старий', 'externalUrl': PDF + 'Staryi.pdf'}]
ANONSY = [{'url': 'https://supreme.court.gov.ua/a/2/', 'nid': '2', 'nazva': 'Огляд ККС', 'data': '23 грудня 2026, 14:24', 'pdf': [PDF + 'Novyi.pdf']},
          {'url': 'https://supreme.court.gov.ua/a/1/', 'nid': '1', 'nazva': 'Старий', 'data': '04 грудня 2026, 13:58', 'pdf': [PDF + 'Staryi.pdf']}]
DEREVO = [{'shliakh': ['Огляди'], 'nazva': n, 'url': PDF + f} for n, f in (('Огляд ККС', 'Novyi.pdf'), ('Старий', 'Staryi.pdf'))]


class Dzerkalo(unittest.TestCase):
    def zapusk(self, lpd):
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, 'dajdzhesty'))
            kat, raw = os.path.join(t, 'dajdzhesty', 'katalog.json'), os.path.join(t, 'raw.json.gz')
            json.dump([STARYI], open(kat, 'w', encoding='utf-8'))
            if lpd is not None:
                with gzip.open(raw, 'wt', encoding='utf-8') as f:
                    json.dump({'digests': lpd}, f)
            with mock.patch.multiple(D, ROOT=t, KATALOG=kat, RAW=raw, analiz_tree=lambda: DEREVO, anons=lambda a: (ANONSY, 1)), \
                    mock.patch.object(sys, 'argv', ['dzerkalo_supreme.py']), contextlib.redirect_stdout(io.StringIO()):
                D.main()
            chyt = lambda n: list(csv.DictReader(open(os.path.join(t, 'dajdzhesty', n), encoding='utf-8-sig')))
            return chyt('dzerkalo.csv'), chyt('dodatkovi_fajly_supreme.csv')

    def test_novyi_dajdzhest_maie_datu(self):
        rows, inshi = self.zapusk(LPD)
        self.assertEqual([(r['id'], r['data_publikatsii']) for r in rows], [('bb', '2026-12-23'), ('aa', '2026-12-04')])
        self.assertEqual((rows[0]['sud'], rows[0]['typ'], rows[0]['nazva']), ('ККС', 'Періодичний', 'Огляд ККС за листопад'))
        self.assertEqual(rows[0]['dzerkalo_pdf'], PDF + 'Novyi.pdf')
        self.assertEqual(inshi, [])          # новий дайджест — не «додатковий файл», якого немає в lpd

    def test_bez_pereliku_lpd_lyshe_katalog(self):
        rows, inshi = self.zapusk(None)
        self.assertEqual([r['id'] for r in rows], ['aa'])
        self.assertEqual([x['pdf'] for x in inshi], [PDF + 'Novyi.pdf'])


if __name__ == '__main__':
    unittest.main()
