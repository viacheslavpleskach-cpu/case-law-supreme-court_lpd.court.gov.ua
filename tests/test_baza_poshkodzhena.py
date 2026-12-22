"""Порожній, обрізаний чи неповний файл бази позицій — зупинка з поясненням, а не «Знайдено позицій: 0» чи неповна видача.

Автор: В'ячеслав Плескач. 22.12.2026. Без мережі; штучна база у тимчасовій теці. На poshuk.py до цієї версії тести падають:
порожній pozytsii.jsonl давав «Знайдено позицій: 0» з кодом 0, обрізана класифікація мовчки зменшувала видачу --haluz.
Запуск з кореня репозиторію: python3 -I -m unittest discover -s tests
"""
import contextlib
import gzip
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import poshuk as P  # noqa: E402

TAKS = json.loads((Path(P.ROOT) / 'data' / 'taksonomiia.json').read_text(encoding='utf-8'))
NE_TI = (b'', b'"text"', b'5', b'null')


class BazaPoshkodzhena(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        x = patch.object(P, 'ROOT', str(self.t))
        x.start()
        self.addCleanup(x.stop)
        for d in ('data', 'dajdzhesty/tekst'):
            (self.t / d).mkdir(parents=True)
        poz = [dict(id=i, riven=2 if i < 7 else 5, riven_nazva='Рівень', sud='КАС', nazva=f'Позиція {i}', tekst='строк звернення', poznachka='', link=f'https://lpd/{i}', rubryky=[],
                    rishennia=[dict(sprava=f'{i}/1/20', data='2020-01-01', edrsr=str(i))]) for i in range(1, 11)]
        kl = [dict(id=i, haluz=['P01'], typ='МП', pidtyp='', yurysdyktsiia='адміністративна', chynnist='чинна', slova=5, rezyume='', dzherelo='перевірено', data='2020-01-01', sprava='1') for i in range(1, 11)]
        self.jsonl('pozytsii', poz)
        self.jsonl('klasyfikatsiia', kl[:6])
        self.jsonl('klasyfikatsiia_kolehii', kl[6:])
        for f, n in (('statystyka', 10), ('klasyfikatsiia_zvit', 6), ('klasyfikatsiia_kolehii_zvit', 4)):
            (self.t / 'data' / f'{f}.json').write_text(json.dumps({'pozytsii': n}))
        (self.t / 'data' / 'taksonomiia.json').write_text(json.dumps(TAKS, ensure_ascii=False), encoding='utf-8')
        kat = [dict(id=f'd{i}', sud='КАС', typ='Огляд', rik=2024, nazva=f'Дайджест {i}', dzherelo='', pdf=f'd{i}.pdf') for i in range(1, 4)]
        (self.t / 'dajdzhesty/katalog.json').write_text(json.dumps(kat, ensure_ascii=False), encoding='utf-8')
        (self.t / 'dajdzhesty/zmist_usi.tsv').write_text('id\tsud\ttyp\trik\tdajdzhest\tstorinka\tpunkt\n' + ''.join(f'd{i}\tКАС\tОгляд\t2024\tДайджест {i}\t{i}\tСтрок звернення\n' for i in range(1, 4)),
                                                          encoding='utf-8')
        for i in range(1, 4):
            with gzip.open(self.t / f'dajdzhesty/tekst/d{i}.txt.gz', 'wt', encoding='utf-8') as f:
                f.write('Вступ\fСтрок звернення до суду ' + ' '.join(map(str, range(i * 400))))

    def jsonl(self, n, rr):
        (self.t / 'data' / f'{n}.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rr), encoding='utf-8')

    def cli(self, *a):
        """→ (stdout, текст зупинки або '')."""
        o = io.StringIO()
        with patch.object(sys, 'argv', ['poshuk.py', *a]), contextlib.redirect_stdout(o), contextlib.redirect_stderr(io.StringIO()):
            try:
                P.main()
            except SystemExit as e:
                return o.getvalue(), str(e.code or '')
        return o.getvalue(), ''

    def zipsuty(self, f, vmisty, *komandy):
        p = self.t / f
        b = p.read_bytes()
        ryadky = b.splitlines(keepends=True)
        for v in (*vmisty, 'обрізаний', 'без останнього рядка', 'відсутній'):
            p.write_bytes(b[:len(b) * 2 // 3] if v == 'обрізаний' else b''.join(ryadky[:-1]) if v == 'без останнього рядка' else b'' if v == 'відсутній' else v)
            if v == 'відсутній':
                p.unlink()
            for k in komandy:
                with self.subTest(f, vmist=v, komanda=k):
                    o, z = self.cli(*k)
                    self.assertTrue(z.startswith('База пошкоджена чи неповна — пошук зупинено: ' + f), (z, o[-200:]))
                    self.assertNotIn('Знайдено', o)
        p.write_bytes(b)

    def test_pozytsii_i_klasyfikatsiia(self):
        komandy = (('строк*',), ('строк*', '--haluz', 'P01'), ('--id', '3'))
        for k in komandy[:2]:
            self.assertIn('Знайдено позицій: 10', self.cli(*k)[0])
        self.assertEqual(self.cli('--id', '3')[1], '')
        zli = (*NE_TI, b'[1]', b'{"a": 1}\n')
        self.zipsuty('data/pozytsii.jsonl', zli, *komandy, ('строк*', '--sud', 'КАС'))
        for f in ('data/klasyfikatsiia.jsonl', 'data/klasyfikatsiia_kolehii.jsonl'):
            self.zipsuty(f, zli, *komandy)

    def test_zvit_kilkosti(self):
        """Звіт про кількість сам зіпсований — кількість не звіряється, пошук працює; інша кількість — зупинка."""
        p = self.t / 'data' / 'statystyka.json'
        for v in (*NE_TI, b'{}', b'{"pozytsii": "10"}', b'{"pozytsii": 10}'):
            p.write_bytes(v)
            self.assertIn('Знайдено позицій: 10', self.cli('строк*')[0], v)
        p.write_bytes(b'{"pozytsii": 11}')
        self.assertIn('записів 10 замість 11 (data/statystyka.json)', self.cli('строк*')[1])

    def test_dajdzhesty(self):
        z, t = ('строк*', '--dajdzhesty'), ('строк*', '--dajdzhesty', '--tekst')
        self.assertIn('Знайдено пунктів змісту: 3', self.cli(*z)[0])
        self.assertIn('Охоплення: переглянуто текстів 3 з 3 дайджестів.', self.cli(*t)[0])
        k = self.t / 'dajdzhesty/katalog.json'
        b = k.read_bytes()
        for v in (*NE_TI, b'[1]', b'[]', b'{}', b[:len(b) // 2]):
            k.write_bytes(v)
            for kom in (z, t, (*z, '--sud', 'КАС')):
                self.assertIn('dajdzhesty/katalog.json не читається', self.cli(*kom)[1], v)
        k.write_bytes(b)
        m = self.t / 'dajdzhesty/zmist_usi.tsv'
        b = m.read_bytes()
        for v in (b'', b'id\tsud\n', b'"text"', b[:-60], None):
            m.write_bytes(v) if v is not None else m.unlink()
            self.assertIn('dajdzhesty/zmist_usi.tsv', self.cli(*z)[1], v)

    def test_teksty_dajdzhestiv(self):
        """Пошкоджений текст дайджесту — не «переглянуто», а названий окремо."""
        p = self.t / 'dajdzhesty/tekst/d2.txt.gz'
        b = p.read_bytes()
        for v in (b'', b[:len(b) // 2], b'text', b[:30] + b'\xff' * 20 + b[50:], gzip.compress(b'')):
            with self.subTest(len(v)):
                p.write_bytes(v)
                o, z = self.cli('строк*', '--dajdzhesty', '--tekst')
                self.assertEqual(z, '')
                self.assertIn('Знайдено дайджестів: 2', o)
                self.assertIn('Охоплення: переглянуто текстів 2 з 3 дайджестів; файл тексту пошкоджено — не переглянуто: 1 (d2).', o)


if __name__ == '__main__':
    unittest.main()
