# -*- coding: utf-8 -*-
"""dmk 弹幕库构建器（在 GitHub Actions 里跑，也可本地跑）

读 dmk/targets.json，把官方弹幕抓下来写成 B站 XML：
  {"type": "iq", "name": "白月梵星", "eps": [1,2,3]}      爱奇艺，按剧名+集数
  {"type": "tx", "vid": "abcdefg1234567890"}              腾讯，按 vid
  {"type": "bl", "cid": 40382957221}                       B站，按 cid
  {"type": "dm3", "name": "凡人修仙传", "tag": "youku", "eps": [1,2,3]}
      第三方弹幕库镜像，文件名 dm3_<tag>_<crc32(name)>_<集>.xml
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


def _providers():
    p = os.path.join(OUT, 'providers.json')
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return {}


def _dm3_cfg():
    c = dict(_providers().get('dm3') or {})
    if not c.get('base'):
        return None
    c['base'] = c['base'].rstrip('/')
    c['_bases'] = [c['base']] + [str(x.get('base') or '').rstrip('/')
                                 for x in (c.get('fallbacks') or [])
                                 if x.get('base')]
    return c


def _dm3_get(cfg, path):
    """按 base → fallbacks 依次试，前一个 5xx/连不上就换下一个。"""
    tk = cfg.get('token') or ''
    params = {}
    last = None
    for b in (cfg.get('_bases') or [cfg['base']]):
        h = {'User-Agent': cfg.get('ua') or UA, 'Referer': b + '/'}
        if tk:
            if cfg.get('token_header'):
                h[cfg['token_header']] = tk
            else:
                params['token'] = tk
        try:
            r = requests.get(b + path, params=params, headers=h,
                             timeout=cfg.get('timeout') or 20, verify=False)
            last = r
            if r.status_code < 500:
                return r
        except Exception:
            continue
    return last


def _num(s):
    m = re.search(r'\d+', str(s or ''))
    return int(m.group()) if m else 0


def dm3_episode(cfg, name, ep, tag=''):
    """在第三方库里查 剧名+集数 对应的 episodeId"""
    path = (cfg.get('episodes') or '/api/v2/search/episodes?anime={name}')
    try:
        r = _dm3_get(cfg, path.format(name=requests.utils.quote(name), ep=ep))
        if r.status_code != 200:
            return ''
        js = r.json()
    except Exception:
        return ''
    cands = []

    def walk(o):
        if isinstance(o, dict):
            eid = o.get('episodeId') or o.get('episode_id') or o.get('id')
            if eid:
                tt = str(o.get('episodeTitle') or o.get('name') or o.get('title') or '')
                m = re.search(r'【([^】]+)】|\[([^\]]+)\]', tt)
                tg = (m.group(1) or m.group(2) or '').strip().lower() if m else ''
                no = _num(o.get('episodeNo') or o.get('ep') or o.get('name') or o.get('title'))
                cands.append((no, str(eid), tg, tt))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(js)
    tag = str(tag or '').strip().lower()
    picked = [c for c in cands if not tag or tag in (c[2] or '') or tag in (c[3] or '').lower()]
    if tag and not picked:
        return ''
    for no, eid, tg, tt in picked:
        if no == int(ep):
            return eid
    if len(picked) >= int(ep):
        return picked[int(ep) - 1][1]
    return picked[0][1] if picked else ''


def dm3_xml(name, ep, tag=''):
    """第三方库：拿到的 XML 原样入库，命名仍是 iq_<crc>_<ep>.xml，壳那边无感"""
    cfg = _dm3_cfg()
    if not cfg:
        return ''
    eid = dm3_episode(cfg, name, ep, tag)
    if not eid:
        return ''
    path = (cfg.get('comment') or '/api/v2/comment/{eid}?withRelated=true&format=xml')
    try:
        r = _dm3_get(cfg, path.format(eid=requests.utils.quote(eid)))
        if r.status_code != 200:
            return ''
        t = r.text or ''
        if '<d p=' in t:
            return t
        js = r.json()
    except Exception:
        return ''
    items = []

    def walk(o):
        if isinstance(o, dict):
            if ('p' in o or 'time' in o or 'stime' in o) and ('m' in o or 'text' in o or 'content' in o):
                items.append(o)
            else:
                for v in o.values():
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(js)
    rows = []
    for it in items:
        try:
            t0 = float(str(it.get('p') or it.get('time') or it.get('stime') or 0).split(',')[0])
        except Exception:
            t0 = 0.0
        txt = it.get('m') or it.get('text') or it.get('content') or ''
        if txt:
            rows.append((t0, str(txt)))
    rows.sort(key=lambda x: x[0])
    return to_xml(rows, '%s#%d' % (name, ep)) if rows else ''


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
                use3 = (t.get('src') == 'dm3')
                xml3 = dm3_xml(name, ep, t.get('tag') or '') if use3 else ''
                if xml3:
                    open(path, 'w', encoding='utf-8').write(xml3)
                    made += 1
                    print('iq', name, ep, 'via dm3(force)', len(xml3))
                    continue
                rows = iq_rows(name, ep)
                if not rows:
                    xml = dm3_xml(name, ep, t.get('tag') or '')
                    if xml:
                        open(path, 'w', encoding='utf-8').write(xml)
                        made += 1
                        print('iq', name, ep, 'via dm3', len(xml))
                        continue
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
        elif typ == 'dm3':
            name = t.get('title') or t.get('name') or ''
            tag = (t.get('tag') or 'x').lower()
            key = 'dm3_%s_%08x' % (tag, zlib.crc32(name.encode('utf-8')) & 0xffffffff)
            for ep in (t.get('eps') or [1]):
                path = os.path.join(OUT, '%s_%d.xml' % (key, int(ep)))
                if ONLY_NEW and os.path.exists(path):
                    continue
                xml = dm3_xml(name, ep, t.get('tag') or '')
                if not xml:
                    print('miss dm3', name, ep)
                    continue
                open(path, 'w', encoding='utf-8').write(xml)
                made += 1
                print('dm3', name, ep, len(xml))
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
