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

    def test_pdf_u_kilkokh_anonsakh_persha_data(self):
        pizniishyi = {'url': 'https://supreme.court.gov.ua/a/3/', 'nid': '3', 'nazva': 'Інший', 'data': '29 вересня 2027, 10:00', 'pdf': [PDF + 'Staryi.pdf']}
        with mock.patch.object(sys.modules[__name__], 'ANONSY', [pizniishyi] + ANONSY):
            rows, _ = self.zapusk(LPD)
        self.assertEqual(rows[1]['data_publikatsii'], '2026-12-04')

    def test_odnakova_nazva_faila_rizni_adresy(self):
        inshe = 'https://supreme.court.gov.ua/userfiles/media/'
        cat = [{**STARYI, 'id': 'n', 'nazva': 'Огляд до 2025', 'dzherelo': PDF + 'X.pdf'}, {**STARYI, 'id': 's', 'nazva': 'Огляд', 'dzherelo': inshe + 'X.pdf'}]
        an = [{**ANONSY[0], 'data': '07 липня 2025, 16:54', 'pdf': [PDF + 'X.pdf']}, {**ANONSY[1], 'data': '07 липня 2022, 12:30', 'pdf': [inshe + 'X.pdf']}]
        with mock.patch.object(D, 'dajdzhesty', lambda: (cat, 0)), mock.patch.object(sys.modules[__name__], 'ANONSY', an):
            rows, _ = self.zapusk(None)
        self.assertEqual([r['data_publikatsii'] for r in rows], ['2025-07-07', '2022-07-07'])

    def test_bez_pereliku_lpd_lyshe_katalog(self):
        rows, inshi = self.zapusk(None)
        self.assertEqual([r['id'] for r in rows], ['aa'])
        self.assertEqual([x['pdf'] for x in inshi], [PDF + 'Novyi.pdf'])


class ZaNazvoiu(unittest.TestCase):
    def test_kliuch(self):
        K = D.kliuch_nazvy
        for anons, dajdzhest in (
                ('Огляд актуальної судової практики ККС ВС за жовтень 2023 року',
                 'Огляд судової практики Касаційного кримінального суду у складі Верховного Суду (актуальна практика) за жовтень 2023 року'),
                ('Дайджест судової практики Великої Палати Верховного Суду за вересень - жовтень 2023 року',
                 'Дайджест судової практики Великої Палати Верховного Суду (01.09.2023 - 31.10.2023)'),
                ('Огляд судової практики КЦС ВС за перше півріччя 2023 року',
                 'Огляд судової практики Касаційного цивільного суду у складі Верховного Суду (із 01.01.2023 по 30.06.2023)'),
                ('Зведений огляд практики ЄСПЛ за 2022 рік', 'Зведений огляд рішень Європейського суду з прав людини (2022 рік)')):
            self.assertEqual(K(anons), K(dajdzhest), anons)
            self.assertEqual(K(anons)[0], 'період')
        self.assertNotEqual(K('Огляд судової практики ККС ВС за 2022 рік'), K('Огляд судової практики ККС ВС за грудень 2022 року'))
        self.assertNotEqual(K('Огляд судової практики ККС ВС за травень 2023 року'), K('Огляд судової практики КЦС ВС за травень 2023 року'))
        self.assertEqual(K('Огляд основних правових висновків ОП КЦС ВС за 2022 рік')[0], 'назва')     # не періодичний огляд КЦС

    def zbih(self, nazvy, anonsy, daty):
        cat = [{'nazva': n} for n in nazvy]
        an = [{'nazva': n, 'data': d, 'pdf': []} for n, d in anonsy]
        return {i: x['data'] for i, x in D.za_nazvoiu(cat, an, daty).items()}

    def test_nova_redaktsiia_z_tiieiu_samoiu_nazvoiu(self):
        n = "Огляд судової практики ККС ВС у провадженнях, пов'язаних з домашнім насильством"
        an = [(n.replace("'", '’'), '26 вересня 2022, 10:00')]
        self.assertEqual(self.zbih(['А', n, 'Б'], an, {0: '2026-11-16', 2: '2026-11-12'}), {})
        self.assertEqual(self.zbih(['А', n, 'Б'], an, {0: '2022-10-01', 2: '2022-09-22'}), {1: '26 вересня 2022, 10:00'})

    def test_neodnoznachne_i_zaranne(self):
        n = 'Огляд судової практики ККС ВС за травень 2023 року'
        self.assertEqual(self.zbih([n, n], [(n, '07 липня 2023, 10:00')], {}), {})
        self.assertEqual(self.zbih([n], [(n, '07 липня 2023, 10:00'), (n, '09 липня 2023, 10:00')], {}), {})
        self.assertEqual(self.zbih([n], [(n, '20 травня 2023, 10:00')], {}), {})             # раніше за кінець періоду
        self.assertEqual(self.zbih([n], [(n, '07 липня 2023, 10:00')], {0: '2023-07-05'}), {})  # дата вже є за PDF
        self.assertEqual(self.zbih([n], [(n, '07 липня 2023, 10:00')], {}), {0: '07 липня 2023, 10:00'})


class KorotkiPosylannia(unittest.TestCase):
    STORINKY = {
        'odne': '<a href="https://is.gd/a">x</a> <a href="https://supreme.court.gov.ua/analiz/">y</a>',
        'dva': '<a href="https://cutt.ly/b">x</a> <a href="https://cutt.ly/c">y</a>',
        'zhadka': '<a href="https://bit.ly/d">сам огляд</a> <a href="https://cutt.ly/b">інший огляд</a>',
        'chuzhe': '<a href="https://is.gd/e">x</a>'}
    KUDY = {'https://is.gd/a': PDF + 'A.pdf?fbclid=1', 'https://cutt.ly/b': PDF + 'B.pdf', 'https://cutt.ly/c': PDF + 'C.pdf',
            'https://is.gd/e': 'https://example.com/court.gov.ua/E.pdf'}

    def test_korotki(self):
        an = [{'url': k, 'pdf': []} for k in self.STORINKY] + [{'url': 'ie', 'pdf': [PDF + 'Z.pdf']}]
        zapyty = []
        kudy = lambda u: (zapyty.append(u), self.KUDY.get(u))[1]
        with mock.patch.object(D, 'KOROTKI', ('cutt.ly', 'is.gd')):
            self.assertEqual(D.korotki(an, self.STORINKY.get, kudy, 0), (4, 2))
        self.assertEqual([x['pdf'] for x in an], [[PDF + 'A.pdf'], [PDF + 'B.pdf', PDF + 'C.pdf'], [], [], [PDF + 'Z.pdf']])
        self.assertFalse([u for u in zapyty if 'bit.ly' in u])      # сервісів поза KOROTKI не запитує


if __name__ == '__main__':
    unittest.main()
