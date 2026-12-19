#!/usr/bin/env python3
"""Пошук у базі правових позицій ВС і в дайджестах.

Автор: В'ячеслав Плескач

Позиції (сортування: зразкові → ВП → ОП → палати → колегії, далі новіші):
  python3 scripts/poshuk.py "дисциплінарн* скарг*"
  python3 scripts/poshuk.py "строк* звернення" --riven 3 --sud КАС
  python3 scripts/poshuk.py --sprava 990SCGC/12/24
  python3 scripts/poshuk.py "відступ*" --rubryka "ВРП"
  python3 scripts/poshuk.py "строк*" --haluz P03 --typ ПП          # галузь і тип (колегії — автоматична розмітка)
  python3 scripts/poshuk.py "строк*" --haluz P03 --riven 4         # лише ЗС, ВП, ОП, палати
  python3 scripts/poshuk.py --id 14875 13289                         # повний текст, резюме, класифікація
Дайджести:
  python3 scripts/poshuk.py "електронн* доказ*" --dajdzhesty            # за змістом
  python3 scripts/poshuk.py "дисциплінарн* відповідальн* судд*" --dajdzhesty --tekst   # повний текст, зі сторінками

Запит: слова через пробіл (усі мають бути), * у кінці — будь-яке закінчення, "лапки" або «лапки» — точна фраза,
OR між словами чи фразами — будь-яке з них, NOT перед словом — без нього; AND можна писати, він нічого не змінює.
Апострофи ' ’ ʼ ` у запиті й тексті рівнозначні. Номер справи: латиниця й кирилиця в літерних частинах («SCGC»)
рівнозначні; без суфікса («587/1382/15») — знаходить і «587/1382/15-ц».
"""
import argparse, csv, gzip, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vidstup_zviazky import korotko

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


HOMO = str.maketrans('АВСЕНІКМОРТХаесіорху', 'ABCEHIKMOPTXaecIopxy')
APOS = str.maketrans({c: "'" for c in "’ʼ`´‘′"})   # усі варіанти апострофа → ASCII (у базі їх чотири)


def norm_apos(s):
    return (s or '').translate(APOS)


def norm_case(s):
    """№ справи без пробілів і з латиницею замість схожих кириличних літер (у lpd трапляється «990SСGС»)."""
    return (s or '').replace(' ', '').translate(HOMO).upper()


def case_base(s):
    """№ справи без літерного суфікса: «587/1382/15-ц» → «587/1382/15»."""
    return re.sub(r'-[^\W\d_]{1,3}$', '', norm_case(s))


def case_match(q, sprava):
    """Точний збіг або збіг без суфікса (суфікс «-ц», «-к», «-а»… і його латинські двійники)."""
    return bool(sprava) and (norm_case(q) == norm_case(sprava) or case_base(q) == case_base(sprava))


class ZapytError(ValueError):
    pass


def tokens(q):
    """Розбір запиту без shlex (апостроф — не лапка): фрази в "…" чи «…» / “…”, решта — слова."""
    q = norm_apos(q)
    out = []
    for m in re.finditer(r'"([^"]*)"|«([^»]*)»|“([^”]*)”|(\S+)', q):
        if m.group(4) is not None:
            if m.group(4)[:1] in '"«“':
                raise ZapytError(f'незакрита лапка в запиті: {q}')
            out.append(('slovo', m.group(4)))
        else:
            fraza = next(g for g in m.groups()[:3] if g is not None).strip()
            if fraza:
                out.append(('fraza', fraza))
    return out


def one_pattern(t, vyd):
    slova = t.split() if vyd == 'fraza' else [t]
    chastyny = []
    for w in slova:
        if w.endswith('*') and len(w) > 1:
            chastyny.append(re.escape(w[:-1]) + r"[\w']*")
        else:
            chastyny.append(re.escape(w) + r"(?![\w'])")
    return re.compile(r"(?<![\w'])" + r'\s+'.join(chastyny), re.I)


def patterns(q):
    """Запит → (умови, виключення): умови — список груп, кожна група — шаблони, з яких досить одного (OR)."""
    groups, negs, pending_or, neg_next = [], [], False, False
    for vyd, t in tokens(q):
        if vyd == 'slovo' and t == 'AND':
            continue
        if vyd == 'slovo' and t == 'OR':
            if not groups or neg_next:
                raise ZapytError('OR має стояти між двома словами чи фразами')
            pending_or = True
            continue
        if vyd == 'slovo' and t == 'NOT':
            neg_next = True
            continue
        if t.strip('*') == '':
            continue
        p = one_pattern(t, vyd)
        if neg_next:
            negs.append(p); neg_next = False
        elif pending_or:
            groups[-1].append(p); pending_or = False
        else:
            groups.append([p])
    if pending_or or neg_next:
        raise ZapytError('після OR чи NOT немає слова')
    return groups, negs


def hit(text, pats):
    groups, negs = pats
    text = norm_apos(text)
    return all(any(p.search(text) for p in g) for g in groups) and not any(n.search(text) for n in negs)


def snippet(text, pats, w=160):
    groups = pats[0] if pats else []
    text = norm_apos(text)
    m = next((x for g in groups for p in g for x in [p.search(text)] if x), None)
    if not m:
        return text[:w * 2]
    s = max(0, m.start() - w)
    return ('…' if s else '') + text[s:m.end() + w].replace('\n', ' ') + '…'


def load_klas():
    k = {}
    for fn in ('klasyfikatsiia.jsonl', 'klasyfikatsiia_kolehii.jsonl'):
        p = os.path.join(ROOT, 'data', fn)
        if os.path.exists(p):
            for l in open(p, encoding='utf-8'):
                d = json.loads(l)
                k[d['id']] = d
    return k


def show_id(a):
    klas = load_klas()
    bulo = set()
    for l in open(os.path.join(ROOT, 'data', 'pozytsii.jsonl'), encoding='utf-8'):
        r = json.loads(l)
        if r['id'] in a.id:
            bulo.add(r['id'])
            k = klas.get(r['id'], {})
            print(f"#{r['id']} {r['riven_nazva']} | {r['sud']} | {r['link']}")
            if k:
                print(f"  юрисдикція: {k['yurysdyktsiia']} · тип: {k['typ']}{' / ' + k['pidtyp'] if k.get('pidtyp') else ''} · галузі: {', '.join(k['haluz'])} · {k['chynnist']}"
                      + (f" · розмітка: {k['dzherelo']}" + (f", надійність {k['nadiinist']} ({k['ymovirnist']})" if k.get('ymovirnist') is not None else '') if r['riven'] == 5 else '')
                      + (f" · примітка: {k['prymitka']}" if k.get('prymitka') else ''))
            if r.get('poznachka_za_tekstom'):
                print('  УВАГА: позначку «Змінено» встановлено за текстом позиції — на lpd.court.gov.ua її немає')
            print(f"  НАЗВА: {r['nazva']}")
            if k.get('rezyume'):
                print(f"  РЕЗЮМЕ: {k['rezyume']}")
            print(f"  ТЕКСТ: {r['tekst']}")
            for d in r['rishennia']:
                print(f"  рішення: {d.get('data')} № {d.get('sprava')} провадження {d.get('provadzhennia') or '—'} склад {d.get('sklad') or '—'} {d.get('edrsr') or ''}" + (' — постанова, якою відступлено від позиції' if d.get('vidstup') else '') + (' — постанова, від висновку якої відступлено' if d.get('vidstup_vid') else ''))
            for x in r.get('vidstupleno_u') or []:
                print(f"  ВІДСТУПЛЕНО: {korotko(x)} {x.get('edrsr') or ''} [{x['dzherelo']}]" + (f" — позиція #{x['pozytsii'][0]}" if x.get('pozytsii') else ''))
            if (r.get('poznachka') or '').startswith('Змінено') and not r.get('vidstupleno_u'):
                print('  ВІДСТУПЛЕНО: постанову не встановлено')
            for x in r.get('vidstupleno_vid') or []:
                print(f"  ВІДСТУПЛЕНО ВІД: {korotko(x)} {x.get('edrsr') or ''} [{x['dzherelo']}]" + (f" — позиція #{x['pozytsii'][0]}" if x.get('pozytsii') else ''))
            if (r.get('poznachka') or '').startswith('З відступом') and not r.get('vidstupleno_vid'):
                print('  ВІДСТУПЛЕНО ВІД: постанову не встановлено')
            print()
    for i in a.id:
        if i not in bulo:
            print(f'Позиції #{i} у базі немає (перевірте номер на https://lpd.court.gov.ua/legal-position/{i}).')


SUD_SYNONIMY = {'КАС': ['kas', 'касаційний адміністративний суд', 'ас', 'кас вс'],
                'КГС': ['kgs', 'касаційний господарський суд', 'кгс вс'],
                'ККС': ['kks', 'касаційний кримінальний суд', 'ккс вс'],
                'КЦС': ['kcs', 'ktss', 'касаційний цивільний суд', 'кцс вс'],
                'Велика Палата': ['вп', 'вп вс', 'велика палата верховного суду', 'vp']}
TYPY = {'Ю', 'ПП', 'МП', 'СС'}


def perevirka(a):
    """Невідоме значення фільтра — помилка з переліком, а не «знайдено 0» (зведено до канонічної форми, якщо це синонім)."""
    klas = load_klas() if (a.haluz or a.pidtyp) else {}
    if a.haluz:
        haluzi = sorted({h for k in klas.values() for h in k.get('haluz') or []})
        if a.haluz.upper() not in haluzi:
            return f'--haluz: «{a.haluz}» — немає такої галузі. Можливі: {", ".join(haluzi)}'
    if a.typ and a.typ.upper() not in TYPY:
        return f'--typ: «{a.typ}» — можливі: {", ".join(sorted(TYPY))}'
    if a.pidtyp:
        pidtypy = sorted({k['pidtyp'] for k in klas.values() if k.get('pidtyp')})
        if not any(a.pidtyp.lower() in x.lower() for x in pidtypy):
            return f'--pidtyp: «{a.pidtyp}» не входить у жоден підтип. Можливі: {"; ".join(pidtypy)}'
    if a.sud:
        if a.dajdzhesty:
            sudy = sorted({x['sud'] for x in json.load(open(os.path.join(ROOT, 'dajdzhesty', 'katalog.json'), encoding='utf-8')) if x.get('sud')})
        else:
            sudy = sorted({json.loads(l)['sud'] or '' for l in open(os.path.join(ROOT, 'data', 'pozytsii.jsonl'), encoding='utf-8')} - {''})
        kanon = next((x for x in sudy if x.lower() == a.sud.strip().lower()), None) \
            or next((k for k, v in SUD_SYNONIMY.items() if a.sud.strip().lower() in v and k in sudy), None)
        if not kanon:
            return f'--sud: «{a.sud}» — можливі: {", ".join(sudy)}'
        a.sud = kanon
    return None


def search_positions(a, pats):
    n = 0
    klas = load_klas()
    for l in open(os.path.join(ROOT, 'data', 'pozytsii.jsonl'), encoding='utf-8'):
        r = json.loads(l)
        if a.bez_kolehii and r['riven'] == 5:
            continue
        if a.haluz or a.typ or a.pidtyp:
            k = klas.get(r['id'])
            if not k or (a.haluz and a.haluz.upper() not in k['haluz']) or (a.typ and a.typ.upper() != k['typ'].upper()) \
                    or (a.pidtyp and a.pidtyp.lower() not in (k.get('pidtyp') or '').lower()):
                continue
        if a.riven and r['riven'] > a.riven:
            continue
        if a.sud and (r['sud'] or '').lower() != a.sud.lower():
            continue
        if a.rubryka and not any(a.rubryka.lower() in x.lower() for x in r['rubryky']):
            continue
        if a.sprava and not any(case_match(a.sprava, d.get('sprava')) for d in r['rishennia']):
            continue
        if a.poznachka and not r['poznachka']:
            continue
        blob = r['nazva'] + '\n' + r['tekst']
        if pats and not hit(blob, pats):
            continue
        n += 1
        if n <= a.limit:
            d = r['rishennia'][0] if r['rishennia'] else {}
            mk = f" [{r['poznachka']}]" if r['poznachka'] else ''
            k = klas.get(r['id'])
            if k:
                mk += f" · {k['typ']}{'/' + k['pidtyp'] if k.get('pidtyp') else ''} {','.join(k['haluz'])}" + (f" (авто, {k['nadiinist']})" if k.get('dzherelo', '').startswith('авто') and r['riven'] == 5 else '')
            print(f"#{r['id']} {r['riven_nazva']} | {r['sud']} | {d.get('data') or ''} № {d.get('sprava') or '—'}{mk}\n  {r['nazva']}\n  {snippet(r['tekst'], pats)}\n  {r['link']}  {d.get('edrsr') or ''}\n")
    print(f'Знайдено позицій: {n}' + (f' (показано {a.limit})' if n > a.limit else ''))


def search_digests(a, pats):
    cat = {x['id']: x for x in json.load(open(os.path.join(ROOT, 'dajdzhesty', 'katalog.json'), encoding='utf-8'))}
    if not a.tekst:
        n = 0
        with open(os.path.join(ROOT, 'dajdzhesty', 'zmist_usi.tsv'), encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                if a.sud and r['sud'].lower() != a.sud.lower():
                    continue
                if hit(r['punkt'] + ' ' + r['dajdzhest'], pats):
                    n += 1
                    if n <= a.limit:
                        print(f"[{r['sud']}, {r['typ'].lower()}, {r['rik']}] {r['dajdzhest']}\n  с. {r['storinka'] or '?'}: {r['punkt']}\n  dajdzhesty/zmist/{r['id']}.md\n")
        print(f'Знайдено пунктів змісту: {n}' + (f' (показано {a.limit})' if n > a.limit else ''))
        return
    znaideni = []
    for i, it in cat.items():
        if a.sud and it['sud'].lower() != a.sud.lower():
            continue
        p = os.path.join(ROOT, 'dajdzhesty', 'tekst', f'{i}.txt.gz')
        if not os.path.exists(p):
            continue
        pages = gzip.open(p, 'rt', encoding='utf-8').read().split('\f')
        found = [k + 1 for k, pg in enumerate(pages) if hit(re.sub(r'\s+', ' ', pg), pats)]
        if found:
            znaideni.append((it, pages, found))
    # спершу дайджести, де тема займає більше сторінок, за рівної кількості — новіші
    znaideni.sort(key=lambda x: (-len(x[2]), -int(str(x[0].get('rik') or 0)[:4] or 0)))
    for it, pages, found in znaideni[:a.limit]:
        first = re.sub(r'\s+', ' ', pages[found[0] - 1])
        print(f"[{it['sud']}, {it['typ'].lower()}, {it['rik']}] {it['nazva']}\n  сторінок зі збігом: {len(found)} — {', '.join(map(str, found[:20]))}{' …' if len(found) > 20 else ''}\n  {snippet(first, pats)}\n  {it['dzherelo'] or it['pdf']}\n")
    n = len(znaideni)
    print(f'Знайдено дайджестів: {n}' + (f' (показано {a.limit}; порядок — за кількістю сторінок зі збігом)' if n > a.limit else ''))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('zapyt', nargs='?', default='')
    ap.add_argument('--riven', type=int, choices=range(1, 6), metavar='{1..5}', help='1 зразкові, 2 +ВП, 3 +ОП, 4 +палати, 5 усі')
    ap.add_argument('--sud', help='Велика Палата / КАС / КГС / ККС / КЦС (для дайджестів також ЄСПЛ, Суд ЄС)')
    ap.add_argument('--rubryka', help='частина назви рубрики')
    ap.add_argument('--sprava', help='номер справи')
    ap.add_argument('--poznachka', action='store_true', help='лише «З відступом» / «Змінено»')
    ap.add_argument('--dajdzhesty', action='store_true')
    ap.add_argument('--tekst', action='store_true', help='шукати в повних текстах дайджестів')
    ap.add_argument('--haluz', help='код галузі (C01…C14, P01…P09, K01, K02, S01, V01); для колегій — автоматична розмітка')
    ap.add_argument('--typ', help='тип питання: Ю, ПП, МП, СС; для колегій — автоматична розмітка')
    ap.add_argument('--pidtyp', help='підтип процесуального питання (частина назви, напр. «строки», «докази»)')
    ap.add_argument('--bez-kolehii', action='store_true', help='не показувати колегії')
    ap.add_argument('--id', type=int, nargs='+', help='повний текст позиції(й) за номером')
    ap.add_argument('--limit', type=int, default=30)
    a = ap.parse_args()
    if a.id:
        return show_id(a)
    pomylka = perevirka(a)
    if pomylka:
        sys.exit(pomylka)
    try:
        pats = patterns(a.zapyt)
    except ZapytError as e:
        sys.exit(f'Помилка в запиті: {e}. Синтаксис: слова, слово*, "фраза", слово OR слово, NOT слово.')
    (search_digests if a.dajdzhesty else search_positions)(a, pats)


if __name__ == '__main__':
    main()
