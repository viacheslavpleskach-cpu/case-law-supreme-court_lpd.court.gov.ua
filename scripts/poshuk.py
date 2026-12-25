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
рівнозначні; без суфікса («587/1382/15») — знаходить і «587/1382/15-ц» (позначка «неповний збіг»); явний суфікс
має збігтися («-к» не знаходить «-ц»; латинська «-c» = «-ц»).

З 20.12.2026 (аудит «Судова практика у документах ВРП», раунд 1, № 10–14): за --sprava друкуються саме ті рішення
позиції, що збіглися, з датою, номерами, складом і джерелом складу; роль рішення в позиції — лише з поля бази
(зразкова, якою відступлено, від якої відступлено), за порядком у переліку lpd не присвоюється; рівень позиції
(«Велика Палата», «Палата») — не склад конкретного акта; у --id відступ має два стани — факт відступу (nadiinist)
і ідентифікація акта (akt: «ідентифіковано» / «ймовірно» з кандидатами); --dajdzhesty з ключами позицій
(--sprava, --riven, --rubryka, --poznachka, --haluz, --typ, --pidtyp, --bez-kolehii) — помилка; у дайджестах
показано охоплення (дайджести без змісту чи тексту).

З 22.12.2026 порожній, обрізаний чи неповний файл бази (позиції, класифікація — також за кількістю у звітах; каталог і зміст
дайджестів) — зупинка з поясненням, а не «Знайдено позицій: 0» чи неповна видача; пошкоджений текст дайджесту названо окремо.
З 22.12.2026 «OR NOT» у запиті — помилка з поясненням: раніше умова мовчки читалася інакше, ніж написано.
З 24.12.2026 --sprava приймає «№ …» і «справа № …» (раніше — «Знайдено позицій: 0» без попередження); кілька номерів чи рядок без
цифр — помилка; за номером із роком чотирма цифрами — підказка.
З 25.12.2026 позиція, норму якої після неї визнав неконституційною КСУ або змінив закон, має у видачі рядок «⚠ НОРМУ
ЗМІНЕНО» (ручний перелік data/zminy_normy.csv; без позначки — не означає, що норма не змінювалася).
З 25.12.2026 позиція, назва чи текст якої ширші за справи, з яких її виведено, має рядок «ℹ ПРО ЗМІСТ» (ручний перелік
data/prymitky_zmistu.csv; окремий файл, щоб старіші версії скрипта його не читали й не зупинялися).
"""
import argparse, csv, gzip, json, os, re, sys, zlib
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


def nomer_spravy(s):
    """Номер справи з --sprava: «№», «справа №» і лапки — не частина номера; один номер за раз."""
    t = re.sub(r'^[\s"«“„(]*(?:у\s+)?(?:номер\s+)?(?:справ\w*(?=[\s№:]))?[\s№:]*', '', s or '', flags=re.I).strip(' "«»“”„()')
    if not re.search(r'\d', t):
        raise ZapytError(f'--sprava «{s}»: немає номера справи (приклад: 990SCGC/12/24)')
    if re.search(r'[,;]', t) or len(re.findall(r'\d+/\d+/\d{2}(?!\d)', t)) > 1:
        raise ZapytError(f'--sprava «{s}»: потрібен один номер — для кожної справи окремий запуск')
    return t


def pidkazka_nomera(n):
    m = re.fullmatch(r'(\d+/\d+)/20(\d\d)(-\D{1,4})?', norm_case(n))
    return f'Рік у номері справи пишуть двома цифрами: «{m[1]}/{m[2]}{(m[3] or "").lower()}».' if m else ''


SUFIKS = re.compile(r'-([^\W\d_]{1,3})$')
SUFIKS_DVIINYKY = {'C': 'Ц'}   # латинська «c» у суфіксі — транслітерація «ц» (з 19.12.2026), лише в позиції суфікса


def sufiks(s):
    m = SUFIKS.search(norm_case(s))
    return SUFIKS_DVIINYKY.get(m.group(1), m.group(1)) if m else ''


def case_match_detail(q, sprava):
    """(збіг, неповний): точний збіг; або однакова основа й однаковий суфікс (з двійниками латиниці й кирилиці);
    або в одному з номерів суфікса немає — збіг, позначений як неповний. Різні явні суфікси («-к» і «-ц») — не збіг."""
    if not sprava:
        return False, False
    if norm_case(q) == norm_case(sprava):
        return True, False
    if case_base(q) != case_base(sprava):
        return False, False
    sq, ss = sufiks(q), sufiks(sprava)
    if sq and ss:
        return sq == ss, False
    return True, True


def case_match(q, sprava):
    """Збіг номера справи (див. case_match_detail); неповний збіг без суфікса — теж True."""
    return case_match_detail(q, sprava)[0]


ROLI = (('zrazkova', 'зразкова справа'), ('vidstup', 'постанова, якою відступлено від позиції'),
        ('vidstup_vid', 'постанова, від висновку якої відступлено'))


def rol(d):
    """Роль рішення в позиції — лише з полів бази; порядок у переліку lpd ролі не визначає (№ 10)."""
    r = [n for k, n in ROLI if d.get(k)]
    return 'роль: ' + '; '.join(r) if r else 'роль у позиції не визначено (lpd ролей рішень не позначає; порядок у переліку — не роль)'


def sklad_text(d):
    """Склад акта з джерелом або «склад не визначено» (№ 12): рівень позиції й тег суду lpd складом не є."""
    if d.get('sklad'):
        return f"склад: {d['sklad']} (джерело: {d.get('sklad_dzherelo') or 'не зазначено'})"
    return 'склад не визначено'


def rishennia_riadok(d, nepovnyi=False):
    return (f"{d.get('data') or '—'} № {d.get('sprava') or '—'}, провадження {d.get('provadzhennia') or '—'}, "
            f"суд {d.get('sud') or '—'}, {sklad_text(d)}; {rol(d)}" + (' — неповний збіг: у запиті немає суфікса'
                                                                         if nepovnyi else '')
            + (f"  {d.get('edrsr')}" if d.get('edrsr') else ''))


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
            if pending_or:                          # «a OR NOT b c» мовчки читалося як «(a OR c) NOT b» (22.12.2026)
                raise ZapytError('після OR не може стояти NOT: винесіть NOT слово в кінець запиту')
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


class BazaPoshkodzhena(Exception):
    """Файл бази порожній, обрізаний чи не того типу: «знайдено 0» за ним не можна (22.12.2026)."""


VIDNOVYTY = 'Відновіть базу (новий клон репозиторію або git checkout -- data dajdzhesty) і повторіть.'


def ochikuvano(zvit):
    """Кількість записів зі службового звіту бази (statystyka.json, klasyfikatsiia*_zvit.json); None — невідома."""
    try:
        with open(os.path.join(ROOT, 'data', zvit), encoding='utf-8') as f:
            n = json.load(f)['pozytsii']
        return n if isinstance(n, int) and not isinstance(n, bool) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def chytaty_jsonl(fn, zvit):
    """Записи data/<fn>; порожній чи обрізаний файл, рядок не того типу, інша кількість, ніж у звіті, — BazaPoshkodzhena."""
    rez, n = [], 0
    try:
        with open(os.path.join(ROOT, 'data', fn), encoding='utf-8') as f:
            for n, l in enumerate(f, 1):
                d = json.loads(l)
                if not isinstance(d, dict) or 'id' not in d:
                    raise ValueError('не той тип даних')
                rez.append(d)
    except FileNotFoundError:
        raise BazaPoshkodzhena(f'data/{fn}: файла немає')
    except ValueError as e:
        raise BazaPoshkodzhena(f'data/{fn}: рядок {max(n, 1)} не читається ({str(e)[:60]})')
    ochik = ochikuvano(zvit)
    if not rez or (ochik is not None and ochik != len(rez)):
        raise BazaPoshkodzhena(f'data/{fn}: записів {len(rez)}' + (f' замість {ochik} (data/{zvit})' if ochik is not None else ''))
    return rez


def pozytsii():
    return chytaty_jsonl('pozytsii.jsonl', 'statystyka.json')


def katalog():
    """dajdzhesty/katalog.json — перелік дайджестів."""
    try:
        with open(os.path.join(ROOT, 'dajdzhesty', 'katalog.json'), encoding='utf-8') as f:
            k = json.load(f)
        if not (isinstance(k, list) and k and all(isinstance(x, dict) and x.get('id') for x in k)):
            raise ValueError('порожній або не той тип даних')
        return k
    except (OSError, ValueError) as e:
        raise BazaPoshkodzhena(f'dajdzhesty/katalog.json не читається ({str(e)[:80]})')


def load_klas():
    """Класифікація позицій; пошкоджений файл не замовчується: інакше --haluz і --typ мовчки губили б позиції."""
    return {d['id']: d for fn, zvit in (('klasyfikatsiia.jsonl', 'klasyfikatsiia_zvit.json'),
                                        ('klasyfikatsiia_kolehii.jsonl', 'klasyfikatsiia_kolehii_zvit.json'))
            for d in chytaty_jsonl(fn, zvit)}


ZMINY_POLIA = ('id', 'podiia', 'akt', 'data', 'norma', 'naslidok', 'postanova_vs', 'edrsr')


def load_zminy():
    """data/zminy_normy.csv — ручний перелік позицій, норму яких пізніше змінив КСУ чи закон: {id: [рядки]}. Пошкоджений
    файл чи рядок — зупинка, а не мовчки втрачена позначка; файла немає — попередження."""
    rez = {}
    try:
        with open(os.path.join(ROOT, 'data', 'zminy_normy.csv'), encoding='utf-8', newline='') as f:
            r = csv.DictReader(f, delimiter=';')
            if tuple(r.fieldnames or ()) != ZMINY_POLIA:
                raise ValueError('не ті колонки')
            for n, d in enumerate(r, 2):
                if None in d or None in d.values() or not (d['akt'] and d['norma']) or d['podiia'] not in ('КСУ', 'закон') \
                        or not re.fullmatch(r'\d{4}-\d\d-\d\d', d['data']):
                    raise ValueError(f'рядок {n}')
                rez.setdefault(int(d['id']), []).append(d)
    except FileNotFoundError:   # клон бази, старший за цей перелік
        print('ПОПЕРЕДЖЕННЯ: data/zminy_normy.csv немає — позначок «НОРМУ ЗМІНЕНО» не показано (оновіть клон бази)', file=sys.stderr)
    except (OSError, ValueError) as e:
        raise BazaPoshkodzhena(f'data/zminy_normy.csv не читається ({str(e)[:80]})')
    return rez


def zmina_riadok(z):
    """«⚠ НОРМУ ЗМІНЕНО …» — для --id і видачі пошуку."""
    d = '.'.join(reversed(z['data'].split('-')))
    diia = 'визнано неконституційною' if z['podiia'] == 'КСУ' else 'змінено законом'
    return (f"  ⚠ НОРМУ ЗМІНЕНО ({d}): {z['norma']} — {diia}, {z['akt']}" + (f"; наслідок: {z['naslidok']}" if z['naslidok'] else '')
            + (f"; Верховний Суд після зміни — {z['postanova_vs']} {z['edrsr']}".rstrip() if z['postanova_vs'] else ''))


PRYMITKY_POLIA = ('id', 'prymitka', 'pidstava', 'perevireno')


def load_prymitky():
    """data/prymitky_zmistu.csv — ручні примітки про зміст позицій: {id: [рядки]}. Пошкоджений файл чи рядок — зупинка;
    файла немає (старіший клон) — без приміток."""
    rez = {}
    try:
        with open(os.path.join(ROOT, 'data', 'prymitky_zmistu.csv'), encoding='utf-8', newline='') as f:
            r = csv.DictReader(f, delimiter=';')
            if tuple(r.fieldnames or ()) != PRYMITKY_POLIA:
                raise ValueError('не ті колонки')
            for n, d in enumerate(r, 2):
                if None in d or not all(d.values()) or not re.fullmatch(r'\d{4}-\d\d-\d\d', d['perevireno']):
                    raise ValueError(f'рядок {n}')
                rez.setdefault(int(d['id']), []).append(d)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        raise BazaPoshkodzhena(f'data/prymitky_zmistu.csv не читається ({str(e)[:80]})')
    return rez


def prymitka_riadok(z):
    """«ℹ ПРО ЗМІСТ …» — для --id і видачі пошуку."""
    return f"  ℹ ПРО ЗМІСТ: {z['prymitka']} (підстава: {z['pidstava']}; перевірено {'.'.join(reversed(z['perevireno'].split('-')))})"


def stan_vidstupu(x):
    """Два стани (№ 13): факт відступу (nadiinist) і ідентифікація акта (akt, з кандидатами). Записи, зібрані до
    20.12.2026, поля akt не мають — їхню ідентифікацію акта не перевірено."""
    s = f"факт відступу: {x.get('nadiinist') or '—'}; акт: "
    if not x.get('akt'):
        return s + 'акт не перевірено (дані до 20.12.2026) — звірити дату й постанову в ЄДРСР'
    s += x['akt']
    k = x.get('kandydaty') or []
    if len(k) > 1:
        s += ' — кандидати: ' + '; '.join(f"{c.get('data') or '—'} № {c.get('sprava')} {c.get('edrsr') or ''}".strip() for c in k)
    return s


def show_id(a):
    klas, zminy = load_klas(), load_zminy()
    prymitky = load_prymitky()
    bulo = set()
    for r in pozytsii():
        if r['id'] in a.id:
            bulo.add(r['id'])
            k = klas.get(r['id'], {})
            print(f"#{r['id']} рівень позиції: {r['riven_nazva']} · тег суду lpd: {r['sud'] or '—'} | {r['link']}")
            if k:
                print(f"  юрисдикція: {k['yurysdyktsiia']} · тип: {k['typ']}{' / ' + k['pidtyp'] if k.get('pidtyp') else ''} · галузі: {', '.join(k['haluz'])} · {k['chynnist']}"
                      + (f" · розмітка: {k['dzherelo']}" + (f", надійність {k['nadiinist']} ({k['ymovirnist']})" if k.get('ymovirnist') is not None else '') if r['riven'] == 5 else '')
                      + (f" · примітка: {k['prymitka']}" if k.get('prymitka') else ''))
            if r.get('poznachka_za_tekstom'):
                print('  УВАГА: позначку «Змінено» встановлено за текстом позиції — на lpd.court.gov.ua її немає')
            for z in zminy.get(r['id'], []):
                print(zmina_riadok(z))
            for z in prymitky.get(r['id'], []):
                print(prymitka_riadok(z))
            print(f"  НАЗВА: {r['nazva']}")
            if k.get('rezyume'):
                print(f"  РЕЗЮМЕ: {k['rezyume']}")
            print(f"  ТЕКСТ: {r['tekst']}")
            for d in r['rishennia']:
                print(f"  рішення: {rishennia_riadok(d)}")
            for x in r.get('vidstupleno_u') or []:
                print(f"  ВІДСТУПЛЕНО: {korotko(x)} {x.get('edrsr') or ''} [{x['dzherelo']}; {stan_vidstupu(x)}]" + (f" — позиція #{x['pozytsii'][0]}" if x.get('pozytsii') else ''))
            if (r.get('poznachka') or '').startswith('Змінено') and not r.get('vidstupleno_u'):
                print('  ВІДСТУПЛЕНО: постанову не встановлено')
            for x in r.get('vidstupleno_vid') or []:
                print(f"  ВІДСТУПЛЕНО ВІД: {korotko(x)} {x.get('edrsr') or ''} [{x['dzherelo']}; {stan_vidstupu(x)}]" + (f" — позиція #{x['pozytsii'][0]}" if x.get('pozytsii') else ''))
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
            sudy = sorted({x['sud'] for x in katalog() if x.get('sud')})
        else:
            sudy = sorted({r['sud'] or '' for r in pozytsii()} - {''})
        kanon = next((x for x in sudy if x.lower() == a.sud.strip().lower()), None) \
            or next((k for k, v in SUD_SYNONIMY.items() if a.sud.strip().lower() in v and k in sudy), None)
        if not kanon:
            return f'--sud: «{a.sud}» — можливі: {", ".join(sudy)}'
        a.sud = kanon
    return None


def search_positions(a, pats):
    n = 0
    klas, zminy = load_klas(), load_zminy()
    prymitky = load_prymitky()
    for r in pozytsii():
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
        zbihy = []
        if a.sprava:
            zbihy = [(d, nep) for d in r['rishennia'] for ok, nep in [case_match_detail(a.sprava, d.get('sprava'))] if ok]
            if not zbihy:
                continue
        if a.poznachka and not r['poznachka']:
            continue
        blob = r['nazva'] + '\n' + r['tekst']
        if pats and not hit(blob, pats):
            continue
        n += 1
        if n <= a.limit:
            mk = f" [{r['poznachka']}]" if r.get('poznachka') else ''
            k = klas.get(r['id'])
            if k:
                mk += f" · {k['typ']}{'/' + k['pidtyp'] if k.get('pidtyp') else ''} {','.join(k['haluz'])}" + (f" (авто, {k['nadiinist']})" if k.get('dzherelo', '').startswith('авто') and r['riven'] == 5 else '')
            print(f"#{r['id']} рівень позиції: {r.get('riven_nazva')} · тег суду lpd: {r.get('sud') or '—'}{mk}\n  {r.get('nazva')}\n  {snippet(r.get('tekst') or '', pats)}\n  {r.get('link')}")
            for z in zminy.get(r['id'], []):
                print(zmina_riadok(z))
            for z in prymitky.get(r['id'], []):
                print(prymitka_riadok(z))
            if zbihy:
                for d, nep in zbihy:
                    print(f"  збіг за --sprava: {rishennia_riadok(d, nep)}")
                inshi = len(r['rishennia']) - len(zbihy)
                if inshi:
                    print(f"  інших рішень у позиції: {inshi} (перелік — --id {r['id']})")
            elif r['rishennia']:
                d = r['rishennia'][0]
                print(f"  рішень у позиції: {len(r['rishennia'])}; перше в переліку lpd: {rishennia_riadok(d)}")
            print("  формулу цитування — лише після --id і звірки постанови в ЄДРСР\n")
    print(f'Знайдено позицій: {n}' + (f' (показано {a.limit})' if n > a.limit else ''))
    if not n and a.sprava:
        print(f'За номером «{a.sprava}» позицій у базі lpd немає — це не означає, що немає рішень Верховного Суду в цій справі. '
              + pidkazka_nomera(a.sprava))


NESUMISNI_Z_DAJDZHESTAMY = (('sprava', '--sprava'), ('riven', '--riven'), ('rubryka', '--rubryka'),
                            ('poznachka', '--poznachka'), ('haluz', '--haluz'), ('typ', '--typ'), ('pidtyp', '--pidtyp'),
                            ('bez_kolehii', '--bez-kolehii'))


def nesumisni_z_dajdzhestamy(a):
    """Ключі пошуку позицій, яких дайджести не мають (№ 14): раніше вони мовчки не застосовувалися."""
    return [k for pole, k in NESUMISNI_Z_DAJDZHESTAMY if getattr(a, pole, None)]


def search_digests(a, pats):
    cat = {x['id']: x for x in katalog()}
    vybrani = [i for i, it in cat.items() if not a.sud or (it.get('sud') or '').lower() == a.sud.lower()]
    pidkazka = ('Пункт змісту чи сторінка — лише вказівка, де шукати: відкрити сторінку дайджесту й саму постанову '
                '(і її позицію в базі) перед використанням.')
    if not a.tekst:
        n, zi_zmistom = 0, set()
        zmist = os.path.join(ROOT, 'dajdzhesty', 'zmist_usi.tsv')
        if not os.path.isfile(zmist):
            raise BazaPoshkodzhena('dajdzhesty/zmist_usi.tsv: файла немає')
        try:
            with open(zmist, encoding='utf-8') as f:
                ryadky = list(csv.DictReader(f, delimiter='\t'))
            if any(None in r.values() or 'id' not in r for r in ryadky):
                raise ValueError
        except (ValueError, csv.Error):
            raise BazaPoshkodzhena('dajdzhesty/zmist_usi.tsv обрізаний чи не того типу')
        for r in ryadky:
            zi_zmistom.add(r['id'])
            if a.sud and r['sud'].lower() != a.sud.lower():
                continue
            if hit(r['punkt'] + ' ' + r['dajdzhest'], pats):
                n += 1
                if n <= a.limit:
                    print(f"[{r['sud']}, {r['typ'].lower()}, {r['rik']}] {r['dajdzhest']}\n  с. {r['storinka'] or '?'}: {r['punkt']}\n  dajdzhesty/zmist/{r['id']}.md\n")
        if not zi_zmistom:
            raise BazaPoshkodzhena('dajdzhesty/zmist_usi.tsv порожній')
        bez = [i for i in vybrani if i not in zi_zmistom]
        print(f'Знайдено пунктів змісту: {n}' + (f' (показано {a.limit})' if n > a.limit else ''))
        print(f'Охоплення: зміст є для {len(vybrani) - len(bez)} з {len(vybrani)} дайджестів'
              + (f'; без змісту: {len(bez)} (шукайте з --tekst)' if bez else '') + '. ' + pidkazka)
        return
    znaideni, bez_tekstu, poshkodzheni = [], [], []
    for i in vybrani:
        it = cat[i]
        p = os.path.join(ROOT, 'dajdzhesty', 'tekst', f'{i}.txt.gz')
        if not os.path.exists(p):
            bez_tekstu.append(i)
            continue
        try:
            with gzip.open(p, 'rt', encoding='utf-8') as f:
                tekst = f.read()
        except (OSError, EOFError, ValueError, zlib.error):
            tekst = ''
        if not tekst.strip():                       # порожній чи обрізаний файл — не «переглянуто»
            poshkodzheni.append(i)
            continue
        pages = tekst.split('\f')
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
    print(f'Охоплення: переглянуто текстів {len(vybrani) - len(bez_tekstu) - len(poshkodzheni)} з {len(vybrani)} дайджестів'
          + (f'; без файлу тексту: {len(bez_tekstu)} (' + ', '.join(bez_tekstu[:10]) + (' …' if len(bez_tekstu) > 10 else '') + ')'
             if bez_tekstu else '')
          + (f'; файл тексту пошкоджено — не переглянуто: {len(poshkodzheni)} (' + ', '.join(poshkodzheni[:10]) + ')' if poshkodzheni else '')
          + '. ' + pidkazka)


def main():
    try:
        return _main()
    except BazaPoshkodzhena as e:
        sys.exit(f'База пошкоджена чи неповна — пошук зупинено: {e}. {VIDNOVYTY}')


def _main():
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
    if a.dajdzhesty and nesumisni_z_dajdzhestamy(a):
        sys.exit(f"--dajdzhesty несумісний з {', '.join(nesumisni_z_dajdzhestamy(a))}: дайджести не мають номерів справ, "
                 "рівнів, рубрик, позначок і класифікації позицій. Приберіть ці ключі або шукайте позиції без --dajdzhesty "
                 "(у дайджестах можна обмежити лише --sud).")
    if a.sprava is not None:
        try:
            a.sprava = nomer_spravy(a.sprava)
        except ZapytError as e:
            sys.exit(str(e))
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
