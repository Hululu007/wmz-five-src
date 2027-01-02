# -*- coding: utf-8 -*-
"""剧透社全站列表镜像抓取 -> mirror3/jts_index.json"""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jts_fetch import get

CATS = [('ju', '国剧'), ('zy', '综艺'), ('dj', '网剧·短剧'), ('mv', '电影'),
        ('rh', '韩日剧'), ('ym', '英美剧'), ('wj', '外剧'), ('dm', '动漫'), ('qt', '其他')]
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'mirror3', 'jts_index.json')


def parse_list(html):
    out = []
    for m in re.finditer(r'<li class="item">(.*?)</li>', html, re.S):
        blk = m.group(1)
        a = re.search(r'<a href="(/[a-z]{2}/\d+\.html)"[^>]*>(.*?)</a>', blk, re.S)
        if not a:
            continue
        name = re.sub(r'<[^>]+>', '', a.group(2)).strip()
        t = re.search(r'time">([\d]{4}-[\d]{2}-[\d]{2})', blk)
        out.append({'id': a.group(1).strip('/').replace('.html', ''), 'name': name,
                    'time': t.group(1) if t else ''})
    return out


def total_pages(html):
    m = re.search(r'当前页/总页数">\s*\d+\s*/\s*(\d+)', html)
    return int(m.group(1)) if m else 1


def main():
    probe = '--probe' in sys.argv
    old = {}
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT, encoding='utf-8'))
        except Exception:
            old = {}
    items = {x['id']: x for x in old.get('items', [])}
    meta = old.get('cats', {})
    stats = {}
    for cid, cname in CATS:
        h = get('/%s/' % cid)
        if not h:
            print('FAIL first', cid, flush=True)
            stats[cid] = 0
            continue
        tp = total_pages(h)
        got = 0
        for p in range(1, (3 if probe else tp + 1)):
            hp = h if p == 1 else get('/%s_%d/' % (cid, p))
            if not hp:
                print('  miss %s p%d' % (cid, p), flush=True)
                continue
            for it in parse_list(hp):
                it['cat'] = cname
                items[it['id']] = it
                got += 1
            time.sleep(0.6)
        meta[cid] = {'name': cname, 'pages': tp}
        stats[cid] = got
        print('cat %s total_pages %d got %d' % (cid, tp, got), flush=True)
    data = {'gen': time.strftime('%Y-%m-%d %H:%M:%S'), 'cats': meta,
            'items': sorted(items.values(), key=lambda x: (x.get('time') or '', x['id']), reverse=True)}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(data, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('TOTAL items', len(data['items']), 'stats', stats, flush=True)


if __name__ == '__main__':
    main()
