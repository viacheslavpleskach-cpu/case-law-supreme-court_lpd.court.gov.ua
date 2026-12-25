"""Видача poshuk.py на штучній базі: реквізити рішень, повнота за кожним фільтром, оператори запиту, стани відступу, дайджести.

Автор: В'ячеслав Плескач. 22.12.2026 (штучні вади, mutatsii.py зі sdi-tools). Кожен тест ловить ваду, через яку у видачі були б чужий
суд, склад чи номер провадження, непозначений відступ або не всі позиції без попередження. Без мережі.
Запуск з кореня репозиторію: python3 -I -m unittest discover -s tests
"""
import contextlib
import gzip
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import poshuk as P  # noqa: E402

A = dict(sprava='100/1/20-ц', data='2020-01-31', provadzhennia='61-1св20', sud='КЦС', sklad='палата', sklad_dzherelo='шапка рішення', edrsr='https://e/1')
B = dict(sprava='200/2/21', data='2021-02-28', provadzhennia='', sud='', sklad='колегія', edrsr='')
V = dict(sprava='300/3/22', data='2022-03-15', sklad='ВП', sud='Велика Палата', edrsr='https://e/3', dzherelo='текст позиції', nadiinist='підтверджено', akt='ідентифіковано', pozytsii=[2])
VK = dict(V, akt='ймовірно', data='', pozytsii=[], nadiinist='', kandydaty=[dict(data='2019-05-05', sprava='7/7/19', edrsr='https://e/7'), dict(sprava='7/7/19')])


def poz(i, riven, sud, tekst, rish, **k):
    return dict(dict(id=i, riven=riven, riven_nazva=f'Рівень {riven}', sud=sud, nazva=f'Назва {i}', tekst=tekst, poznachka='', link=f'https://lpd/{i}', rubryky=[], rishennia=rish), **k)


POZYTSII = [
    poz(1, 1, 'КАС', 'Строк звернення до суду.', [B, A], rubryky=['Процесуальні строки', 'ВРП']),
    poz(2, 2, 'Велика Палата', 'Строк давності.', [A], poznachka='З відступом', vidstupleno_vid=[V]),
    poz(3, 3, 'КЦС', 'Преюдиція.', [], poznachka='Змінено', poznachka_za_tekstom=True, vidstupleno_u=[VK]),
    poz(4, 4, 'КГС', 'Доказ електронний.', [dict(A, sprava='100/1/20')], poznachka='Змінено'),
    poz(5, 5, 'ККС', 'Строк тримання.', [dict(A, sprava='100/1/20-к')], poznachka='З відступом'),
    poz(6, 5, None, 'Звернення строк.', [B]),
]


def kl(i, haluz, typ, pidtyp='', **k):
    return dict(dict(id=i, haluz=haluz, typ=typ, pidtyp=pidtyp, yurysdyktsiia='адміністративна', chynnist='чинна', rezyume='', dzherelo='перевірено'), **k)


KLAS = [kl(1, ['P01', 'V01'], 'ПП', 'строки', rezyume='Коротко.', prymitka='див. #2'), kl(2, ['V01'], 'МП', ymovirnist=0.9, nadiinist='висока'), kl(3, ['C01'], 'Ю')]
KLAS_K = [kl(5, ['K01'], 'ПП', 'докази', dzherelo='авто (модель)', nadiinist='висока', ymovirnist=0.91), kl(6, ['P01'], 'МП', dzherelo='перевірено', nadiinist='висока')]


class Baza(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        x = patch.object(P, 'ROOT', str(self.t))
        x.start()
        self.addCleanup(x.stop)
        for d in ('data', 'dajdzhesty/tekst'):
            (self.t / d).mkdir(parents=True)
        for f, z, rr in (('pozytsii', 'statystyka', POZYTSII), ('klasyfikatsiia', 'klasyfikatsiia_zvit', KLAS), ('klasyfikatsiia_kolehii', 'klasyfikatsiia_kolehii_zvit', KLAS_K)):
            (self.t / 'data' / f'{f}.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rr), encoding='utf-8')
            (self.t / 'data' / f'{z}.json').write_text(json.dumps({'pozytsii': len(rr)}))
        kat = [dict(id='d4', sud='КАС', typ='Огляд', rik=None, nazva='Огляд 4', dzherelo='', pdf='4.pdf'),
               dict(id='d1', sud='КАС', typ='Огляд', rik='2023', nazva='Огляд 1', dzherelo='https://d/1', pdf='1.pdf'), dict(id='d2', sud='КАС', typ='Огляд', rik='2025', nazva='Огляд 2', dzherelo='', pdf='2.pdf'),
               dict(id='d3', sud='ЄСПЛ', typ='Дайджест', rik='2024', nazva='Огляд 3', dzherelo='', pdf='3.pdf'),
               dict(id='d5', sud=None, typ='Огляд', rik='2020', nazva='Огляд 5', dzherelo='', pdf='5.pdf')]
        (self.t / 'dajdzhesty/katalog.json').write_text(json.dumps(kat, ensure_ascii=False), encoding='utf-8')
        (self.t / 'dajdzhesty/zmist_usi.tsv').write_text(
            'id\tsud\ttyp\trik\tdajdzhest\tstorinka\tpunkt\nd1\tКАС\tОгляд\t2023\tОгляд 1\t7\tСтрок звернення\nd1\tКАС\tОгляд\t2023\tОгляд 1\t\tДоказ\nd3\tЄСПЛ\tДайджест\t2024\tОгляд 3\t2\tСтрок розгляду\n', encoding='utf-8')
        for i, tekst in (('d1', 'Вступ\fСтрок\nзвернення\fСтрок звернення знову'), ('d2', 'Строк звернення, перша сторінка\fінше'), ('d3', 'Доказ\fінше'), ('d4', 'Строк звернення без року')):
            with gzip.open(self.t / f'dajdzhesty/tekst/{i}.txt.gz', 'wt', encoding='utf-8') as f:
                f.write(tekst)

    def cli(self, *a):
        """→ (stdout, текст зупинки або '')."""
        o = io.StringIO()
        with patch.object(sys, 'argv', ['poshuk.py', *a]), contextlib.redirect_stdout(o), contextlib.redirect_stderr(io.StringIO()):
            try:
                P.main()
            except SystemExit as e:
                return o.getvalue(), str(e.code or '')
        return o.getvalue(), ''

    def ids(self, *a):
        """Номери виданих позицій; кількість у підсумку має збігатися з ними."""
        o, z = self.cli(*a)
        self.assertEqual(z, '', a)
        r = [int(x) for x in re.findall(r'^#(\d+) ', o, re.M)]
        self.assertIn(f'Знайдено позицій: {len(r)}\n', o, a)
        return r


class Povnota(Baza):
    def test_filtry(self):
        for a, ochik in (
                ((), [1, 2, 3, 4, 5, 6]), (('--bez-kolehii',), [1, 2, 3, 4]), (('--riven', '1'), [1]), (('--riven', '3'), [1, 2, 3]), (('--riven', '5'), [1, 2, 3, 4, 5, 6]),
                (('--haluz', 'v01'), [1, 2]), (('--haluz', 'P01'), [1, 6]), (('--typ', 'пп'), [1, 5]), (('--typ', 'МП'), [2, 6]), (('--pidtyp', 'СТРОК'), [1]), (('--haluz', 'P01', '--typ', 'МП'), [6]),
                (('--sud', 'кас'), [1]), (('--sud', 'Велика Палата'), [2]), (('--rubryka', 'врп'), [1]), (('--rubryka', 'немає'), []), (('--poznachka',), [2, 3, 4, 5]),
                (('строк*', '--sud', 'ККС'), [5]), (('строк*', '--riven', '2'), [1, 2]), (('строк*', '--poznachka'), [2, 5]), (('давності', '--haluz', 'V01'), [2]), (('Назва',), [1, 2, 3, 4, 5, 6])):
            with self.subTest(a):
                self.assertEqual(self.ids(*a), ochik)

    def test_sud_synonimy(self):
        for i, sud in ((1, 'КАС'), (4, 'КГС'), (5, 'ККС'), (3, 'КЦС'), (2, 'Велика Палата')):
            for s in P.SUD_SYNONIMY[sud]:
                self.assertEqual(self.ids('--sud', f' {s.upper()} '), [i], s)
        self.assertEqual({k: len(v) for k, v in P.SUD_SYNONIMY.items()}, {'КАС': 4, 'КГС': 3, 'ККС': 3, 'КЦС': 4, 'Велика Палата': 4})
        self.assertEqual([self.ids('--sud', s) for s in ('касаційний адміністративний суд', 'касаційний господарський суд', 'ккс вс', 'касаційний цивільний суд', 'вп', 'вп вс')], [[1], [4], [5], [3], [2], [2]])

    def test_nevidome_znachennia(self):
        """Невідоме значення фільтра — зупинка з переліком, а не «Знайдено позицій: 0»."""
        for a, ochik in ((('--haluz', 'Z99'), '--haluz: «Z99» — немає такої галузі. Можливі: C01, K01, P01, V01'), (('--typ', 'ХХ'), '--typ: «ХХ» — можливі: МП, ПП, СС, Ю'),
                         (('--pidtyp', 'інше'), '--pidtyp: «інше» не входить у жоден підтип. Можливі: докази; строки'), (('--sud', 'ЄСПЛ'), '--sud: «ЄСПЛ» — можливі: Велика Палата, КАС, КГС, ККС, КЦС'),
                         (('--sud', 'інший', '--dajdzhesty'), '--sud: «інший» — можливі: ЄСПЛ, КАС'), (('--sud', 'вп', '--dajdzhesty'), '--sud: «вп» — можливі: ЄСПЛ, КАС')):
            with self.subTest(a):
                o, z = self.cli('строк*', *a)
                self.assertEqual((o, z), ('', ochik))

    def test_mezha_vyvodu(self):
        o = self.cli('--limit', '2')[0]
        self.assertEqual(re.findall(r'^#(\d+) ', o, re.M), ['1', '2'])
        self.assertIn('Знайдено позицій: 6 (показано 2)', o)
        o = self.cli('строк*', '--dajdzhesty', '--limit', '1')[0]
        self.assertEqual((o.count('dajdzhesty/zmist/'), 'Знайдено пунктів змісту: 2 (показано 1)' in o), (1, True))
        o = self.cli('строк*', '--dajdzhesty', '--tekst', '--limit', '1')[0]
        self.assertEqual((o.count('сторінок зі збігом:'), 'Знайдено дайджестів: 3 (показано 1;' in o), (1, True))

    def test_operatory(self):
        for q, ochik in (('строк звернення', [1, 6]), ('"строк звернення"', [1]), ('«звернення строк»', [6]), ('“строк звернення”', [1]), ('строк AND звернення', [1, 6]), ('преюдиц* OR доказ*', [3, 4]),
                         ('преюдиц* OR доказ* OR давності', [2, 3, 4]), ('преюдиц* OR доказ* електронний', [4]), ('строк* NOT звернення', [2, 5]), ('строк* NOT звернення NOT "Строк тримання"', [2]),
                         ('NOT строк* преюдиц*', [3]), ('доказ* NOT строк* електронн*', [4]), ('стро', []), ('стр*', [1, 2, 5, 6]), ('* строк', [1, 2, 5, 6]), ('"" преюдиц*', [3]), ('« » преюдиц*', [3]),
                         ('"строк* зверн*"', [1]), ('"AND"', []), ('"OR" строк', []), ('"NOT" строк', []), ('рок', []),
                         ('триманю*', []), ('д*', [1, 2, 4])):
            with self.subTest(q):
                self.assertEqual(self.ids(q), ochik)
        for q in ('OR строк', 'строк OR', 'строк NOT', 'строк NOT OR давності', 'строк* OR NOT давності суд', '"строк', '«строк', 'давності “строк'):
            with self.subTest(q):
                o, z = self.cli(q)
                self.assertEqual((o, z.startswith('Помилка в запиті: ')), ('', True), z)


class Rekvizyty(Baza):
    def test_zbih_za_spravoiu(self):
        o = self.cli('--sprava', '100/1/20-ц')[0]
        a = '2020-01-31 № 100/1/20-ц, провадження 61-1св20, суд КЦС, склад: палата (джерело: шапка рішення); роль у позиції не визначено (lpd ролей рішень не позначає; порядок у переліку — не роль)'
        nep = ' — неповний збіг: у запиті немає суфікса'
        self.assertEqual(re.findall(r'^#(\d+) ', o, re.M), ['1', '2', '4'])
        self.assertEqual([x.strip() for x in o.splitlines() if 'збіг за --sprava' in x],
                         [f'збіг за --sprava: {a}  https://e/1'] * 2 + [f'збіг за --sprava: {a.replace("20-ц", "20")}{nep}  https://e/1'])
        self.assertEqual(re.findall(r'інших рішень у позиції: .*', o), ['інших рішень у позиції: 1 (перелік — --id 1)'])
        self.assertEqual(self.ids('--sprava', '200/2/21'), [1, 6])
        self.assertEqual(self.ids('--sprava', '999/9/99'), [])
        self.assertEqual(self.ids('тримання', '--sprava', '100/1/20'), [5])

    def test_nomery_sprav(self):
        for q, s, ochik in (('1/1/20', None, (False, False)), ('1/1/20', '', (False, False)), ('1/1/20-ц', '1/1/20-Ц', (True, False)), ('1/1/20', '1/2/20', (False, False)), ('1/1/20', '1/1/20', (True, False)),
                            ('1/1/20-к', '1/1/20-ц', (False, False)), ('1/1/20-c', '1/1/20-ц', (True, False)), ('1/1/20-к', '1/1/20', (True, True))):
            self.assertEqual(P.case_match_detail(q, s), ochik, (q, s))

    def test_riadok_pershoho_rishennia(self):
        o = self.cli('--riven', '1')[0]
        self.assertIn('  рішень у позиції: 2; перше в переліку lpd: 2021-02-28 № 200/2/21, провадження —, суд —, склад: колегія (джерело: не зазначено); роль у позиції не визначено (lpd ролей рішень не '
                      'позначає; порядок у переліку — не роль)\n', o)
        self.assertNotIn('збіг за --sprava', o)
        self.assertNotIn('рішень у позиції', self.cli('--riven', '3', '--sud', 'КЦС')[0])

    def test_roli(self):
        for k, n in (('zrazkova', 'зразкова справа'), ('vidstup', 'постанова, якою відступлено від позиції'), ('vidstup_vid', 'постанова, від висновку якої відступлено')):
            self.assertEqual(P.rol({k: True}), 'роль: ' + n)

    def test_shapka_pozytsii(self):
        o = self.cli('--sud', 'вп')[0]
        self.assertIn('#2 рівень позиції: Рівень 2 · тег суду lpd: Велика Палата [З відступом] · МП V01\n  Назва 2\n  Строк давності.\n  https://lpd/2\n', o)
        self.assertIn('#5 рівень позиції: Рівень 5 · тег суду lpd: ККС [З відступом] · ПП/докази K01 (авто, висока)\n', self.cli('тримання')[0])
        o = self.cli('звернення')[0]
        self.assertIn('#1 рівень позиції: Рівень 1 · тег суду lpd: КАС · ПП/строки P01,V01\n', o)
        self.assertIn('#6 рівень позиції: Рівень 5 · тег суду lpd: — · МП P01\n', o)
        self.assertIn('#4 рівень позиції: Рівень 4 · тег суду lpd: КГС [Змінено]\n', self.cli('доказ')[0])

    def test_uryvok(self):
        """Уривок — дослівний, зі знаком пропуску там, де текст обрізано на початку."""
        t = 'а' * 300 + ' строк\nзвернення ' + 'б' * 300
        self.assertEqual(P.snippet(t, P.patterns('строк')), '…' + 'а' * 159 + ' строк звернення ' + 'б' * 149 + '…')
        self.assertEqual(P.snippet('Строк один', P.patterns('строк')), 'Строк один…')
        self.assertEqual((P.snippet(t, P.patterns('')), P.snippet(t, [])), (t[:320], t[:320]))


class Kartka(Baza):
    def test_id(self):
        o = self.cli('--id', '2', '1')[0]
        self.assertEqual(re.findall(r'^#(\d+) ', o, re.M), ['1', '2'])
        self.assertIn('#1 рівень позиції: Рівень 1 · тег суду lpd: КАС | https://lpd/1\n  юрисдикція: адміністративна · тип: ПП / строки · галузі: P01, V01 · чинна · примітка: див. #2\n  НАЗВА: Назва 1\n'
                      '  РЕЗЮМЕ: Коротко.\n  ТЕКСТ: Строк звернення до суду.\n  рішення: 2021-02-28 № 200/2/21,', o)
        self.assertIn('  рішення: 2020-01-31 № 100/1/20-ц, провадження 61-1св20, суд КЦС, склад: палата (джерело: шапка рішення);', o)
        self.assertEqual(o.count('РЕЗЮМЕ'), 1)
        self.assertNotIn('УВАГА', o)
        self.assertNotIn('у базі немає', o)
        self.assertIn('галузі: K01 · чинна · розмітка: авто (модель), надійність висока (0.91)\n', self.cli('--id', '5')[0])
        self.assertIn('галузі: P01 · чинна · розмітка: перевірено\n', self.cli('--id', '6')[0])
        self.assertNotIn('юрисдикція', self.cli('--id', '4')[0])
        self.assertEqual(self.cli('--id', '77')[0], 'Позиції #77 у базі немає (перевірте номер на https://lpd.court.gov.ua/legal-position/77).\n')

    def test_vidstup(self):
        def r(i):
            return [x.strip() for x in self.cli('--id', str(i))[0].splitlines() if 'ВІДСТУПЛЕНО' in x or 'УВАГА' in x]
        self.assertEqual(r(1), [])
        self.assertEqual(r(2), ['ВІДСТУПЛЕНО ВІД: ВП 15.03.2022 № 300/3/22 https://e/3 [текст позиції; факт відступу: підтверджено; акт: ідентифіковано] — позиція #2'])
        self.assertEqual(r(3), ['УВАГА: позначку «Змінено» встановлено за текстом позиції — на lpd.court.gov.ua її немає',
                                'ВІДСТУПЛЕНО: ВП  № 300/3/22 (акт — ймовірно) https://e/3 [текст позиції; факт відступу: —; акт: ймовірно — кандидати: 2019-05-05 № 7/7/19 https://e/7; — № 7/7/19]'])
        self.assertEqual(r(4), ['ВІДСТУПЛЕНО: постанову не встановлено'])
        self.assertEqual(r(5), ['ВІДСТУПЛЕНО ВІД: постанову не встановлено'])
        self.assertNotIn('кандидати', P.stan_vidstupu(dict(VK, kandydaty=VK['kandydaty'][:1])))


class Dajdzhesty(Baza):
    def test_zmist(self):
        o = self.cli('строк*', '--dajdzhesty')[0]
        self.assertTrue(o.startswith('[КАС, огляд, 2023] Огляд 1\n  с. 7: Строк звернення\n  dajdzhesty/zmist/d1.md\n\n[ЄСПЛ, дайджест, 2024] Огляд 3\n  с. 2: Строк розгляду\n  dajdzhesty/zmist/d3.md\n\n'
                                     'Знайдено пунктів змісту: 2\nОхоплення: зміст є для 2 з 5 дайджестів; без змісту: 3 (шукайте з --tekst).'), o)
        self.assertIn('с. ?: Доказ', self.cli('доказ', '--dajdzhesty')[0])
        o = self.cli('строк*', '--dajdzhesty', '--sud', 'касаційний адміністративний суд')[0]
        self.assertIn('  dajdzhesty/zmist/d1.md\n\nЗнайдено пунктів змісту: 1\nОхоплення: зміст є для 1 з 3 дайджестів; без змісту: 2 ', o)

    def test_tekst(self):
        o = self.cli('"строк звернення"', '--dajdzhesty', '--tekst')[0]
        self.assertEqual(re.findall(r'^\[.*', o, re.M), ['[КАС, огляд, 2023] Огляд 1', '[КАС, огляд, 2025] Огляд 2', '[КАС, огляд, None] Огляд 4'])      # спершу — більше сторінок, далі новіші
        self.assertIn('  сторінок зі збігом: 2 — 2, 3\n  Строк звернення…\n  https://d/1\n', o)
        self.assertIn('  сторінок зі збігом: 1 — 1\n  Строк звернення, перша сторінка…\n  2.pdf\n', o)
        self.assertIn('Знайдено дайджестів: 3\nОхоплення: переглянуто текстів 4 з 5 дайджестів; без файлу тексту: 1 (d5).', o)
        o = self.cli('доказ', '--dajdzhesty', '--tekst', '--sud', 'єспл')[0]
        self.assertIn('Знайдено дайджестів: 1\nОхоплення: переглянуто текстів 1 з 1 дайджестів.', o)

    def test_kliuchi_pozytsii(self):
        """Ключ, якого дайджести не мають, — зупинка, а не мовчки пропущений фільтр."""
        for k in (('--sprava', '1'), ('--riven', '2'), ('--rubryka', 'х'), ('--poznachka',), ('--haluz', 'P01'), ('--typ', 'ПП'), ('--pidtyp', 'строки'), ('--bez-kolehii',)):
            self.assertIn(f'--dajdzhesty несумісний з {k[0]}:', self.cli('строк*', '--dajdzhesty', *k)[1])

    def test_obrizanyi_zmist(self):
        p = self.t / 'dajdzhesty/zmist_usi.tsv'
        p.write_text(p.read_text(encoding='utf-8').rsplit('\t', 1)[0] + '\n', encoding='utf-8')
        self.assertIn('zmist_usi.tsv обрізаний', self.cli('строк*', '--dajdzhesty')[1])


class ZminyNormy(Baza):
    """Позначка «НОРМУ ЗМІНЕНО» (data/zminy_normy.csv, 25.12.2026): без неї позиція з неконституційною нормою має вигляд чинної."""
    KOL = 'id;podiia;akt;data;norma;naslidok;postanova_vs;edrsr\n'

    def zapys(self, riadky):
        (Path(self.t) / 'data' / 'zminy_normy.csv').write_text(self.KOL + riadky, encoding='utf-8')

    def test_poznachka_v_id_i_poshuku(self):
        self.zapys('4;КСУ;Рішення № 1-р/2025;2025-12-11;ст. 233 КЗпП;строк не обмежений;№ 400/953/25 від 31.03.2026;https://e/9\n')
        for argy in (['--id', '4'], ['доказ*']):
            o = self.cli(*argy)[0]
            self.assertIn('⚠ НОРМУ ЗМІНЕНО (11.12.2025): ст. 233 КЗпП — визнано неконституційною, Рішення № 1-р/2025', o)
            self.assertIn('№ 400/953/25 від 31.03.2026 https://e/9', o)
        self.assertNotIn('НОРМУ ЗМІНЕНО', self.cli('--id', '1')[0])

    def test_zakon(self):
        self.zapys('4;закон;Закон № 2682-IX;2022-11-06;ст. 19;;;\n')
        o = self.cli('--id', '4')[0]
        self.assertIn('⚠ НОРМУ ЗМІНЕНО (06.11.2022): ст. 19 — змінено законом, Закон № 2682-IX\n', o)

    def test_poshkodzhenyi_riadok(self):
        for r in ('4;КСУ;;2025-12-11;ст. 1;;;\n', '4;інше;Акт;2025-12-11;ст. 1;;;\n', '4;КСУ;Акт;11.12.2025;ст. 1;;;\n', 'x;КСУ;Акт;2025-12-11;ст. 1;;;\n', '4;КСУ;Акт\n'):
            self.zapys(r)
            with self.assertRaises(P.BazaPoshkodzhena, msg=r):
                P.load_zminy()

    def test_perelik_bazy(self):
        """Справжній перелік читається, а кожен його номер є в базі."""
        koren = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with patch.object(P, 'ROOT', koren):
            self.assertLessEqual(set(P.load_zminy()), {r['id'] for r in P.pozytsii()})


class PrymitkyZmistu(Baza):
    """Примітка «ℹ ПРО ЗМІСТ» (data/prymitky_zmistu.csv, 25.12.2026; реєстр пропозицій, № 396)."""
    KOL = 'id;prymitka;pidstava;perevireno\n'

    def zapys(self, riadky):
        (Path(self.t) / 'data' / 'prymitky_zmistu.csv').write_text(self.KOL + riadky, encoding='utf-8')

    def test_u_vydachi_i_bez_faila(self):
        self.assertNotIn('ПРО ЗМІСТ', self.cli('--id', '4')[0])
        self.zapys('4;умови стосуються лише застави;№ 1/2/21;2026-12-25\n')
        for argy in (['--id', '4'], ['доказ*']):
            self.assertIn('  ℹ ПРО ЗМІСТ: умови стосуються лише застави (підстава: № 1/2/21; перевірено 25.12.2026)\n', self.cli(*argy)[0])
        self.assertNotIn('ПРО ЗМІСТ', self.cli('--id', '1')[0])

    def test_poshkodzhenyi_riadok(self):
        for r in ('4;;підстава;2026-12-25\n', '4;зміст;;2026-12-25\n', '4;зміст;підстава;25.12.2026\n', 'x;зміст;підстава;2026-12-25\n', '4;зміст\n'):
            self.zapys(r)
            with self.assertRaises(P.BazaPoshkodzhena, msg=r):
                P.load_prymitky()

    def test_perelik_bazy(self):
        koren = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with patch.object(P, 'ROOT', koren):
            self.assertLessEqual(set(P.load_prymitky()), {r['id'] for r in P.pozytsii()})

    def test_chuzha_postanova(self):
        """№ 11310: lpd прив'язав чужу постанову (реєстр пропозицій, № 423) — примітка називає правильну. Коли lpd виправить
        прив'язку, тест пропускається з нагадуванням: рядок із prymitky_zmistu.csv треба вилучити."""
        koren = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with patch.object(P, 'ROOT', koren):
            r = P.prymitka_riadok(P.load_prymitky()[11310][0])
            sprava = [x['sprava'] for z in P.pozytsii() if z['id'] == 11310 for x in z['rishennia']]
        self.assertIn('№ 640/3223/21', r)
        if sprava != ['420/9461/22']:
            self.skipTest(f'№ 11310: прив\'язка в lpd змінилася ({sprava}) — вилучити рядок із data/prymitky_zmistu.csv')


if __name__ == '__main__':
    unittest.main()
