# -*- coding: utf-8 -*-
"""dmk 弹幕库构建器（在 GitHub Actions 里跑，也可本地跑）

读 dmk/targets.json，把官方弹幕抓下来写成 B站 XML：
  {"type": "iq", "name": "白月梵星", "eps": [1,2,3]}      爱奇艺，按剧名+集数
  {"type": "tx", "vid": "abcdefg1234567890"}              腾讯，按 vid
  {"type": "bl", "cid": 40382957221}                       B站，按 cid
输出目录 dmk/，文件名规则必须和源里一致：
  iq_<crc32(name)>_<ep>.xml
  tx_<vid>.xml
  bl_<cid>.xml
"""
import json
import os
import re
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import requests

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0 Safari/537.36')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dmk')
ONLY_NEW = os.environ.get('DMK_ONLY_NEW', '1') != '0'


def esc(s):
    return (str(s or '').replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def to_xml(rows, chatid):
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>dmk</chatserver>'
            '<chatid>%s</chatid><mission>0</mission><maxlimit>99999</maxlimit>'
            '<state>0</state><real_name>0</real_name><source>k-v</source>') % esc(chatid)
    body = ''.join('<d p="%.2f,1,25,16777215,0,0,0,0">%s</d>' % (float(sec), esc(txt))
                   for sec, txt in rows)
    return head + body + '</i>'


def tx_rows(vid):
    h = {'User-Agent': UA, 'Referer': 'https://v.qq.com/'}
    j = requests.get('https://dm.video.qq.com/barrage/base/' + vid, headers=h, timeout=8).json()
    segs = [v.get('segment_name') for v in (j.get('segment_index') or {}).values()]
    segs = [s for s in segs if s][:60]

    def one(sn):
        try:
            d = requests.get('https://dm.video.qq.com/barrage/segment/%s/%s' % (vid, sn),
                             headers=h, timeout=10).json()
            out = []
            for it in (d.get('barrage_list') or []):
                txt = (it.get('content') or '').strip()
                if txt:
                    out.append((float(it.get('time_offset') or 0) / 1000.0, txt))
            return out
        except Exception:
            return []
    rows = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for part in ex.map(one, segs):
            rows.extend(part)
    rows.sort(key=lambda x: x[0])
    return rows


def _norm(s):
    return re.sub(r'[^0-9a-zA-Z\u4e00-\u9fa5]', '', str(s or '')).lower()


def iq_rows(name, ep):
    h = {'User-Agent': UA, 'Referer': 'https://www.iqiyi.com/'}
    ep = max(1, int(ep or 1))
    r = requests.get('https://mesh.if.iqiyi.com/portal/lw/search/homePageV3',
                     params={'key': name, 'pageNum': 1}, headers=h, timeout=12).json()
    cands = []

    def walk(o):
        if isinstance(o, dict):
            ai = o.get('albumInfo')
            if isinstance(ai, dict) and ai.get('qipuId'):
                cands.append((str(ai.get('title') or ''), str(ai.get('qipuId'))))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(r)
    if not cands:
        return []
    key = _norm(name)
    best = None
    for t, q in cands:
        nt = _norm(t)
        score = 2 if nt == key else (1 if nt and (key in nt or nt in key) else 0)
        if best is None or score > best[0]:
            best = (score, q)
    qid = best[1]
    av = requests.get('https://pcw-api.iqiyi.com/albums/album/avlistinfo',
                      params={'aid': qid, 'page': 1, 'size': max(ep, 3)},
                      headers=h, timeout=12).json()
    dd = av.get('data') or {}
    eps = dd.get('epsodelist') or dd.get('eps') or []
    if not eps:
        return []
    tv = str(eps[min(ep, len(eps)) - 1].get('tvId') or '')
    if not tv:
        return []
    rows = []

    def one(i):
        u = 'https://cmts.iqiyi.com/bullet/%s/%s/%s_300_%d.z' % (tv[-4:-2], tv[-2:], tv, i)
        try:
            rr = requests.get(u, headers=h, timeout=10)
            if rr.status_code != 200 or not rr.content:
                return []
            raw = zlib.decompress(bytearray(rr.content), 15 + 32).decode('utf-8', 'replace')
            out = []
            for m in re.finditer(r'<content>([^<]*)</content>[\s\S]*?<showTime>([^<]*)</showTime>', raw):
                txt = m.group(1).strip()
                if txt:
                    out.append((float(m.group(2) or 0), txt))
            return out
        except Exception:
            return []
    with ThreadPoolExecutor(max_workers=5) as ex:
        for part in ex.map(one, range(5)):
            rows.extend(part)
    rows.sort(key=lambda x: x[0])
    return rows


def bl_xml(cid):
    h = {'User-Agent': UA, 'Referer': 'https://www.bilibili.com/'}
    r = requests.get('https://comment.bilibili.com/%s.xml' % cid, headers=h, timeout=12)
    t = r.text or ''
    return t if '<d p=' in t else ''


def main():
    os.makedirs(OUT, exist_ok=True)
    tg = os.path.join(OUT, 'targets.json')
    if not os.path.exists(tg):
        print('no targets.json')
        return 0
    targets = json.load(open(tg, encoding='utf-8'))
    made = 0
    for t in targets:
        typ = t.get('type')
        if typ == 'iq':
            name = t.get('name') or ''
            key = 'iq_%08x' % (zlib.crc32(name.encode('utf-8')) & 0xffffffff)
            for ep in (t.get('eps') or [1]):
                path = os.path.join(OUT, '%s_%d.xml' % (key, int(ep)))
                if ONLY_NEW and os.path.exists(path):
                    continue
                rows = iq_rows(name, ep)
                if not rows:
                    print('miss', name, ep)
                    continue
                open(path, 'w', encoding='utf-8').write(to_xml(rows, '%s#%d' % (name, ep)))
                made += 1
                print('iq', name, ep, len(rows))
                time.sleep(0.3)
        elif typ == 'tx':
            vid = str(t.get('vid') or '')
            path = os.path.join(OUT, 'tx_%s.xml' % vid)
            if ONLY_NEW and os.path.exists(path):
                continue
            rows = tx_rows(vid)
            if not rows:
                print('miss tx', vid)
                continue
            open(path, 'w', encoding='utf-8').write(to_xml(rows, vid))
            made += 1
            print('tx', vid, len(rows))
        elif typ == 'bl':
            cid = str(t.get('cid') or '')
            path = os.path.join(OUT, 'bl_%s.xml' % cid)
            if ONLY_NEW and os.path.exists(path):
                continue
            xml = bl_xml(cid)
            if not xml:
                print('miss bl', cid)
                continue
            open(path, 'w', encoding='utf-8').write(xml)
            made += 1
            print('bl', cid, len(xml))
    print('made', made)
    return 0


if __name__ == '__main__':
    sys.exit(main())
