#!/usr/bin/env python3
"""Дані для вкладки «Практика Верховного Суду» спільного ресурсу «Judex» (https://prescient-dream.github.io/#vs): docs/dani.json, docs/dani_kolehii.json; docs/index.html — переадресація зі старої адреси (з 06.12.2026).
Поле «a» — дата оприлюднення позиції в Базі lpd (для порядку «Спершу останні додані» на вкладці; з 12.12.2026).
У «vu» і «vv» восьмий елемент — ідентифікація постанови відступу (`akt`: ідентифіковано / ідентифіковано (ЄДРСР) / ймовірно /
не знайдено в базі; з 20.12.2026, аудит практики № 13) — показ на вкладці додає хаб Judex.

Автор: В'ячеслав Плескач

  python3 scripts/klasyfikatsiia.py && python3 scripts/storinka.py
"""
import json, os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
DOCS = os.path.join(ROOT, 'docs')


def rishennia_bez_lpd():
    """data/rishennia_bez_lpd.csv (id;sprava;data;provadzhennia;sud;sklad;doc_id;nadiinist;prymitka): рішення для позицій,
    до яких lpd не прив'язав жодного рішення; встановлено вручну за оглядами ВС і звірено з ЄДРСР."""
    import csv
    p = os.path.join(DATA, 'rishennia_bez_lpd.csv')
    if not os.path.exists(p):
        return {}
    with open(p, encoding='utf-8', newline='') as f:
        return {int(x['id']): x for x in csv.DictReader(f, delimiter=';')}


def main():
    ruchni = rishennia_bez_lpd()
    pos = {}
    for l in open(os.path.join(DATA, 'pozytsii.jsonl'), encoding='utf-8'):
        r = json.loads(l)
        if r['riven'] <= 4:
            pos[r['id']] = r
    tx = json.load(open(os.path.join(DATA, 'taksonomiia.json'), encoding='utf-8'))
    out = []
    kol_path = os.path.join(DATA, 'klasyfikatsiia_kolehii.jsonl')
    pos5 = {}
    if os.path.exists(kol_path):
        for l in open(os.path.join(DATA, 'pozytsii.jsonl'), encoding='utf-8'):
            r = json.loads(l)
            if r['riven'] == 5:
                pos5[r['id']] = r
    src = [(json.loads(l), False) for l in open(os.path.join(DATA, 'klasyfikatsiia.jsonl'), encoding='utf-8')]
    if pos5:
        src += [(json.loads(l), True) for l in open(kol_path, encoding='utf-8')]
    out5 = []
    for k, is5 in src:
        r = (pos5 if is5 else pos).get(k['id'])
        if not r:
            continue
        man = ruchni.get(r['id']) if not r['rishennia'] else None
        if man:
            r = {**r, 'sud': r['sud'] or man['sud'], 'data_rishennia': r['data_rishennia'] or man['data'],
                 'rishennia': [{'sprava': man['sprava'], 'data': man['data'], 'provadzhennia': man['provadzhennia'],
                                'sklad': man['sklad'], 'doc_id': man['doc_id']}]}
            k = {**k, 'sprava': k.get('sprava') or man['sprava']}
        (out5 if is5 else out).append({
            'i': r['id'], 'd': k.get('data') or r['data_rishennia'] or '', 'ms': k.get('sprava') or '', 'r': r['riven'], 's': r['sud'] or '', 'y': k['yurysdyktsiia'],
            't': k['typ'], 'pt': k.get('pidtyp') or '', 'h': k['haluz'], 'c': k['chynnist'], 'n': r['nazva'], 'x': r['tekst'],
            'z': k.get('rezyume') or '', 'p': r['poznachka'] or '', 'v': k['dzherelo'] == 'перевірено', 'nd': k.get('nadiinist') or '',
            'rb': r['rubryky'][:3],
            'a': (r.get('opublikovano') or r.get('stvoreno') or '')[:10],      # дата оприлюднення в Базі — для «Спершу останні додані» (з 12.12.2026)
            'dr': [man['nadiinist'], man['prymitka']] if man else [],
            'ds': [[d.get('sprava') or '', d.get('data') or '', d.get('provadzhennia') or '', d.get('sklad') or '', d.get('doc_id') or '', 1 if d.get('vidstup') else (2 if d.get('vidstup_vid') else 0)]
                   for d in r['rishennia']],
            # елемент 7 — ідентифікація акта (з 20.12.2026; аудит практики, № 13): «ідентифіковано», «ідентифіковано (ЄДРСР)»,
            # «ймовірно» (дати в тексті немає або постанов кілька), «не знайдено в базі»; '' — дані до 20.12.2026
            'vu': [[x.get('sprava') or '', x.get('data') or '', x.get('sklad') or '', x.get('sud') or '', x.get('doc_id') or '',
                    x.get('nadiinist') or '', (x.get('pozytsii') or [''])[0], x.get('akt') or ''] for x in (r.get('vidstupleno_u') or [])[:2]],
            'vv': [[x.get('sprava') or '', x.get('data') or '', x.get('sklad') or '', x.get('sud') or '', x.get('doc_id') or '',
                    x.get('nadiinist') or '', (x.get('pozytsii') or [''])[0], x.get('akt') or ''] for x in (r.get('vidstupleno_vid') or [])],
        })
    for x in out + out5:
        if not x['dr']:
            del x['dr']
    out.sort(key=lambda x: (x['d'], x['i']), reverse=True)
    out5.sort(key=lambda x: (x['d'], x['i']), reverse=True)
    for x in out5:
        x.pop('z', None)
        x['rb'] = x['rb'][:2]
    os.makedirs(DOCS, exist_ok=True)
    meta = {'onovleno': dt.datetime.now(ZoneInfo('Europe/Kyiv')).strftime('%d.%m.%Y'), 'taksonomiia': tx['taksonomiia'], 'typy': tx['typy'],
            'kolehii': len(out5)}
    if out5:
        json.dump({'p': out5}, open(os.path.join(DOCS, 'dani_kolehii.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    json.dump({'meta': meta, 'p': out}, open(os.path.join(DOCS, 'dani.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    open(os.path.join(DOCS, 'index.html'), 'w', encoding='utf-8').write(HTML)
    open(os.path.join(DOCS, '.nojekyll'), 'w').write('')
    print('позицій на сторінці:', len(out), '; колегій (підвантаження за запитом):', len(out5))
    import indeksy_haluzi
    indeksy_haluzi.main()


HTML = r'''<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="utf-8">
<title>Практика Верховного Суду — перенесено на Judex</title>
<meta name="author" content="В'ячеслав Плескач">
<meta name="robots" content="noindex">
<link rel="canonical" href="https://prescient-dream.github.io/#vs">
<script>
/* сторінку перенесено на спільний ресурс; вкладку з адреси (#…) зберігаємо */
(function () { var m = {}; location.replace("https://prescient-dream.github.io/" + (m[location.hash.split("?")[0]] || "#vs")); })();
</script>
<meta http-equiv="refresh" content="1; url=https://prescient-dream.github.io/#vs">
</head>
<body style="font:16px/1.5 system-ui,sans-serif;padding:24px">
<p>Сторінку перенесено на спільний ресурс <a href="https://prescient-dream.github.io/#vs">Judex</a>.</p>
</body>
</html>
'''

if __name__ == '__main__':
    main()
