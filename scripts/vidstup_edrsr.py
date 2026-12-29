#!/usr/bin/env python3
"""Реквізити постанов відступу, яких немає в базі lpd: пошук у ЄДРСР.

Автор: В'ячеслав Плескач

Для зв'язків відступу (поля vidstupleno_vid і vidstupleno_u), у яких постанову встановлено лише з тексту
позиції (номер справи й дата без doc_id), шукає постанову Верховного Суду в ЄДРСР скриптом edrsr.py
(скіл «edrsr-court-decisions», індекс edrsr-indeks) і доповнює суд, склад, doc_id і посилання на ЄДРСР.

Відбір: суди ВС (9951, 9911, 9921, 9931, 9941), форма «Постанова», дата ухвалення = дата з тексту позиції,
номер справи — точний збіг або повний номер, що починається з наведеного в тексті («922/2416» → «922/2416/17»,
«911/248/21» → «911/248/21 (911/1940/23)»), зокрема із суфіксом після дефіса («921/310/16» → «921/310/16-г/3»,
«757/34959/18» → «757/34959/18-ц»): vidstup_zviazky.py суфікс із номера відкидає. Точний збіг має перевагу.
Якщо неповному номеру того дня відповідають різні справи (напр. «-ц» і «-к») — «неоднозначно». Якщо того самого дня є кілька постанов, відкидаються тексти
«вступна та резолютивна частини» і вдвічі коротші за найдовший; якщо й тоді лишається кілька повних постанов —
посилання не обирається (лише суд і склад; примітка «неоднозначно», doc_id можна вписати в кеш вручну).
Склад (ВП / ОП / палата / колегія) — за шапкою тексту.

Результати зберігаються в data/vidstupy_edrsr.csv (кеш; ручні виправлення в ньому зберігаються):
повторний запит — лише для нових пар «справа + дата» і для не знайдених раніше (не частіше ніж раз на 28 днів).
Без edrsr.py (або в режимі --offline) застосовується лише кеш.

Використання — з lpd_sync.py (параметр --edrsr ШЛЯХ|auto) або окремо для перевірки:
  python3 scripts/vidstup_edrsr.py --edrsr auto          # дошукати й показати, що знайдено (pozytsii.jsonl не змінює)
"""
import csv, datetime as dt, glob, os, re, subprocess, sys, tempfile

VS = {'9951': 'Велика Палата', '9911': 'КГС', '9921': 'КАС', '9931': 'КЦС', '9941': 'ККС'}
POLIA = ['sprava', 'data', 'doc_id', 'sprava_edrsr', 'sud', 'sklad', 'inshi_doc_id', 'perevireno', 'prymitka']
POVTOR_DNIV = 28


def norm(c):
    return re.sub(r'[‐‑‒–—−]', '-', re.sub(r'\s+', '', c or ''))


def zbih(c, cn):
    """Збіг номера з тексту позиції (c) з номером ЄДРСР (cn): 0 — точний, 1 — c неповний (далі «/», «(» чи суфікс «-…»), None — ні."""
    if cn == c:
        return 0
    return 1 if c and cn.startswith((c + '/', c + '(', c + '-')) else None


def znaity_edrsr(shliakh):
    """Шлях до edrsr.py: заданий явно або 'auto' — плагін edrsr-court-decisions, далі копія в sdi-tools."""
    if not shliakh:
        return None
    if shliakh != 'auto':
        return shliakh if os.path.isfile(shliakh) else None
    kand = sorted(glob.glob(os.path.expanduser('~/.claude/plugins/**/edrsr-court-decisions/**/scripts/edrsr.py'), recursive=True))
    kand += [p for p in ('/home/claude/sdi-tools/edrsr_vybirka.py',) if os.path.isfile(p)]
    return kand[0] if kand else None


def zavantazhyty(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8-sig') as f:
        return {(norm(r['sprava']), r['data']): r for r in csv.DictReader(f, delimiter=';')}


def zberehty(path, kesh):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, POLIA, delimiter=';', extrasaction='ignore')
        w.writeheader()
        for k in sorted(kesh, key=lambda k: (k[1], k[0])):
            w.writerow(kesh[k])


def zapysy(rows):
    """Зв'язки відступу без doc_id, але з номером справи й датою."""
    for r in rows:
        for pole in ('vidstupleno_vid', 'vidstupleno_u'):
            for x in r.get(pole) or []:
                if not x.get('doc_id') and x.get('sprava') and x.get('data'):
                    yield x


def edrsr_zapyt(edrsr, potribni, sklad_fn, log):
    """potribni: {(справа, дата)} → {(справа, дата): рядок кешу}. Помилка edrsr.py — порожній результат."""
    today = dt.date.today()
    roky = sorted({int(d[:4]) for _, d in potribni})
    years = f"{roky[0]}-{min(roky[-1] + 1, today.year)}"
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, 'spravy.txt'), 'w', encoding='utf-8') as f:
            for c in sorted({c for c, _ in potribni}):
                f.write(c + '%\n')
        cmd = [sys.executable, '-I', edrsr, 'meta', '--case-file', 'spravy.txt', '--years', years,
               '--court', ','.join(VS), '--out', 'r.tsv']
        p = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=1200)
        if p.returncode != 0 or not os.path.exists(os.path.join(tmp, 'r.tsv')):
            riadky = (p.stderr or p.stdout or '').strip().splitlines()
            log('відступи (ЄДРСР): edrsr.py meta не виконано — ' + (riadky[-1] if riadky else 'без виводу'))
            return None
        with open(os.path.join(tmp, 'r.tsv'), encoding='utf-8') as f:
            docs = list(csv.DictReader(f, delimiter='\t'))
        kand = {}
        for c, d in potribni:
            hit = []
            for r in docs:
                if r.get('adjudication_date') != d or r.get('court_code') not in VS or r.get('judgment_form') != 'Постанова':
                    continue
                z = zbih(c, norm(r.get('cause_num')))
                if z is not None:
                    hit.append((z, r))
            if hit:
                best = min(t for t, _ in hit)
                kand[(c, d)] = [r for t, r in hit if t == best]
        # тексти кандидатів: склад за шапкою і вибір між кількома постановами того самого дня
        tsv = os.path.join(tmp, 'k.tsv')
        rr = {r['doc_id']: r for v in kand.values() for r in v}
        teksty = {}
        if rr:
            with open(tsv, 'w', encoding='utf-8', newline='') as f:
                w = csv.DictWriter(f, list(docs[0].keys()), delimiter='\t')
                w.writeheader()
                w.writerows(rr.values())
            p = subprocess.run([sys.executable, '-I', edrsr, 'texts', '--in', 'k.tsv', '--dir', 'texts'], cwd=tmp,
                               capture_output=True, text=True, timeout=1200)
            for i in rr:
                fn = os.path.join(tmp, 'texts', f'{i}.txt')
                if os.path.exists(fn):
                    teksty[i] = open(fn, encoding='utf-8', errors='replace').read()
            if len(teksty) < len(rr):
                log(f'відступи (ЄДРСР): тексти отримано для {len(teksty)} з {len(rr)} постанов (склад визначається лише за ними)')
        for (c, d) in potribni:
            v = kand.get((c, d))
            rec = {'sprava': c, 'data': d, 'perevireno': today.isoformat(), 'doc_id': '', 'sprava_edrsr': '', 'sud': '',
                   'sklad': '', 'inshi_doc_id': '', 'prymitka': ''}
            if not v:
                rec['prymitka'] = 'не знайдено в ЄДРСР (постанова ВС цієї дати з таким номером справи)'
                out[(c, d)] = rec
                continue
            if len({norm(r['cause_num']) for r in v}) > 1:     # неповному номеру відповідають різні справи — не обирати
                sudy = {r['court_code'] for r in v}
                rec.update(sud=VS[sudy.pop()] if len(sudy) == 1 else '', inshi_doc_id=','.join(r['doc_id'] for r in v),
                           prymitka='неоднозначно: цьому номеру того дня відповідають різні справи ('
                                    + ', '.join(sorted({r['cause_num'] for r in v})) + ') — обрати вручну, вписавши doc_id')
                out[(c, d)] = rec
                continue
            dovzh = lambda r: len(teksty.get(r['doc_id'], ''))
            povni = [r for r in v if not re.search(r'вступн\w*\s+(?:та|і)\s+резолютивн', teksty.get(r['doc_id'], '')[:600], re.I)] or v
            povni.sort(key=lambda r: (-dovzh(r), int(r['doc_id'])))
            povni = [r for r in povni if dovzh(r) >= 0.5 * dovzh(povni[0])]
            r0 = povni[0]
            sk = 'ВП' if r0['court_code'] == '9951' else (sklad_fn(teksty[r0['doc_id']]) if sklad_fn and r0['doc_id'] in teksty else None)
            rec.update(sprava_edrsr=r0['cause_num'] if norm(r0['cause_num']) != c else '', sud=VS[r0['court_code']], sklad=sk or '',
                       inshi_doc_id=','.join(r['doc_id'] for r in v if r is not r0))
            if len(povni) > 1:     # кілька повних постанов того самого дня — посилання не обирати навмання
                rec['inshi_doc_id'] = ','.join(r['doc_id'] for r in v)
                rec['prymitka'] = f'неоднозначно: {len(povni)} повні постанови цього дня (inshi_doc_id) — обрати вручну, вписавши doc_id'
            else:
                rec['doc_id'] = r0['doc_id']
                if rec['inshi_doc_id']:
                    rec['prymitka'] = 'того самого дня є й скорочений текст (вступна та резолютивна частини); обрано повний'
            out[(c, d)] = rec
    return out


def dopovnyty(rows, kesh_path, edrsr=None, sklad_fn=None, log=print):
    """Доповнює зв'язки відступу реквізитами з ЄДРСР (з кешу; з edrsr.py — і новими). → (доповнено, без doc_id)."""
    zap = list(zapysy(rows))
    kesh = zavantazhyty(kesh_path)
    today = dt.date.today()
    potribni = set()
    for x in zap:
        k = (norm(x['sprava']), x['data'])
        r = kesh.get(k)
        if r is None or (not r.get('doc_id') and (r.get('prymitka') or '').startswith('не знайдено') and (today - dt.date.fromisoformat(r.get('perevireno') or '2000-01-01')).days >= POVTOR_DNIV):
            potribni.add(k)
    shliakh = znaity_edrsr(edrsr)
    if potribni and edrsr and not shliakh:
        log(f'відступи (ЄДРСР): edrsr.py не знайдено ({edrsr}) — {len(potribni)} пар «справа + дата» лишилися без пошуку')
    elif potribni and shliakh:
        nove = edrsr_zapyt(shliakh, potribni, sklad_fn, log)
        if nove is not None:
            kesh.update(nove)
            zberehty(kesh_path, kesh)
            log(f"відступи (ЄДРСР): шукано {len(nove)} пар «справа + дата», знайдено {sum(1 for v in nove.values() if v['doc_id'])}")
    n = 0
    for x in zap:
        r = kesh.get((norm(x['sprava']), x['data']))
        if not r:
            continue
        if not r.get('doc_id'):     # неоднозначно: лише суд і склад
            if (r.get('prymitka') or '').startswith('неоднозначно'):
                x['sud'] = x.get('sud') or r.get('sud') or None
                x['sklad'] = x.get('sklad') or r.get('sklad') or None
                x['rekvizyty'] = 'ЄДРСР: ' + r.get('prymitka', '')
                if x.get('akt') in (None, 'не знайдено в базі'):
                    x['akt'] = 'ймовірно'   # кілька постанов того самого дня — акт не ідентифіковано (№ 13)
            continue
        if r.get('sprava_edrsr'):
            if not norm(r['sprava_edrsr']).startswith(norm(x['sprava']) + '-'):   # суфікс відкинув vidstup_zviazky.py, а не текст
                x['sprava_u_teksti'] = x['sprava']
            x['sprava'] = r['sprava_edrsr']
        x['doc_id'] = int(r['doc_id'])
        x['edrsr'] = f"https://reyestr.court.gov.ua/Review/{r['doc_id']}"
        x['sud'] = x.get('sud') or r.get('sud') or None
        x['sklad'] = x.get('sklad') or r.get('sklad') or None
        x['rekvizyty'] = 'ЄДРСР'
        if x.get('akt') in (None, 'не знайдено в базі'):   # дата з тексту + єдина повна постанова в ЄДРСР (№ 13)
            x['akt'] = 'ідентифіковано (ЄДРСР)'
        n += 1
    zalysh = sum(1 for x in zapysy(rows))
    log(f'відступи (ЄДРСР): реквізити доповнено для {n} зв\'язків; без doc_id лишилося {zalysh}')
    return n, zalysh


if __name__ == '__main__':
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument('--edrsr', default='auto')
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lpd_sync import sklad_from_head
    rows = [json.loads(l) for l in open(os.path.join(root, 'data', 'pozytsii.jsonl'), encoding='utf-8')]
    dopovnyty(rows, os.path.join(root, 'data', 'vidstupy_edrsr.csv'), a.edrsr, sklad_from_head)
    for r in rows:
        for pole in ('vidstupleno_vid', 'vidstupleno_u'):
            for x in r.get(pole) or []:
                if x.get('rekvizyty') == 'ЄДРСР':
                    print(r['id'], pole, x['sprava'], x['data'], x['sud'], x['sklad'], x['edrsr'])
