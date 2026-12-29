#!/usr/bin/env python3
"""Дзеркало дайджестів на supreme.court.gov.ua: звірка з каталогом lpd, дати публікації, доступність файлів.

Автор: В'ячеслав Плескач

Джерела (звичайний HTML, windows-1251, браузер не потрібен):
  • «Аналіз судової практики» — дерево груп із посиланнями на всі PDF:
    https://supreme.court.gov.ua/supreme/pokazniki-diyalnosti/analiz/
  • «Інформація про опубліковані дайджести та огляди» — анонси з датою публікації (?page=N):
    https://supreme.court.gov.ua/supreme/pres-centr/info_anons_daidgest_oglyad/

  python3 scripts/dzerkalo_supreme.py              # нові анонси + звірка
  python3 scripts/dzerkalo_supreme.py --all        # усі сторінки анонсів
  python3 scripts/dzerkalo_supreme.py --check      # + перевірити доступність кожного PDF (HEAD)
  python3 scripts/dzerkalo_supreme.py --korotki    # + розкрити короткі посилання (KOROTKI) в анонсах без PDF; лише вручну

Дайджести — з dajdzhesty/katalog.json, а ті, яких у ньому ще немає, — зі свіжого переліку lpd (cache/raw_latest.json.gz,
його пише lpd_sync.py). У щотижневому порядку digest_sync.py доповнює каталог лише після цього скрипта, тож без переліку lpd
новий дайджест потрапляв у dzerkalo.csv з датою оприлюднення аж наступного тижня.

Анонси 2021–2023 років часто мають замість PDF коротке посилання (bit.ly, is.gd, cutt.ly, rb.gy). З --korotki скрипт читає,
куди веде посилання сервісів KOROTKI (один запит на секунду, без переходу), і записує PDF сайту суду в cache/anons.json
(поле korotke — саме посилання). Решту анонсів зіставляє з дайджестами za_nazvoiu():
суд і період («Огляд … ККС ВС за жовтень 2023 року») або однакова назва. Дата ставиться, лише якщо анонс і дайджест із таким
ключем по одному, анонс пізніший за кінець періоду і дата узгоджується з місцем у каталозі (він іде від нових до старих):
інакше нова редакція огляду дістала б дату давнього анонсу з тією самою назвою. У dzerkalo.csv такі рядки мають zbih = «назва».

Результат: dajdzhesty/dzerkalo.csv, dajdzhesty/dodatkovi_fajly_supreme.csv, cache/anons.json.
"""
import argparse, calendar, collections, csv, datetime as dt, gzip, html, json, os, re, statistics, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = 'https://supreme.court.gov.ua'
ANALIZ = BASE + '/supreme/pokazniki-diyalnosti/analiz/'
ANONS = BASE + '/supreme/pres-centr/info_anons_daidgest_oglyad/'
UA = {'User-Agent': 'Mozilla/5.0 (case-law-supreme-court mirror check)'}
ACACHE = os.path.join(ROOT, 'cache', 'anons.json')
KATALOG = os.path.join(ROOT, 'dajdzhesty', 'katalog.json')
RAW = os.path.join(ROOT, 'cache', 'raw_latest.json.gz')
SLUZHBY = ('bit.ly', 'cutt.ly', 'is.gd', 'rb.gy')
KOROTKI = SLUZHBY        # сервіси, разові запити до яких дозволив власник (29.12.2026: cutt.ly, is.gd, далі bit.ly, rb.gy)
LPD_PDF = 'https://lpd-api-prod.court.gov.ua/api/v1/digest/file/'


def get(url, method='GET', timeout=60):
    u = urllib.parse.quote(url, safe=':/?=&%#')
    r = urllib.request.Request(u, headers=UA, method=method)
    return urllib.request.urlopen(r, timeout=timeout)


def page(url):
    for t in range(3):
        try:
            return get(url).read().decode('cp1251', 'replace')
        except Exception as e:
            print('  помилка', url, e, file=sys.stderr)
            time.sleep(3 * (t + 1))
    raise RuntimeError(url)


def norm(u):
    return re.sub(r'^https?://(www\.)?', '', urllib.parse.unquote(u).lower().split('?')[0])


def fname(u):
    return norm(u).rsplit('/', 1)[-1]


class Tree(HTMLParser):
    """Дерево «Аналіз судової практики»: групи (documents__container-group) і документи (a.documents__container)."""

    def __init__(self):
        super().__init__()
        self.stack, self.path, self.out, self.cap, self.buf, self.href = [], [], [], False, '', None

    def handle_starttag(self, tag, a):
        a = dict(a)
        cls = a.get('class') or ''
        if tag in ('div', 'ul', 'li', 'span', 'a'):
            self.stack.append(cls)
        if tag == 'a' and 'documents__container' in cls:
            self.href = a.get('href')
        if tag == 'span' and cls == 'documents__title':
            self.cap, self.buf = True, ''

    def handle_endtag(self, tag):
        if tag == 'span' and self.cap:
            self.cap = False
            txt = re.sub(r'\s+', ' ', html.unescape(self.buf)).strip()
            if self.href:
                self.out.append({'shliakh': [p for _, p in self.path], 'nazva': txt, 'url': urllib.parse.urljoin(BASE, self.href.strip())})
                self.href = None
            else:
                d = sum(1 for c in self.stack if 'documents__documents' in c)
                self.path = [x for x in self.path if x[0] < d] + [(d, txt)]
        if tag in ('div', 'ul', 'li', 'span', 'a') and self.stack:
            self.stack.pop()

    def handle_data(self, d):
        if self.cap:
            self.buf += d


def analiz_tree():
    t = page(ANALIZ)
    p = Tree()
    p.feed(t[t.find('<ul class="documents">'):])
    return p.out


def anons(all_pages=False):
    known = json.load(open(ACACHE, encoding='utf-8')) if os.path.exists(ACACHE) else []
    seen = {a['nid'] for a in known}
    new, n = [], 1
    while True:
        t = page(ANONS + (f'?page={n}' if n > 1 else ''))
        items = [{'url': BASE + m.group(1), 'nid': m.group(2), 'nazva': re.sub(r'\s+', ' ', html.unescape(m.group(3))).strip(), 'data': m.group(4).strip()}
                 for m in re.finditer(r'href="(/supreme/pres-centr/info_anons_daidgest_oglyad/(\d+)/)".*?news__title">(.*?)</h4>.*?news_date">([^<]+)', t, re.S)]
        fresh = [a for a in items if a['nid'] not in seen]
        new += fresh
        last = re.search(r'\?page=(\d+)>Остання', t)
        if not items or (not all_pages and len(fresh) < len(items)) or (last and n >= int(last.group(1))) or (not last and n > 1):
            break
        n += 1
        time.sleep(0.5)

    def pdfs(a):
        try:
            h = page(a['url'])
            a['pdf'] = [urllib.parse.urljoin(a['url'], x) for x in re.findall(r'href="([^"]+)"', h) if re.search(r'\.(pdf|docx?)(\?|$)', x, re.I)]
        except RuntimeError:
            a['pdf'] = []
        return a
    with ThreadPoolExecutor(3) as ex:
        new = list(ex.map(pdfs, new))
    allx = new + known
    os.makedirs(os.path.dirname(ACACHE), exist_ok=True)
    json.dump(allx, open(ACACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    return allx, len(new)


class BezPerekhodu(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def kudy_vede(u):
    """Адреса, на яку переспрямовує коротке посилання (саму сторінку не відкриває), або None."""
    try:
        urllib.request.build_opener(BezPerekhodu).open(urllib.request.Request(u, headers=UA), timeout=30).close()
    except urllib.error.HTTPError as e:
        return e.headers.get('Location') if e.code in (301, 302, 303, 307, 308) else None
    except Exception as e:
        print('  помилка', u, e, file=sys.stderr)
    return None


def korotki(an, storinka=page, kudy=kudy_vede, pauza=1.0):
    """Доповнює анонси без PDF файлами, на які ведуть короткі посилання. → (розкрито посилань, анонсів із PDF)
    Перше коротке посилання — сам огляд, далі можуть бути інші огляди, на які анонс лише посилається. Тому анонс, у якому перше
    посилання — сервісу поза KOROTKI, пропускається."""
    n = m = 0
    for a in an:
        if a.get('pdf'):
            continue
        posyl = [u for u in dict.fromkeys(re.findall(r'href="(https?://[^"]+)"', storinka(a['url'])))
                 if urllib.parse.urlsplit(u).hostname in SLUZHBY]
        if not posyl or urllib.parse.urlsplit(posyl[0]).hostname not in KOROTKI:
            continue
        for u in [u for u in posyl if urllib.parse.urlsplit(u).hostname in KOROTKI]:
            c = kudy(u)
            n += bool(c)
            time.sleep(pauza)
            h = urllib.parse.urlsplit(c or '').hostname or ''
            if (h == 'court.gov.ua' or h.endswith('.court.gov.ua')) and re.search(r'\.(pdf|docx?)$', urllib.parse.urlsplit(c).path, re.I):
                a.setdefault('pdf', []).append(c.split('?')[0])
                a.setdefault('korotke', []).append(u)
        m += bool(a.get('pdf'))
    return n, m


MONTHS = {'січня': 1, 'лютого': 2, 'березня': 3, 'квітня': 4, 'травня': 5, 'червня': 6, 'липня': 7, 'серпня': 8, 'вересня': 9, 'жовтня': 10, 'листопада': 11, 'грудня': 12}


def iso(d):
    m = re.match(r'(\d{1,2})\s+(\S+)\s+(\d{4})', d or '')
    return f'{m.group(3)}-{MONTHS.get(m.group(2), 0):02d}-{int(m.group(1)):02d}' if m else ''


SKOROCHENNIA = [(r"велик\w+ палат\w+(?: верховного суду| вс)?|\bвп вс\b", " вп "),
                (r"касаційного адміністративного суду у складі верховного суду|\bкас вс\b", " кас "),
                (r"касаційного господарського суду у складі верховного суду|\bкгс вс\b", " кгс "),
                (r"касаційного кримінального суду у складі верховного суду|\bккс вс\b", " ккс "),
                (r"касаційного цивільного суду у складі верховного суду|\bкцс вс\b", " кцс "),
                (r"європейського суду з прав людини|\bєспл\b", " єспл "), (r"суду європейського союзу", " сує "),
                (r"об.єднаної палати|\bоп\b", " оп "), (r"верховного суду|\bвс\b", " вс ")]
ZAHALNI = set('огляд огляди дайджест зведений актуальної актуальна судової судова практики практика правових позицій рішень рішеннями '
              'ухваленими за у в з із по та і року рік роки'.split())
MIS = {'січ': 1, 'лют': 2, 'берез': 3, 'квіт': 4, 'трав': 5, 'черв': 6, 'лип': 7, 'серп': 8, 'верес': 9, 'жовт': 10, 'листоп': 11, 'груд': 12}
MIS_RE = '(' + '|'.join(MIS) + r')[а-яіїє]*'
SUDY = {'вп', 'кас', 'кгс', 'ккс', 'кцс', 'єспл', 'сує'}


def kliuch_nazvy(nazva):
    """Ключ для зіставлення анонсу з дайджестом: ('період', суд, перший місяць, останній) або ('назва', слова); місяць — РРРРММ."""
    t = re.sub(r"[’ʼ`']", '’', re.sub(r'\s+', ' ', nazva.lower())).replace('–', '-').replace('—', '-')
    for a, b in SKOROCHENNIA:
        t = re.sub(a, b, t)
    p, z = None, t
    for vyraz, f in (
            (r'(\d\d)\.(\d\d)\.(\d{4})\s*(?:-|по)\s*(\d\d)\.(\d\d)\.(\d{4})', lambda g: (int(g[2] + g[1]), int(g[5] + g[4]))),
            (r'(?:і|i|перше) півріччя (\d{4})', lambda g: (int(g[0] + '01'), int(g[0] + '06'))),
            (MIS_RE + r'\s*(?:-|та|і)\s*' + MIS_RE + r'\s+(\d{4})', lambda g: (int(g[2]) * 100 + MIS[g[0]], int(g[2]) * 100 + MIS[g[1]])),
            (MIS_RE + r'\s+(\d{4})', lambda g: (int(g[1]) * 100 + MIS[g[0]],) * 2),
            (r'(?<!\d)(20\d\d) р[іо]к', lambda g: (int(g[0] + '01'), int(g[0] + '12')))):
        m = re.search(vyraz, t)
        if m:
            p, z = f(m.groups()), t[:m.start()] + ' ' + t[m.end():]
            break
    slova = [w for w in re.findall(r'[\w’]+', z) if w not in ZAHALNI]
    if p and len(set(slova)) == 1 and slova[0] in SUDY:
        return ('період', slova[0]) + p
    return ('назва', ' '.join(sorted(w for w in re.findall(r'[\w’]+', t.replace('(актуальна практика)', '')) if w not in ZAHALNI)))


def v_mezhakh(i, data, daty, dni=31, susidiv=5):
    """Чи узгоджується дата з місцем i у каталозі: не пізніша за датованих сусідів вище і не раніша за сусідів нижче (медіани, ±dni)."""
    d = dt.date.fromisoformat(data).toordinal()
    vyshche = [x for x in daty[:i] if x][-susidiv:]
    nyzhche = [x for x in daty[i + 1:] if x][:susidiv]
    return not (vyshche and d > statistics.median(vyshche) + dni) and not (nyzhche and d < statistics.median(nyzhche) - dni)


def za_nazvoiu(cat, an, datovani):
    """Анонси без PDF ↔ дайджести без дати: {індекс у cat: анонс}. datovani — {індекс: дата} за збігом PDF."""
    kd, ka = collections.defaultdict(list), collections.defaultdict(list)
    for i, it in enumerate(cat):
        kd[kliuch_nazvy(it['nazva'])].append(i)
    for x in an:
        if not x.get('pdf') and iso(x['data']):
            ka[kliuch_nazvy(x['nazva'])].append(x)
    daty = [dt.date.fromisoformat(datovani[i]).toordinal() if datovani.get(i) else None for i in range(len(cat))]
    out = {}
    for k, xs in ka.items():
        if len(xs) != 1 or len(kd.get(k, [])) != 1 or kd[k][0] in datovani:
            continue
        i, d = kd[k][0], iso(xs[0]['data'])
        if k[0] == 'період':
            y, m = divmod(k[3], 100)
            if d <= f'{y}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}':
                continue
        if v_mezhakh(i, d, daty):
            out[i] = xs[0]
    return out


def dajdzhesty():
    """Каталог дайджестів, перед ним — нові з переліку lpd, яких digest_sync.py ще не вніс. → (перелік, кількість нових)"""
    with open(KATALOG, encoding='utf-8') as f:
        kat = json.load(f)
    novi = []
    if os.path.exists(RAW):
        ids = {it['id'] for it in kat}
        with gzip.open(RAW, 'rt', encoding='utf-8') as f:
            perelik = json.load(f).get('digests') or []
        for d in perelik:
            if d['digestId'] not in ids:
                sud, typ = (d['typeLabel'].split(' • ') + [''])[:2]
                novi.append({'id': d['digestId'], 'sud': sud, 'typ': 'Тематичний' if typ.startswith('Темат') else 'Періодичний',
                             'nazva': d['title'].strip(), 'pdf': LPD_PDF + d['digestId'], 'dzherelo': d.get('externalUrl')})
    return novi + kat, len(novi)


def head(u):
    try:
        with get(u, 'HEAD') as r:
            return r.status, int(r.headers.get('Content-Length') or -1)
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:
        return 'помилка: ' + str(e)[:40], None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--korotki', action='store_true', help='розкрити короткі посилання в анонсах без PDF')
    a = ap.parse_args()
    cat, n_poza = dajdzhesty()
    tree = analiz_tree()
    an, n_new = anons(a.all)
    if a.korotki:
        n, m = korotki(an)
        json.dump(an, open(ACACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        print(f'короткі посилання: розкрито {n}, PDF сайту суду отримали {m} анонсів', file=sys.stderr)
    t_by_file = {fname(x['url']): x for x in tree}
    t_by_url = {norm(x['url']): x for x in tree}
    an_by_file = {}     # один PDF у кількох анонсах — дата першого: пізніші лише посилаються на нього або повторюють
    for x in sorted(an, key=lambda x: iso(x['data']) or '9999'):
        for u in x.get('pdf', []):
            an_by_file.setdefault(norm(u), x)       # повна адреса: назва файла буває однакова в різних оглядів
    rows, used = [], set()
    z_pdf = {i: an_by_file.get(norm(it['dzherelo'])) for i, it in enumerate(cat) if it.get('dzherelo')}
    z_nazvy = za_nazvoiu(cat, an, {i: iso(x['data']) for i, x in z_pdf.items() if x and iso(x['data'])})
    for i, it in enumerate(cat):
        f = fname(it['dzherelo']) if it.get('dzherelo') else None
        t = (t_by_url.get(norm(it['dzherelo'])) or t_by_file.get(f)) if f else None
        z = z_pdf.get(i) or z_nazvy.get(i)
        if f:
            used.add(f)
        rows.append({'id': it['id'], 'sud': it['sud'], 'typ': it['typ'], 'nazva': it['nazva'], 'lpd_pdf': it['pdf'],
                     'dzerkalo_pdf': t['url'] if t else (it.get('dzherelo') or ''), 'na_storintsi_analiz': 'так' if t else 'ні',
                     'rozdil_analiz': ' / '.join(t['shliakh']) if t else '', 'data_publikatsii': iso(z['data']) if z else '',
                     'anons': z['url'] if z else '', 'dostupnist': '', 'rozmir': '',
                     'zbih': 'назва' if i in z_nazvy else ('pdf' if z else '')})
    if a.check:
        with ThreadPoolExecutor(4) as ex:
            res = list(ex.map(lambda r: head(r['dzerkalo_pdf']) if r['dzerkalo_pdf'] else ('немає', None), rows))
        for r, (s, l) in zip(rows, res):
            r['dostupnist'], r['rozmir'] = s, l if l is not None else ''
    out = os.path.join(ROOT, 'dajdzhesty', 'dzerkalo.csv')
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    extra = []
    for x in tree:
        if fname(x['url']) not in used:
            extra.append({'dzherelo': 'Аналіз судової практики', 'nazva': x['nazva'], 'rozdil': ' / '.join(x['shliakh']), 'data_publikatsii': '', 'pdf': x['url']})
    for x in an:
        for u in x.get('pdf', []):
            if fname(u) not in used and fname(u) not in t_by_file:
                extra.append({'dzherelo': 'анонс', 'nazva': x['nazva'], 'rozdil': '', 'data_publikatsii': iso(x['data']), 'pdf': u})
    with open(os.path.join(ROOT, 'dajdzhesty', 'dodatkovi_fajly_supreme.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, ['dzherelo', 'nazva', 'rozdil', 'data_publikatsii', 'pdf'])
        w.writeheader()
        w.writerows(extra)
    st = {'u_katalozi_lpd': len(cat), 'z_nykh_shche_ne_v_katalozi': n_poza, 'na_storintsi_analiz': len(tree), 'zbig_z_lpd': sum(1 for r in rows if r['na_storintsi_analiz'] == 'так'),
          'lyshe_v_lpd': [r['nazva'] for r in rows if r['na_storintsi_analiz'] == 'ні'][:30], 'anonsiv': len(an), 'novykh_anonsiv': n_new,
          'datovano': sum(1 for r in rows if r['data_publikatsii']), 'z_nykh_za_nazvoiu': len(z_nazvy), 'dodatkovykh_fajliv': len(extra)}
    if a.check:
        st['dostupni_200'] = sum(1 for r in rows if r['dostupnist'] == 200)
    print(json.dumps(st, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
