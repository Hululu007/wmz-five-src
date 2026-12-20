#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import base64
import sys
import time
from urllib.parse import quote, unquote

import requests

sys.path.append('..')
try:
    from base.spider import Spider
except ImportError:
    class Spider(object):
        def init(self, extend=""):
            pass

_TX_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/tencent.py?v=1425&k=tqJ')
_NS = {}


def _tx():
    if _NS.get('_ok'):
        return _NS
    for _ in range(2):
        try:
            src = requests.get(_TX_URL, timeout=30).text
        except Exception:
            src = ''
        if not src:
            continue
        try:
            ns = {'__name__': 'tx_mod'}
            exec(compile(src, 'tx_mod.py', 'exec'), ns)
            _NS.update(ns)
            _NS['_ok'] = True
        except Exception:
            pass
        break
    return _NS

NAME = '双星·夸克4K'


class Spider(Spider):
    def __init__(self):
        pass

    def getName(self):
        return NAME

    def init(self, extend=""):
        pass

    def homeContent(self, filter):
        return {'class': [{'type_id': 'sx', 'type_name': NAME}]}

    def homeVideoContent(self):
        return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        return {'list': [], 'page': int(pg or 1), 'pagecount': 1, 'limit': 90, 'total': 0}

    def searchContent(self, key, quick, pg='1'):
        ns = _tx()
        out = []
        try:
            o = ns.get('_xpg_obj')()
            r = o.searchContent(key, False, '1') if o else None
            for it in ((r or {}).get('list') or [])[:30]:
                nm = it.get('vod_name') or ''
                enc = base64.urlsafe_b64encode(str(nm).encode('utf-8')).decode('ascii')
                out.append({'vod_id': enc, 'vod_name': nm, 'vod_pic': it.get('vod_pic') or '',
                            'vod_remarks': NAME})
        except Exception:
            out = []
        return {'list': out}

    def detailContent(self, array):
        ns = _tx()
        out = []
        for vid in array:
            try:
                name = base64.urlsafe_b64decode(str(vid).encode('ascii')).decode('utf-8')
            except Exception:
                continue
            frs, urs = [], []
            try:
                _o, frs, urs = ns.get('_xpg_detail')(name)
            except Exception:
                frs, urs = [], []
            idx = 0
            for i, f in enumerate(frs or []):
                if '真蓝光' in str(f) or '双星' in str(f):
                    idx = i
                    break
            segs = [x for x in str(urs[idx]).split('#') if x] if urs else []
            eps = ['第%d集$S|%s|%d|%d' % (k, quote(name, safe=''), k, idx) for k in range(1, len(segs) + 1)]
            out.append({'vod_id': vid, 'vod_name': name, 'vod_pic': '',
                        'vod_remarks': '共%d集' % len(segs) if segs else '',
                        'vod_play_from': '%s %d集' % (NAME, len(segs)) if segs else '提示',
                        'vod_play_url': '#'.join(eps) if eps else '暂无$none'})
        return {'list': out}

    def playerContent(self, flag, pid, vipFlags=None):
        ns = _tx()
        s = str(pid or '')
        if s.startswith('S|'):
            try:
                _p, name, ep, idx = s.split('|', 3)
                r = ns.get('_xpg_play')(unquote(name), int(ep), int(idx))
                if r and str(r.get('url') or '').startswith('http'):
                    r.setdefault('parse', 0)
                    return r
            except Exception:
                pass
        return {'parse': 1, 'url': '', 'header': {}}
# ---- 弹幕模块（官方+聚合，独立源通用版） BEGIN ----
import os, tempfile, threading, time, json, re, zlib
import urllib.request, urllib.parse, concurrent.futures
_DM_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)'
_DM_UW = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
          ' (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
_DM_MAP = {}
_DM_DIR = os.path.join(tempfile.gettempdir(), 'xmb_dmu')
_DM_MAP_FILE = os.path.join(_DM_DIR, 'map.json')
_DM_SRV = None
_DM_PORT = 0
_DM_LK = threading.local()


def _dm_lock():
    g = getattr(_DM_LK, 'l', None)
    if g is None:
        g = threading.Lock()
        _DM_LK.l = g
    return g


def _dm_get(u, t=12, ref='https://v.qq.com/'):
    req = urllib.request.Request(u, headers={'User-Agent': _DM_UA, 'Referer': ref})
    return urllib.request.urlopen(req, timeout=t).read()


def _dm_norm(s):
    t = str(s or '')
    t = t.replace('（', '(').replace('）', ')').replace('：', ':').replace('，', ',')
    return re.sub(r'[\s·:：\-—_、,，.。!！?？《》<>\[\]()（）]', '', t).lower()


def _dm_clean(s):
    t = _dm_norm(s)
    t = re.sub(r'第[一二三四五六七八九十\d]+[季部]', '', t)
    for w in ('4k', '蓝光', '高清', '超清', 'hd', '合集', '全集', '聚合', '普通话', '国语', '粤语', 'tv版', '完整版', '未删减'):
        t = t.replace(w, '')
    return t


def _dm_map_load():
    try:
        d = json.loads(open(_DM_MAP_FILE, encoding='utf-8').read())
        for k, v in (d or {}).items():
            if isinstance(v, list) and len(v) == 2:
                _DM_MAP[k] = (str(v[0]), int(v[1]))
    except Exception:
        pass


def _dm_map_save():
    try:
        if not os.path.isdir(_DM_DIR):
            os.makedirs(_DM_DIR, exist_ok=True)
        d = {'%s' % k: [v[0], v[1]] for k, v in list(_DM_MAP.items())[-40000:]}
        open(_DM_MAP_FILE, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))
    except Exception:
        pass


def _dm_dirmk():
    try:
        if not os.path.isdir(_DM_DIR):
            os.makedirs(_DM_DIR, exist_ok=True)
    except Exception:
        pass


def _jc_load(fn, ttl=6 * 3600):
    try:
        p_ = os.path.join(_DM_DIR, fn)
        if os.path.exists(p_) and time.time() - os.path.getmtime(p_) < ttl:
            return json.loads(open(p_, encoding='utf-8').read())
    except Exception:
        pass
    return None


def _jc_save(fn, obj):
    try:
        _dm_dirmk()
        open(os.path.join(_DM_DIR, fn), 'w', encoding='utf-8').write(
            json.dumps(obj, ensure_ascii=False))
    except Exception:
        pass


def _dm_note_detail(r):
    """详情阶段记录 播放id -> (剧名, 集号)，供播放阶段反查。"""
    try:
        for it in (r.get('list') or []):
            name = re.sub(r'\s+', '', str(it.get('vod_name') or ''))
            pu = str(it.get('vod_play_url') or '')
            if not name or not pu:
                continue
            for grp in pu.split('$$$'):
                for i, seg in enumerate([x for x in grp.split('#') if x], 1):
                    sid = str(seg.split('$', 1)[-1])
                    if sid and len(sid) < 4000:
                        _DM_MAP[sid] = (name, i)
        _dm_map_save()
    except Exception:
        pass


def _dm_lookup(play_id):
    pid = str(play_id or '')
    v = _DM_MAP.get(pid)
    if v:
        return v
    if '$' in pid:
        v = _DM_MAP.get(pid.split('$', 1)[-1])
        if v:
            return v
    return ('', 0)


# ---------- dm3 聚合 ----------
_DM3_BASE = 'https://dm.66608880.xyz/87654321'
_DM3_C = {}


def _dm3_get(path, timeout=10, retries=2):
    for i in range(max(1, retries)):
        try:
            req = urllib.request.Request(_DM3_BASE + path, headers={'User-Agent': 'okhttp/3.12.0'})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception:
            time.sleep(0.6)
    return b''


def _dm3_search(name):
    key = _dm_norm(name)
    if not key:
        return {}
    hit = _DM3_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    raw = _dm3_get('/api/v2/search/episodes?anime=' + urllib.parse.quote(str(name)))
    m = {}
    try:
        an = (json.loads(raw.decode('utf-8', 'replace')).get('animes') or []) if raw else []
    except Exception:
        an = []
    n, c = _dm_norm(name), _dm_clean(name)
    best, bs = None, 0
    for a in an:
        tn = _dm_norm(re.split(r'[（(\[【]', str(a.get('animeTitle') or ''))[0])
        sc = 3 if tn == n else (2 if (c and _dm_clean(tn) == c) else 0)
        if sc > bs:
            best, bs = a, sc
    if best and bs:
        for e in (best.get('episodes') or []):
            mm = re.search(r'第\s*(\d+)\s*集', str(e.get('episodeTitle') or '')) or re.search(r'(\d+)', str(e.get('episodeTitle') or ''))
            if mm and e.get('episodeId'):
                m.setdefault(int(mm.group(1)), str(e.get('episodeId')))
    _DM3_C[key] = (time.time(), m)
    return m


def _dm3_xml(name, ep):
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if ep < 1:
        return b''
    eid = _dm3_search(name).get(ep)
    if not eid:
        return b''
    p = os.path.join(_DM_DIR, 'd3_%s.xml' % eid)
    try:
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass
    d = _dm3_get('/api/v2/comment/%s?withRelated=true&format=xml' % eid, timeout=25)
    if len(d) > 200:
        try:
            if not os.path.isdir(_DM_DIR):
                os.makedirs(_DM_DIR, exist_ok=True)
            open(p, 'wb').write(d)
        except Exception:
            pass
    return d if len(d) > 60 else b''


# ---------- 爱奇艺官方 ----------
_IQ_C = {}


def _iq_album(name):
    key = _dm_norm(name)
    hit = _IQ_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    db = _jc_load('iq_aid.json') or {}
    if db.get(key):
        _IQ_C[key] = (time.time(), db[key])
        return db[key]
    aid, best = '', None
    try:
        u = ('https://search.video.iqiyi.com/o?if=html5&key=%s&pageNum=1&pageSize=12'
             % urllib.parse.quote(re.sub(r'\s+', '', str(name))))
        d = json.loads(_dm_get(u, 15, 'https://www.iqiyi.com/').decode('utf-8', 'replace'))
        for x in ((d.get('data') or {}).get('docinfos') or []):
            a = x.get('albumDocInfo') or {}
            t = str(a.get('albumTitle') or '')
            if _dm_norm(t) == key:
                aid = a.get('albumId')
                break
            if best is None and key and key in _dm_norm(t):
                best = a.get('albumId')
        if not aid and best:
            aid = best
    except Exception:
        pass
    if aid:
        db = _jc_load('iq_aid.json') or {}
        db[key] = aid
        _jc_save('iq_aid.json', db)
    _IQ_C[key] = (time.time(), aid)
    return aid


def _iq_eps(aid):
    cached = _jc_load('iq_eps_%s.json' % aid)
    if cached:
        return {int(k): v for k, v in cached.items()}
    out = {}
    for p in range(1, 4):
        try:
            u = 'https://pcw-api.iqiyi.com/albums/album/avlistinfo?aid=%s&page=%d&size=50' % (aid, p)
            d = json.loads(_dm_get(u, 15, 'https://www.iqiyi.com/').decode('utf-8', 'replace'))
        except Exception:
            break
        lst = (d.get('data') or {}).get('epsodelist') or []
        if not lst:
            break
        for e in lst:
            n = e.get('itemNumber') or e.get('order')
            m = re.search(r'第\s*(\d+)\s*集', str(e.get('name') or ''))
            if m:
                n = m.group(1)
            try:
                n = int(n or 0)
            except Exception:
                n = 0
            if n and e.get('tvId') and n not in out:
                out[n] = str(e.get('tvId'))
    if out:
        _jc_save('iq_eps_%s.json' % aid, {str(k): v for k, v in out.items()})
    return out


def _iq_xml(name, ep):
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if ep < 1:
        return b''
    aid = _iq_album(name)
    if not aid:
        return b''
    tv = _iq_eps(aid).get(ep)
    if not tv:
        return b''
    p = os.path.join(_DM_DIR, 'iq_%s.xml' % tv)
    try:
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass

    def _seg(n):
        s_ = str(tv)
        u = 'https://cmts.iqiyi.com/bullet/%s/%s/%s_300_%d.z' % (s_[-4:-2], s_[-2:], s_, n)
        try:
            raw = _dm_get(u, 12, 'https://www.iqiyi.com/')
            try:
                return zlib.decompress(raw).decode('utf-8', 'replace')
            except Exception:
                import gzip as _gz
                return _gz.decompress(raw).decode('utf-8', 'replace')
        except Exception:
            return ''

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        txts = list(ex.map(_seg, range(1, 17)))
    items = []
    for txt in txts:
        if not txt:
            continue
        for blk in re.findall(r'<bulletInfo>(.*?)</bulletInfo>', txt, re.S):
            c = re.search(r'<content>(.*?)</content>', blk, re.S)
            t = re.search(r'<showTime>(\d+)</showTime>', blk)
            col = re.search(r'<color>([0-9a-fA-F]{6})</color>', blk)
            if not (c and t):
                continue
            body = c.group(1).replace('<![CDATA[', '').replace(']]>', '').strip()
            if not body:
                continue
            try:
                ms = int(t.group(1))
            except Exception:
                ms = 0
            items.append((ms / 1000.0 if ms > 10000 else float(ms), body,
                          int(col.group(1), 16) if col else 16777215))
    items.sort()
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com</chatserver>'
            '<chatid>iq%s</chatid><mission>0</mission><maxlimit>99999</maxlimit>' % tv)
    body = ''.join('<d p="%.2f,1,25,%d,0,0,0,0">%s</d>'
                   % (t, c, x.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
                   for t, x, c in items)
    data = (head + body + '</i>').encode('utf-8')
    if len(data) > 200:
        try:
            if not os.path.isdir(_DM_DIR):
                os.makedirs(_DM_DIR, exist_ok=True)
            open(p, 'wb').write(data)
        except Exception:
            pass
    return data


# ---------- 优酷官方 ----------
_YK_OP = None
_YK_C = {}
_YK_TK = {'v': '', 't': 0}
_YK_APP = '24679788'
_YK_URL = 'https://acs.youku.com/h5/mopen.youku.danmu.list/1.0/'


def _yk_opener():
    global _YK_OP
    if _YK_OP is None:
        import http.cookiejar as _cj
        jr = _cj.CookieJar()
        _YK_OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jr))
        _YK_OP._dm_jar = jr
    return _YK_OP


def _yk_token():
    for c in _yk_opener()._dm_jar:
        if c.name == '_m_h5_tk':
            return str(c.value).split('_')[0]
    return ''


def _yk_call(obj):
    import hashlib
    data = json.dumps(obj, separators=(',', ':'))
    t = str(int(time.time() * 1000))
    token = _yk_token()
    body = 'data=' + urllib.parse.quote(data)
    sign = hashlib.md5(('%s&%s&%s&%s' % (token, t, _YK_APP, data)).encode()).hexdigest()
    q = ('jsv=2.5.1&appKey=%s&t=%s&sign=%s&api=mopen.youku.danmu.list&v=1.0'
         '&type=originaljson&dataType=json' % (_YK_APP, t, sign))
    req = urllib.request.Request(_YK_URL + '?' + q, data=body.encode(), headers={
        'User-Agent': _DM_UA, 'Referer': 'https://v.youku.com/',
        'Content-Type': 'application/x-www-form-urlencoded'}, method='POST')
    return json.loads(_yk_opener().open(req, timeout=15).read().decode('utf-8', 'replace'))


def _dm_name_variants(name):
    """剧名变体：原名、去标点、按 ·:：- 分段取后段（优酷搜索对含·的长名会风控）"""
    raw = re.sub(r'\s+', '', str(name or ''))
    out = [raw]
    for sep in ('·', ':', '：', '—', '-', '－'):
        if sep in raw:
            tail = raw.split(sep)[-1].strip()
            if len(tail) >= 2:
                out.append(tail)
            head = raw.split(sep)[0].strip()
            if len(head) >= 2:
                out.append(head)
    cl = _dm_clean(raw)
    if cl and cl not in out:
        out.append(cl)
    seen, res = set(), []
    for x in out:
        if x and x not in seen:
            seen.add(x)
            res.append(x)
    return res[:2]


def _yk_search_html(kw):
    op = _yk_opener()
    if not getattr(op, '_dm_warm', False):
        try:
            op.open(urllib.request.Request(
                'https://www.youku.com/',
                headers={'User-Agent': _DM_UW, 'Referer': 'https://www.youku.com/'}), timeout=10).read()
        except Exception:
            pass
        op._dm_warm = True
    u = 'https://so.youku.com/search_video/q_' + urllib.parse.quote(kw)
    try:
        r = urllib.request.Request(u, headers={
            'User-Agent': _DM_UW, 'Referer': 'https://www.youku.com/',
            'Accept-Language': 'zh-CN,zh;q=0.9'})
        h = op.open(r, timeout=8).read().decode('utf-8', 'replace')
    except Exception:
        return ''
    if len(h) < 3000 or 'punish' in h:
        return ''
    return h


def _yk_find(name):
    key = _dm_norm(name)
    hit = _YK_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    db = _jc_load('yk_map.json') or {}
    if key in db and db[key]:
        out = {int(k): v for k, v in db[key].items()}
        _YK_C[key] = (time.time(), out)
        return out
    # 一、先用公开聚合索引定位优酷剧集ID（国内直连，不受优酷网页风控影响）
    for _cand in _dm_name_variants(name):
      try:
        raw = _dm3_get('/api/v2/search/episodes?anime=' + urllib.parse.quote(_cand))
        if raw:
            dd = json.loads(raw.decode('utf-8', 'replace'))
            best, bs = None, 0
            for a in (dd.get('animes') or []):
                eps = a.get('episodes') or []
                if not any('youku' in str(e.get('url') or '').lower() for e in eps):
                    continue
                tn = _dm_norm(re.split(r'[（(\[【]', str(a.get('animeTitle') or ''))[0])
                sc = 3 if tn == key else (2 if (key and _dm_clean(tn) == _dm_clean(name)) else 0)
                if sc == 0 and key and tn and (key in tn or tn in key):
                    sc = 1
                if sc > bs:
                    best, bs = a, sc
            if best and bs >= 2:
                got = {}
                for e in (best.get('episodes') or []):
                    u = str(e.get('url') or '')
                    mm = re.search(r'[?&]vid=([A-Za-z0-9=]+)', u) or re.search(r'/id_([A-Za-z0-9=]+)\.html', u)
                    if not mm:
                        continue
                    ttl = str(e.get('episodeTitle') or '')
                    em = re.search(r'第\s*(\d+)\s*集', ttl) or re.search(r'(\d+)', ttl)
                    if em:
                        got.setdefault(int(em.group(1)), mm.group(1))
                if got:
                    db[key] = {str(k): v for k, v in got.items()}
                    _jc_save('yk_map.json', db)
                    _YK_C[key] = (time.time(), got)
                    return got
      except Exception:
        pass
    # 二、兜底：优酷站内搜索
    out = {}
    t_end = time.time() + 3.0
    for kw in _dm_name_variants(name):
        if time.time() > t_end:
            break
        h = _yk_search_html(kw)
        if not h:
            break
        for m in re.finditer(r'"displayName":"(\d+)","chapterName":"[^"]*","videoId":"([^"]+)"', h):
            out.setdefault(int(m.group(1)), m.group(2))
        if not out:
            for m in re.finditer(r'"videoId":"([^"]+)"[^{}]{0,400}?"title":"([^"]+)"', h):
                mm = re.search(r'(\d{1,4})\s*$', m.group(2))
                if mm:
                    out.setdefault(int(mm.group(1)), m.group(1))
        if out:
            break
    if out:
        db = _jc_load('yk_map.json') or {}
        db[key] = {str(k): v for k, v in out.items()}
        _jc_save('yk_map.json', db)
    _YK_C[key] = (time.time(), out)
    return out


def _yk_para(base, mat):
    try:
        r = _yk_call(dict(base, mat=mat))
    except Exception:
        return []
    inner = (r.get('data') or {}).get('result')
    if not inner:
        return []
    try:
        arr = ((json.loads(inner).get('data') or {}).get('result')) or []
    except Exception:
        return []
    return [(int(x.get('playat') or 0) / 1000.0, str(x.get('content') or '').strip()) for x in arr]


def _yk_xml(name, ep):
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if ep < 1:
        return b''
    vid = _yk_find(name).get(ep)
    if not vid:
        return b''
    p = os.path.join(_DM_DIR, 'yk_%s.xml' % vid)
    try:
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass
    base = {'vid': vid, 'type': 1, 'guid': 'xmb%d' % (int(time.time()) % 100000),
            'pid': 0, 'sver': '3.1.0', 'ctime': 0, 'mcount': 1}
    try:
        _yk_call(dict(base, mat=0))
    except Exception:
        pass
    items = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        for part in ex.map(lambda mt: _yk_para(base, mt), range(0, 61)):
            if part:
                items.extend(part)
    items = [x for x in items if x[1]]
    items.sort()
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com</chatserver>'
            '<chatid>yk%s</chatid><mission>0</mission><maxlimit>99999</maxlimit>' % vid)
    body = ''.join('<d p="%.2f,1,25,16777215,0,0,0,0">%s</d>'
                   % (t, x.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
                   for t, x in items)
    data = (head + body + '</i>').encode('utf-8')
    if len(data) > 200:
        try:
            if not os.path.isdir(_DM_DIR):
                os.makedirs(_DM_DIR, exist_ok=True)
            open(p, 'wb').write(data)
        except Exception:
            pass
    return data


# ---------- 取数 + 本地服务 ----------
_DM_INF = {}
_DM_ILK = threading.Lock()


def _dm_prefetch(name, ep):
    """后台预取：一开播就拉，壳子来取时通常已就绪"""
    try:
        key = (re.sub(r'\s+', '', str(name)), max(1, int(ep or 1)))
    except Exception:
        return
    if not key[0]:
        return
    with _DM_ILK:
        if key in _DM_INF:
            return
        ev = threading.Event()
        _DM_INF[key] = [ev, None]

    def run():
        try:
            d = _dm_fetch(key[0], key[1])
        except Exception:
            d = b''
        _DM_INF[key] = [ev, d]
        ev.set()

    try:
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        pass


def _dm_wait(name, ep, timeout=12):
    key = (re.sub(r'\s+', '', str(name)), max(1, int(ep or 1)))
    _dm_prefetch(*key)
    ent = _DM_INF.get(key)
    if ent:
        ent[0].wait(timeout)
        if ent[1]:
            return ent[1]
        if ent[0].is_set():
            return b''
    try:
        return _dm_fetch(*key)
    except Exception:
        return b''


def _dm_fetch(name, ep):
    """只取优酷官方弹幕"""
    try:
        d = _yk_xml(name, ep)
    except Exception:
        d = b''
    return d if d and len(d) > 400 else b''


_DM_INF = {}
_DM_ILK = threading.Lock()


def _dm_prefetch(name, ep):
    """后台预取：一开播就拉，壳子来取时通常已就绪"""
    try:
        key = (re.sub(r'\s+', '', str(name)), max(1, int(ep or 1)))
    except Exception:
        return
    if not key[0]:
        return
    with _DM_ILK:
        if key in _DM_INF:
            return
        ev = threading.Event()
        _DM_INF[key] = [ev, None]

    def run():
        try:
            d = _dm_fetch(key[0], key[1])
        except Exception:
            d = b''
        _DM_INF[key] = [ev, d]
        ev.set()

    try:
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        pass


def _dm_wait(name, ep, timeout=40):
    key = (re.sub(r'\s+', '', str(name)), max(1, int(ep or 1)))
    _dm_prefetch(*key)
    ent = _DM_INF.get(key)
    if ent:
        ent[0].wait(timeout)
        if ent[1]:
            return ent[1]
    try:
        return _dm_fetch(*key)
    except Exception:
        return b''


def _dm_fetch(name, ep):
    """优酷官方优先（最快命中率最高），其次爱奇艺官方，最后聚合兜底"""
    for fn in (_yk_xml, _iq_xml, _dm3_xml):
        try:
            d = fn(name, ep)
        except Exception:
            d = b''
        if d and len(d) > 400:
            return d
    return b''


def _dm_url(name, ep):
    try:
        _dm_prefetch(name, ep)
        port = _dm_serve()
        if not port:
            return ''
        return 'http://127.0.0.1:%d/dm?n=%s&ep=%d' % (
            port, urllib.parse.quote(re.sub(r'\s+', '', str(name))), max(1, int(ep or 1)))
    except Exception:
        return ''


def _dm_serve():
    global _DM_SRV, _DM_PORT
    if _DM_SRV is not None:
        return _DM_PORT
    try:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import urllib.parse as _up

        class _DH(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_GET(self):
                try:
                    q = _up.parse_qs(_up.urlparse(self.path).query)
                    nm = _up.unquote((q.get('n') or q.get('name') or q.get('title') or [''])[0])
                    _epr = (q.get('ep') or q.get('episode') or q.get('epi') or ['1'])[0]
                    _mm = re.search(r'(\d+)', str(_epr))
                    ep = int(_mm.group(1)) if _mm else 1
                    try:
                        data = _dm_wait(nm, ep, 40) or b''
                    except Exception:
                        data = b''
                    if len(data) < 60:
                        data = b'<?xml version="1.0" encoding="UTF-8"?><i></i>'
                    try:
                        import gzip as _gz
                        g = 'gzip' in (self.headers.get('Accept-Encoding') or '').lower()
                        if g:
                            data = _gz.compress(data, 6)
                    except Exception:
                        g = False
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/xml; charset=utf-8')
                    if g:
                        self.send_header('Content-Encoding', 'gzip')
                    self.send_header('Content-Length', str(len(data)))
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.end_headers()
                    self.wfile.write(data)
                except Exception:
                    pass

            def do_HEAD(self):
                self.send_response(200)
                self.send_header('Content-Type', 'application/xml; charset=utf-8')
                self.send_header('Content-Length', '0')
                self.end_headers()

        srv = None
        for _p in (9800, 0):
            try:
                srv = ThreadingHTTPServer(('127.0.0.1', _p), _DH)
                break
            except Exception:
                srv = None
        if srv is None:
            return 0
        srv.daemon_threads = True
        _DM_PORT = int(srv.server_address[1])
        _DM_SRV = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return _DM_PORT
    except Exception:
        return 0


def _dm_attach(res):
    """给播放结果挂弹幕（不改动原有返回字段）。"""
    try:
        if not isinstance(res, dict):
            return res
        nm, ep = ('', 0)
        pid = res.get('_dm_pid')
        if pid:
            nm, ep = _dm_lookup(pid)
            res.pop('_dm_pid', None)
        if not nm or not ep:
            return res
        u = _dm_url(nm, ep)
        if u:
            res['danmaku'] = [{'name': '弹幕', 'url': u}]
            res['danmu'] = u
            res['danmaku_url'] = u
    except Exception:
        pass
    return res
# ---- 弹幕模块 END ----


# ---- 弹幕挂载（monkey-patch，不改原逻辑） ----
try:
    _DM_OD = Spider.detailContent

    def _dm_detailContent(self, *a, **kw):
        r = _DM_OD(self, *a, **kw)
        try:
            _dm_note_detail(r)
            for it in (r.get('list') or [])[:1]:
                nm = re.sub(r'\s+', '', str(it.get('vod_name') or ''))
                pu = str(it.get('vod_play_url') or '')
                segs = [x for x in pu.split('$$$')[0].split('#') if x]
                if nm and segs:
                    _dm_prefetch(nm, 1)
                    if len(segs) > 1:
                        _dm_prefetch(nm, len(segs))
        except Exception:
            pass
        return r

    Spider.detailContent = _dm_detailContent
except Exception:
    pass

try:
    _DM_OP = Spider.playerContent

    def _dm_playerContent(self, flag, pid, *a, **kw):
        try:
            if not _DM_MAP:
                _dm_map_load()
            nm, ep = _dm_lookup(pid)
        except Exception:
            nm, ep = ('', 0)
        r = _DM_OP(self, flag, pid, *a, **kw)
        try:
            if nm and ep and isinstance(r, dict):
                u = _dm_url(nm, ep)
                if u:
                    r['danmaku'] = [{'name': '优酷弹幕', 'url': u}]
                    r['danmu'] = u
                    r['danmaku_url'] = u
        except Exception:
            pass
        return r

    Spider.playerContent = _dm_playerContent
except Exception:
    pass
