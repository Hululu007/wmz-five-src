# -*- coding: utf-8 -*-
"""芒果TV 片单源：列表走官方 pianku 接口，线路/播放全部走小蜜蜂。"""

import re
import json
import urllib.request
import urllib.parse
import time

UA = ('Mozilla/5.0 (Linux; Android 12; Pixel 5) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')
CH = [('2', '电视剧'), ('3', '电影'), ('1', '综艺'),
      ('50', '动漫'), ('51', '纪录片'), ('10', '少儿')]


# ==================== 小蜜蜂线路桥 ====================
_XMF_HOST = 'https://www.xmfyy.com'
_XMFUA = ('Mozilla/5.0 (Linux; Android 12; Pixel 5) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')
_XMF_LINES = ['全网·蓝光4K【推荐】', '小酷·4K', '河豚·蓝光4K', '橘汁·自建4K', '觅盘·夸克4K']
_XV = {}


def _xmf_get(u, ref=None):
    r = urllib.request.Request(u, headers={
        'User-Agent': _XMFUA,
        'Referer': ref or (_XMF_HOST + '/'),
        'Accept-Encoding': 'identity'})
    return urllib.request.urlopen(r, timeout=10).read().decode('utf-8', 'ignore')


def _xmf_vid(nm):
    if not nm:
        return ''
    if nm in _XV:
        return _XV[nm]
    vid = ''
    try:
        h = _xmf_get('%s/search?keyword=%s&sort=hits&page=1'
                     % (_XMF_HOST, urllib.parse.quote(nm)))
        m = re.search(r'href="/detail/(\d+)\.html"', h)
        if m:
            vid = m.group(1)
    except Exception:
        vid = ''
    _XV[nm] = vid
    return vid


_YT_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/ytpro.py')
_YT_OBJ = {'o': None}
_YT_D = {}


def _yt_obj():
    if _YT_OBJ['o'] is not None:
        return _YT_OBJ['o'] or None
    _YT_OBJ['o'] = False
    try:
        src = _xmf_get(_YT_URL)
        ns = {'__name__': 'yt_emb'}
        exec(compile(src, 'yt_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _YT_OBJ['o'] = o
        return o
    except Exception:
        return None


def _yt_lines(name):
    if name in _YT_D:
        return _YT_D[name]
    yt = _yt_obj()
    if not yt or not name:
        return None
    try:
        r = yt.searchContent(name, False, '1') or {}
        cands = r.get('list') or []

        def _k(t):
            t = re.sub(r'[（(].*?[）)]', '', str(t or ''))
            t = re.sub(r'第[一二三四五六七八九十\d]+[季部篇]', '', t)
            return re.sub(r'[\s·\-—:：]', '', t).lower()

        key = _k(name)
        best = None
        for it in cands[:10]:
            if _k(it.get('vod_name')) == key:
                best = it
                break
        if best is None and key:
            for it in cands[:10]:
                a = _k(it.get('vod_name'))
                if a and (key in a or a in key):
                    best = it
                    break
        if best is None and cands:
            best = cands[0]
        if not best:
            return None
        d = (yt.detailContent([best.get('vod_id')]) or {}).get('list') or [{}]
        v = d[0]
        froms = (v.get('vod_play_from') or '').split('$$$')
        urls = (v.get('vod_play_url') or '').split('$$$')
        out = [(f, u) for f, u in zip(froms, urls)
               if f and u and '1080' not in str(f)]
        if out:
            _YT_D[name] = out
        return out or None
    except Exception:
        return None


def _yt_play(name, ep, li, want=''):
    lines = _yt_lines(name)
    if not lines:
        return None
    pick = None
    if want:
        for f, u in lines:
            if want in str(f):
                pick = (f, u)
                break
    if pick is None:
        try:
            pick = lines[(int(li) - 1) % len(lines)]
        except Exception:
            pick = lines[0]
    f, u = pick
    segs = [s for s in str(u).split('#') if s]
    if not segs:
        return None
    _epi = int(ep)
    if _epi < 1 or _epi > len(segs):
        return None
    k = _epi - 1
    seg = segs[k].split('$', 1)[-1]
    yt = _yt_obj()
    if not yt:
        return None
    try:
        r = yt.playerContent(f, seg, None) or {}
        if str(r.get('url') or '').startswith('http'):
            r.setdefault('parse', 0)
            r.setdefault('jx', 0)
            return r
    except Exception:
        pass
    return None


_MINO_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
             'gaijinxiang/wmz-five-src/main/src/mino_lib.py')
_MINO_OBJ = {'o': None}
_MINO_D = {}


def _mino_obj():
    if _MINO_OBJ['o'] is not None:
        return _MINO_OBJ['o'] or None
    _MINO_OBJ['o'] = False
    try:
        src = _xmf_get(_MINO_URL)
        ns = {'__name__': 'mino_emb'}
        exec(compile(src, 'mino_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _MINO_OBJ['o'] = o
        return o
    except Exception:
        return None


def _mino_lines(name):
    if name in _MINO_D:
        return _MINO_D[name]
    o = _mino_obj()
    if not o or not name:
        return None
    try:
        r = o.searchContent(name, False, '1') or {}
        best = None
        for it in (r.get('list') or [])[:6]:
            if str(it.get('vod_name') or '').strip() == name:
                best = it
                break
        if best is None and (r.get('list') or []):
            best = r['list'][0]
        if not best:
            return None
        d = (o.detailContent([best.get('vod_id')]) or {}).get('list') or [{}]
        v = d[0]
        froms = (v.get('vod_play_from') or '').split('$$$')
        urls = (v.get('vod_play_url') or '').split('$$$')
        out = [(f, u) for f, u in zip(froms, urls) if f and u]
        if out:
            _MINO_D[name] = out
        return out or None
    except Exception:
        return None


def _mino_play(name, ep, li, lname='', idx=None):
    lines = _mino_lines(name)
    if not lines:
        return None
    idx = (int(idx) if idx is not None else (int(li) - 3)) % len(lines)
    f, u = lines[idx]
    segs = [s for s in str(u).split('#') if s]
    if not segs:
        return None
    _epi = int(ep)
    if _epi < 1 or _epi > len(segs):
        return None
    k = _epi - 1
    seg = segs[k].split('$', 1)[-1]
    o = _mino_obj()
    try:
        r = o.playerContent(f, seg, None) or {}
        if str(r.get('url') or '').startswith('http'):
            r.setdefault('parse', 0)
            r.setdefault('jx', 0)
            return r
    except Exception:
        pass
    return None


_JZ_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/jz4k2.py')
_JZ_OBJ = {'o': None}
_JZ_D = {}


def _jz_obj():
    if _JZ_OBJ['o'] is not None:
        return _JZ_OBJ['o'] or None
    _JZ_OBJ['o'] = False
    try:
        src = None
        _loc = __import__('os').environ.get('JZ_SRC')
        if _loc and __import__('os').path.exists(_loc):
            src = open(_loc, encoding='utf-8').read()
        if not src:
            src = _xmf_get(_JZ_URL)
        ns = {'__name__': 'jz_emb'}
        exec(compile(src, 'jz_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _JZ_OBJ['o'] = o
        return o
    except Exception:
        return None


def _jz_lines(name):
    if name in _JZ_D:
        return _JZ_D[name]
    o = _jz_obj()
    if not o or not name:
        return None
    try:
        r = o.searchContent(name, False, '1') or {}
        cands, soft = [], []
        for it in (r.get('list') or [])[:10]:
            nm = str(it.get('vod_name') or '').strip()
            if nm == name:
                cands.append(it)
            elif nm.startswith(name) and len(nm) - len(name) <= 4:
                soft.append(it)
        for it in (cands + soft)[:6]:
            try:
                d = (o.detailContent([it.get('vod_id')]) or {}).get('list') or [{}]
                v = d[0]
            except Exception:
                continue
            froms = (v.get('vod_play_from') or '').split('$$$')
            urls = (v.get('vod_play_url') or '').split('$$$')
            out = [(f, u) for f, u in zip(froms, urls) if f and u]
            if not out:
                continue
            if any('4K' in f.upper() for f, _u in out):
                _JZ_D[name] = out
                return out
            if not soft and it in cands:
                continue
        # 一条 4K 都没有：退而取同名第一条，链上还有片帝兜底
        for it in (cands + soft)[:3]:
            try:
                d = (o.detailContent([it.get('vod_id')]) or {}).get('list') or [{}]
                v = d[0]
            except Exception:
                continue
            froms = (v.get('vod_play_from') or '').split('$$$')
            urls = (v.get('vod_play_url') or '').split('$$$')
            out = [(f, u) for f, u in zip(froms, urls) if f and u]
            if out:
                _JZ_D[name] = out
                return out
        return None
    except Exception:
        return None


_JZ_LIVE = {}


def _jz_ok(url):
    """橘子播链轻探活：图片/HTML 页面一律判死（那是站点的广告页），视频流放行"""
    u = str(url or '')
    if not u.startswith('http'):
        return False
    if '/m.php' in u:
        return False
    if u in _JZ_LIVE:
        return _JZ_LIVE[u]
    ok = False
    try:
        import urllib.request as _uq
        req = _uq.Request(u, headers={'User-Agent': 'okhttp/3.12.0', 'Range': 'bytes=0-4095'})
        with _uq.urlopen(req, timeout=10) as r:
            ct = str(r.headers.get('Content-Type') or '').lower()
            head = r.read(4096) or b''
        if 'image' in ct or 'text/html' in ct or 'javascript' in ct:
            ok = False
        else:
            ok = bool(head) and (head[4:8] == b'ftyp' or head.startswith(b'#EXTM3U')
                                 or 'video' in ct or 'octet-stream' in ct or 'mpegurl' in ct)
    except Exception:
        ok = False
    if len(_JZ_LIVE) > 200:
        _JZ_LIVE.clear()
    _JZ_LIVE[u] = ok
    return ok


_JZ_FAIL = {}


def _run_to(fn, sec=6):
    import threading as _th
    box = {}
    def _w():
        try:
            box['r'] = fn()
        except Exception:
            box['r'] = None
    t = _th.Thread(target=_w, daemon=True)
    t.start(); t.join(sec)
    return box.get('r')


def _multi(fns, sec=5):
    """并发跑几个取线函数，最多等 sec 秒，超时的按空处理"""
    import threading as _th
    box = {}
    def _mk(k, fn):
        def _w():
            try:
                box[k] = fn()
            except Exception:
                box[k] = None
        return _w
    ts = [_th.Thread(target=_mk(k, f), daemon=True) for k, f in fns.items()]
    for t in ts:
        t.start()
    end = time.time() + sec
    for t in ts:
        left = end - time.time()
        if left <= 0:
            break
        t.join(left)
    return box


def _jz_play(name, ep, pref='自建4K-4'):
    _bad = _JZ_FAIL.get(name)
    if _bad and time.time() - _bad < 600:
        return None
    lines = _jz_lines(name)
    if not lines:
        return None
    order = []
    for f, u in lines:
        fu = str(f).upper()
        if 'JD4K' in fu:
            continue
        score = 2 if ('4K' in fu or '2160' in fu) else (1 if ('蓝光' in str(f) or 'BD' in fu or 'BLURAY' in fu) else 0)
        order.append((score, f, u))
    order.sort(key=lambda x: -x[0])
    order = [(f, u) for _s, f, u in order]
    o = _jz_obj()
    _got = False
    for f, u in order[:4]:
        segs = [s for s in str(u).split('#') if s]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            r = _run_to(lambda: o.playerContent(f, seg, None), 4) or {}
            url = str(r.get('url') or '')
            if url.startswith('http') and len(url) > 25 and 'iqiyi.com' not in url and _jz_ok(url):
                r.setdefault('parse', 0)
                r.setdefault('jx', 0)
                return r
        except Exception:
            continue
    _JZ_FAIL[name] = time.time()
    return None


def _pd_line_list(nm):
    """片帝·4K：只挂它自家的 4K 官方线（独立 CDN，不与其他线重合）"""
    ls = _pd_lines(nm)
    if not ls:
        return []
    for f, u in ls:
        if '4K' in str(f).upper() and '专享' not in str(f):
            n = len([x for x in str(u).split('#') if x])
            if n:
                return [('片帝·4K', 0, n)]
    return []


_XF_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/xifan_agg.py')
_XF_OBJ = {'o': None}


def _xf_q(fn, *a, **k):
    import contextlib
    import io
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*a, **k)
    except Exception:
        return None


def _xf_obj():
    """稀饭聚合（Kishuto 多源）：只借用它的搜索/详情/播放"""
    if _XF_OBJ['o'] is not None:
        return _XF_OBJ['o'] or None
    _XF_OBJ['o'] = False
    try:
        import requests as _rq
        src = None
        _loc = __import__('os').environ.get('XF_SRC')
        if _loc and __import__('os').path.exists(_loc):
            src = open(_loc, encoding='utf-8').read()
        if not src:
            src = _rq.get(_XF_URL, timeout=40).text
        ns = {'__name__': 'xf_emb'}
        exec(compile(src, 'xf_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _XF_OBJ['o'] = o
        return o
    except Exception:
        return None


# ---------------- 芒果官方搜索（pc/search/v2 + MD5 signature） ----------------
MG_SALT = 'xHAa3YZflWLogZUOzl'
MG_SEARCH_API = 'https://mobileso.bz.mgtv.com/pc/search/v2'


def _mg_md5_sign(params):
    import hashlib
    parts = [(k, v) for k, v in params.items() if k != 'signature' and str(v).strip()]
    parts.sort(key=lambda kv: kv[0])
    src = '&'.join('%s=%s' % (
        urllib.parse.quote(str(k), safe=":/?#[]@!$&'()*+,;=-_.~%"),
        urllib.parse.quote(str(v), safe=":/?#[]@!$&'()*+,;=-_.~%"))
        for k, v in parts)
    return hashlib.md5((MG_SALT + src + MG_SALT).encode('utf-8')).hexdigest()


def _mg_search_api(key, pg='1'):
    """芒果搜索 -> [{vod_name, vod_id, vod_pic, vod_remarks}]（只取专辑，花絮碎片丢掉）"""
    import random as _rd
    try:
        tm = time.gmtime()
        params = {'allowedRC': '1', 'src': 'mgtv', 'did': '3000000000',
                  'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', tm),
                  'signVersion': '1',
                  'signNonce': '%032x' % _rd.getrandbits(128),
                  'q': str(key or ''), 'pn': str(pg or '1'), 'pc': '10',
                  'uid': '', 'corr': '1', '_support': '10000000'}
        params['signature'] = _mg_md5_sign(params)
        q = '&'.join('%s=%s' % (k, urllib.parse.quote(str(v), safe=''))
                     for k, v in params.items())
        req = urllib.request.Request(MG_SEARCH_API + '?' + q, headers={
            'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.mgtv.com/'})
        with urllib.request.urlopen(req, timeout=8) as r:
            d = json.loads(r.read().decode('utf-8', 'replace'))
    except Exception:
        return []
    out, seen = [], set()
    for e in ((d.get('data') or {}).get('contents') or []):
        b = e.get('data') or {}
        for cand in (b.get('yearList') or [b]):
            if not isinstance(cand, dict):
                continue
            title = re.sub(r'<[^>]+>', '', str(
                cand.get('hitTitle') or cand.get('title') or b.get('hitTitle') or '')).strip()
            if not title or title in seen:
                continue
            sl = cand.get('sourceList') or b.get('sourceList') or []
            mg = None
            for src in sl:
                if not isinstance(src, dict):
                    continue
                if str(src.get('source') or '') not in ('imgo', 'mgtv'):
                    continue
                _u = str(src.get('url') or '')
                if re.search(r'/b/\d+/\d+\.html', _u) or re.search(r'cid=\d+', str(src.get('moreUrl') or '')):
                    mg = src
                    break
            if not mg:
                continue
            _u = str(mg.get('url') or '')
            _m = re.search(r'/b/(\d+)/(\d+)\.html', _u)
            if _m:
                cid, vid = _m.group(1), _m.group(2)
            else:
                _m2 = re.search(r'cid=(\d+)', str(mg.get('moreUrl') or ''))
                _vl = mg.get('videoList') or []
                cid = _m2.group(1) if _m2 else ''
                vid = str((_vl[0] or {}).get('vid') or '') if _vl else ''
            if not cid or not vid:
                continue
            seen.add(title)
            pic = str(cand.get('pic') or b.get('pic') or '')
            if pic.startswith('//'):
                pic = 'https:' + pic
            out.append({'vod_id': '%s@@%s' % (cid, vid),
                        'vod_name': title, 'vod_pic': pic,
                        'vod_remarks': ('芒果·%s' % cand.get('year')) if cand.get('year') else '芒果'})
    return out


MG_EPS_API = 'https://pcweb.api.mgtv.com/episode/list'

# 芒果官方页 → 直链（oxapi 解析站，type=4k 出 titan CDN 真 4K HEVC）
OX_API = 'https://api.oxapi.cn/api/?key=cmVibpN3ufa3Q5Tpcd&url='
_OX_CACHE = {}


def _ox_play(page, fourk=True):
    page = str(page or '')
    if not page.startswith('http'):
        return ''
    ck = ('4k|' if fourk else 'hd|') + page
    hit = _OX_CACHE.get(ck)
    if hit and hit[0] > time.time():
        return hit[1]
    url = ''
    try:
        u = OX_API + urllib.parse.quote(page, safe='') + ('&type=4k' if fourk else '')
        req = urllib.request.Request(u, headers={
            'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.mgtv.com/'})
        txt = urllib.request.urlopen(req, timeout=12).read().decode('utf-8', 'replace')
        if '解析成功' in txt[:400]:
            m = re.search(r'"url"\s*:\s*"([^"]+)"', txt)
            if m:
                url = m.group(1).replace('\\/', '/')
    except Exception:
        url = ''
    if url:
        _OX_CACHE[ck] = (time.time() + 1200, url)
        while len(_OX_CACHE) > 400:
            _OX_CACHE.pop(next(iter(_OX_CACHE)), None)
    return url


_MG_CODE_CACHE = {}


def _mg_code_by_name(nm):
    """片名 → cid@@vid（走官方签名搜索）"""
    key = str(nm or '').strip()
    if not key:
        return ''
    hit = _MG_CODE_CACHE.get(key)
    if hit and time.time() - hit[0] < 900:
        return hit[1]
    code = ''
    try:
        for it in _mg_search_api(key):
            t = str(it.get('vod_name') or '')
            if t == key or t.startswith(key) or key.startswith(t):
                code = str(it.get('vod_id') or '')
                break
    except Exception:
        code = ''
    if code:
        _MG_CODE_CACHE[key] = (time.time(), code)
    return code


def _mg_album_detail(code):
    """code = 'cid@@vid'：用芒果官方 episode/list 拉全集"""
    try:
        cid, vid = str(code).split('@@', 1)
    except Exception:
        return None
    eps = []
    title = ''
    pic = ''
    page, total_page = 1, 1
    while page <= total_page and page <= 6:
        try:
            req = urllib.request.Request(
                '%s?video_id=%s&page=%d&pc=30' % (MG_EPS_API, vid, page),
                headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.mgtv.com/'})
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.loads(r.read().decode('utf-8', 'replace'))
        except Exception:
            break
        data = (d.get('data') or {})
        total_page = int(data.get('total_page') or 1)
        info = data.get('info') or {}
        if not title:
            title = str(info.get('title') or '') or ''
        if not pic:
            rel = data.get('related') or {}
            pic = str(rel.get('img') or info.get('img') or '')
        for it in (data.get('list') or []):
            u = str(it.get('url') or '')
            if not u.startswith('/b/'):
                continue
            num = str(it.get('t1') or '')
            lb = ('第%s集' % num) if num and num.isdigit() else (num or ('第%d集' % (len(eps) + 1)))
            if str(it.get('isvip') or '') == '1':
                lb += '(VIP)'
            eps.append((lb, 'https://www.mgtv.com' + u))
        page += 1
    if not eps:
        return None
    return {'cid': cid, 'vid': vid, 'title': title, 'pic': pic, 'eps': eps}



def _xf_search(kw, limit=6):
    kw = re.sub(r'[&=]+', ' ', str(kw or '')).strip()
    if not kw:
        return []
    o = _xf_obj()
    if not o:
        return []
    r = _xf_q(o.searchContent, kw, False, '1')
    if not isinstance(r, dict):
        return []
    out = []
    _seen = set()
    for it in (r.get('list') or [])[:limit * 3]:
        nm = str(it.get('vod_name') or '').strip()
        vid = str(it.get('vod_id') or '').strip()
        if not nm or not vid:
            continue
        if nm in _seen:
            continue
        if '咕噜' in str(it.get('vod_remarks') or ''):
            continue
        _seen.add(nm)
        it = dict(it)
        it['vod_id'] = 'XF|' + vid
        it['vod_name'] = nm + '·4K聚合'
        it['vod_remarks'] = str(it.get('vod_remarks') or '')
        out.append(it)
        if len(out) >= limit:
            break
    _k = re.sub(r'\s+', '', kw)

    def _rk(it):
        _n = re.sub(r'\s+', '', str(it.get('vod_name') or '').replace('·4K聚合', ''))
        return 0 if _n == _k else (1 if _n.startswith(_k) or _k.startswith(_n) else 2)
    out = [x for x in out if _k in re.sub(r'\s+', '', str(x.get('vod_name') or ''))]
    out.sort(key=_rk)
    return out[:3]


def _xf_detail(vid):
    o = _xf_obj()
    if not o:
        return {'list': []}
    r = _xf_q(o.detailContent, [vid])
    if not isinstance(r, dict):
        return {'list': []}
    # 搜索页面不要咕噜：聚合详情里带「咕噜」的线路整条剔掉
    try:
        it = (r.get('list') or [{}])[0]
        fl = str(it.get('vod_play_from') or '').split('$$$')
        ul = str(it.get('vod_play_url') or '').split('$$$')
        keep_f, keep_u = [], []
        for i, f in enumerate(fl):
            if '咕噜' in f:
                continue
            keep_f.append(f)
            keep_u.append(ul[i] if i < len(ul) else '')
        if keep_f:
            it['vod_play_from'] = '$$$'.join(keep_f)
            it['vod_play_url'] = '$$$'.join(keep_u)
    except Exception:
        pass
    return r


def XF_PREFIX_CUT(s):
    return s[3:] if str(s).startswith('XF|') else str(s)


def _xf_play(flag, sid):
    o = _xf_obj()
    if not o:
        return None
    r = _xf_q(o.playerContent, flag, sid, None)
    if not isinstance(r, dict):
        return None
    if str(r.get('url') or '').startswith('http'):
        r.setdefault('jx', 0)
        return r
    return None

_XPG_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
            'gaijinxiang/wmz-five-src/main/src/xpg4k.py')
_XPG_OBJ = {'o': None}


def _xpg_obj():
    if _XPG_OBJ['o'] is not None:
        return _XPG_OBJ['o'] or None
    _XPG_OBJ['o'] = False
    try:
        import requests as _rq
        src = None
        _loc = __import__('os').environ.get('XPG_SRC')
        if _loc and __import__('os').path.exists(_loc):
            src = open(_loc, encoding='utf-8').read()
        if not src:
            src = _rq.get(_XPG_URL, timeout=30).text
        ns = {'__name__': 'xpg_emb'}
        exec(compile(src, 'xpg_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _XPG_OBJ['o'] = o
        return o
    except Exception:
        return None


_XPG_D = {}
_XPG_TTL = 240


def _xpg_detail(nm):
    """小苹果：按片名取详情 -> (对象, 线路名, 选集串)"""
    now = time.time()
    c = _XPG_D.get(nm)
    if c and now - c[0] < _XPG_TTL:
        return c[1], c[2], c[3]
    o = _xpg_obj()
    if not o:
        return None, [], []
    cands = [nm]
    m = re.search(r'《([^》]{1,30})》', nm)
    if m:
        cands.append(m.group(1).strip())
    t = re.split(r'[，,。：:！!？?\s]+', nm)[0].strip()
    if t and t not in cands:
        cands.append(t)
    lst = []
    for cn in cands:
        try:
            r = o.searchContent(cn, False, '1')
        except Exception:
            r = None
        if isinstance(r, dict) and (r.get('list') or []):
            lst = r.get('list') or []
            break
    if not lst:
        _XPG_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    pick = None
    for it in lst[:6]:
        if re.sub(r'\s+', '', str(it.get('vod_name') or '')) == key:
            pick = it
            break
    if pick is None:
        pick = lst[0]
    try:
        d = o.detailContent([pick.get('vod_id')]) or {}
        v = (d.get('list') or [None])[0]
    except Exception:
        v = None
    if not v:
        _XPG_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_XPG_D) > 40:
        _XPG_D.clear()
    _XPG_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _xpg_k4(f):
    s = str(f).upper()
    return ('4K' in s) or ('2160' in s)


def _xpg_line_list(nm):
    """真蓝光4K：优先站点自带的「真蓝光4K」，没有才退 4K 专线"""
    o, frs, urs = _xpg_detail(nm)
    out = []
    if not frs:
        return out
    picks = [i for i, f in enumerate(frs) if '真蓝光' in str(f)]
    if picks:
        for i in picks[:2]:
            n = len([x for x in str(urs[i]).split('#') if x]) if i < len(urs) else 0
            if n:
                out.append(('真蓝光4K', i, n))
        return out
    # 站点这版没挂「真蓝光4K」时，用它的 4K 专线顶上，但线名固定叫真蓝光4K
    for i, f in enumerate(frs):
        if _xpg_k4(f):
            n = len([x for x in str(urs[i]).split('#') if x]) if i < len(urs) else 0
            if n:
                out.append(('真蓝光4K', i, n))
                break
    return out


def _xpg_ok(url, hdr=None):
    try:
        import requests as _rq
        r = _rq.get(url, headers=dict(hdr or {}), timeout=5, stream=True)
        ok = r.status_code < 400
        try:
            r.close()
        except Exception:
            pass
        return ok
    except Exception:
        return False


def _xpg_play(nm, ep, idx=None):
    o, frs, urs = _xpg_detail(nm)
    if not frs:
        return None
    cand = []
    if idx is not None and 0 <= idx < len(frs):
        cand.append(idx)
    for i, f in enumerate(frs):
        if i not in cand and _xpg_k4(f):
            cand.append(i)
    for i in cand[:4]:
        segs = [x for x in str(urs[i]).split('#') if x] if i < len(urs) else []
        _epi = int(ep)
        if not segs or _epi < 1 or _epi > len(segs):
            continue
        seg = segs[_epi - 1].split('$', 1)[-1]

        def _call(_f=frs[i], _s=seg):
            try:
                return o.playerContent(_f, _s, None) or {}
            except Exception:
                return {}

        try:
            res = _run_to(_call, 8) or {}
        except Exception:
            res = {}
        url = str(res.get('url') or '')
        if not url.startswith('http'):
            continue
        hdr = res.get('header') or {}
        if _xpg_ok(url, hdr):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None

_PD_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/pd4k.py')
_PD_OBJ = {'o': None}
_PD_D = {}


def _pd_obj():
    if _PD_OBJ['o'] is not None:
        return _PD_OBJ['o'] or None
    _PD_OBJ['o'] = False
    try:
        src = _xmf_get(_PD_URL)
        ns = {'__name__': 'pd_emb'}
        exec(compile(src, 'pd_emb.py', 'exec'), ns)
        o = ns['Pd']()
        _PD_OBJ['o'] = o
        return o
    except Exception:
        return None


def _pd_lines(name):
    if name in _PD_D:
        return _PD_D[name]
    o = _pd_obj()
    if not o or not name:
        return None
    try:
        vid = o.search(name)
        if not vid:
            return None
        froms, urls = o.lines(vid)
        out = [(f, u) for f, u in zip(froms, urls) if f and u]
        if out:
            _PD_D[name] = out
        return out or None
    except Exception:
        return None


def _pd_play(name, ep):
    lines = _pd_lines(name)
    if not lines:
        return None
    order = []
    for want in ('4K官方', '官方'):
        for f, u in lines:
            if want in f and '专享' not in f and (f, u) not in order:
                order.append((f, u))
    for f, u in lines:
        if '4K' in f.upper() and '专享' not in f and (f, u) not in order:
            order.append((f, u))
    o = _pd_obj()
    for f, u in order:
        segs = [s for s in str(u).split('#') if s]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        eid = segs[k].split('$', 1)[-1]
        if '@@' not in eid:
            continue
        tok, lid = eid.split('@@', 1)
        try:
            url = o.play(tok, lid)
            if url.startswith('http') and len(url) > 25:
                return {'parse': 0, 'url': url, 'jx': 0,
                        'header': {'User-Agent': o.ua}}
        except Exception:
            continue
    return None


_HJ_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/quark_mipan.py')
_HJ_OBJ = {'o': None}


def _hj_obj():
    if _HJ_OBJ['o'] is not None:
        return _HJ_OBJ['o'] or None
    _HJ_OBJ['o'] = False
    try:
        src = _xmf_get(_HJ_URL)
        ns = {'__name__': 'hj_emb'}
        exec(compile(src, 'hj_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _HJ_OBJ['o'] = o
        return o
    except Exception:
        return None


_HJ_D = {}
_HJ_TTL = 180


def _hj_detail(nm):
    """觅盘详情按片名缓存：返回 (对象, 线路名列表, 各线路选集串)"""
    now = time.time()
    c = _HJ_D.get(nm)
    if c and now - c[0] < _HJ_TTL:
        return c[1], c[2], c[3]
    o = _hj_obj()
    if not o:
        return None, [], []
    cands = [nm]
    m = re.search(r'《([^》]{1,30})》', nm)
    if m:
        cands.append(m.group(1).strip())
    t = re.split(r'[，,。：:！!？?\s]+', nm)[0].strip()
    if t and t not in cands:
        cands.append(t)
    lst = []
    for cn in cands:
        try:
            r = o.searchContent(cn, False, '1')
        except Exception:
            r = None
        if isinstance(r, dict) and (r.get('list') or []):
            lst = r.get('list') or []
            break
    if not lst:
        _HJ_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    pick = None
    for it in lst[:6]:
        if re.sub(r'\s+', '', str(it.get('vod_name') or '')) == key:
            pick = it
            break
    if pick is None:
        pick = lst[0]
    try:
        d = o.detailContent([pick['vod_id']]) or {}
        v = (d.get('list') or [None])[0]
    except Exception:
        v = None
    if not v:
        _HJ_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_HJ_D) > 40:
        _HJ_D.clear()
    _HJ_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _hj_line_list(nm):
    """觅盘：[(显示名, 线路下标, 集数)] 名称统一为 觅盘·夸克4K"""
    o, frs, urs = _hj_detail(nm)
    out = []
    if not frs:
        return out
    multi = len(frs) > 1
    for i, (f, u) in enumerate(zip(frs, urs)):
        n = len([x for x in str(u).split('#') if x])
        if not n:
            continue
        tail = ('#%d' % (i + 1)) if multi else ''
        out.append(('觅盘·夸克4K%s' % tail, i, n))
    return out
    multi = len(frs) > 1
    for i, (f, u) in enumerate(zip(frs, urs)):
        n = len([x for x in str(u).split('#') if x])
        if not n:
            continue
        base = re.sub(r'\s+', '', str(f)) or '夸克无限'
        tail = ''
        if multi and ('#' not in base and '第' not in base):
            tail = '#%d' % (i + 1)
        label = '觅盘·%s%s' % (base, tail)
        out.append((label, i, n))
    return out


def _hj_play_idx(nm, ep, idx=None):
    o, frs, urs = _hj_detail(nm)
    if not frs:
        return None
    cand = []
    if idx is not None and 0 <= idx < len(frs):
        cand = [(frs[idx], urs[idx] if idx < len(urs) else '')]
    if not cand or not str(cand[0][1]):
        best = None
        for f, u in zip(frs, urs):
            n = len([x for x in str(u).split('#') if x])
            if n and (best is None or n > best[0]):
                best = (n, f, u)
        if not best:
            return None
        cand = [(best[1], best[2])]
    for f, u in cand:
        segs = [x for x in str(u).split('#') if x]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            res = o.playerContent(f, seg, None) or {}
        except Exception:
            continue
        if str(res.get('url') or '').startswith('http'):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None


def _hj_play(nm, ep):
    """觅盘·夸克无限（只走觅盘自家源）"""
    return _hj_play_idx(nm, ep, None)



_SX_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/webshare_sx.py')
_SX_OBJ = {'o': None}
_SX_D = {}
_SX_DOWN = [0.0]


def _sx_obj():
    if _SX_OBJ['o'] is not None:
        return _SX_OBJ['o'] or None
    _SX_OBJ['o'] = False
    try:
        src = _xmf_get(_SX_URL)
        ns = {'__name__': 'sx_emb'}
        exec(compile(src, 'sx_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _SX_OBJ['o'] = o
        return o
    except Exception:
        return None


def _sx_det(nm):
    """双星详情（按片名缓存 180s）：(对象, 线路名, 选集串)"""
    now = time.time()
    c = _SX_D.get(nm)
    if c and now - c[0] < 180:
        return c[1], c[2], c[3]
    # 双星整站 503 时，10 分钟内直接跳过，避免每次详情页都干等十几秒
    if now - _SX_DOWN[0] < 600:
        return None, [], []
    o = _sx_obj()
    if not o:
        return None, [], []
    _t0 = now
    try:
        r = o.searchContent(nm, False, '1') or {}
    except Exception:
        return None, [], []
    lst = r.get('list') or []
    if not lst:
        if time.time() - _t0 > 6:
            _SX_DOWN[0] = time.time()
        _SX_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    it = None
    for x in lst[:6]:
        if re.sub(r'\s+', '', str(x.get('vod_name') or '')) == key:
            it = x
            break
    if it is None:
        it = lst[0]
    try:
        d = o.detailContent([it['vod_id']]) or {}
        v = (d.get('list') or [None])[0]
    except Exception:
        v = None
    if not v:
        _SX_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_SX_D) > 40:
        _SX_D.clear()
    _SX_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _sx_line_list(nm):
    """双星：[(显示名, 线路下标, 集数)] 名称统一为 双星·夸克4K"""
    o, frs, urs = _sx_det(nm)
    out = []
    multi = len(frs) > 1
    for i, (f, u) in enumerate(zip(frs, urs)):
        n = len([x for x in str(u).split('#') if x])
        if n:
            tail = ('#%d' % (i + 1)) if multi else ''
            out.append(('双星·夸克4K%s' % tail, i, n))
    return out


def _sx_play_idx(nm, ep, idx=None):
    o, frs, urs = _sx_det(nm)
    if not frs:
        return None
    cand = []
    if idx is not None and 0 <= idx < len(frs):
        cand = [(frs[idx], urs[idx] if idx < len(urs) else '')]
    if not cand:
        best = None
        for f, u in zip(frs, urs):
            n = len([x for x in str(u).split('#') if x])
            if n and (best is None or n > best[0]):
                best = (n, f, u)
        if not best:
            return None
        cand = [(best[1], best[2])]
    for f, u in cand:
        segs = [x for x in str(u).split('#') if x]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            res = o.playerContent(f, seg, None) or {}
        except Exception:
            continue
        if str(res.get('url') or '').startswith('http'):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None


def _sx_play(nm, ep):
    return _sx_play_idx(nm, ep, None)


_MO_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/muou_pan.py')
_MO_OBJ = {'o': None}


def _mo_obj():
    if _MO_OBJ['o'] is not None:
        return _MO_OBJ['o'] or None
    _MO_OBJ['o'] = False
    try:
        src = _xmf_get(_MO_URL)
        ns = {'__name__': 'mo_emb'}
        exec(compile(src, 'mo_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _MO_OBJ['o'] = o
        return o
    except Exception:
        return None


_MO_D = {}
_MO_TTL = 180


def _mo_detail(nm):
    """木偶详情按片名缓存：返回 (对象, 线路名, 各线路选集串)"""
    now = time.time()
    c = _MO_D.get(nm)
    if c and now - c[0] < _MO_TTL:
        return c[1], c[2], c[3]
    o = _mo_obj()
    if not o:
        return None, [], []
    cands = [nm]
    m = re.search(r'《([^》]{1,30})》', nm)
    if m:
        cands.append(m.group(1).strip())
    t = re.split(r'[，,。：:！!？?\s]+', nm)[0].strip()
    if t and t not in cands:
        cands.append(t)
    lst = []
    for cn in cands:
        try:
            r = o.searchContent(cn, False, '1')
        except Exception:
            r = None
        if isinstance(r, dict) and (r.get('list') or []):
            lst = r.get('list') or []
            break
    if not lst:
        _MO_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    # 同名优先，其余按搜索序依次试；只要哪条真出了夸克/UC 链接就用它
    order = [it for it in lst[:6]
             if re.sub(r'\s+', '', str(it.get('vod_name') or '')) == key]
    order += [it for it in lst[:6] if it not in order]
    v = None
    for it in order:
        try:
            d = o.detailContent([it['vod_id']]) or {}
            cand = (d.get('list') or [None])[0]
        except Exception:
            cand = None
        if cand and '木偶·' in str(cand.get('vod_play_from') or ''):
            v = cand
            break
    if not v:
        _MO_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_MO_D) > 40:
        _MO_D.clear()
    _MO_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _mo_line_list(nm):
    """木偶两条线：[(显示名, 线路代码, 集数)]"""
    def _pick(frs, urs):
        out = []
        for f, u in zip(frs, urs):
            if '夸克' in str(f):
                code = 'm0'
            elif 'UC' in str(f):
                code = 'm1'
            else:
                continue
            n = len([x for x in str(u).split('#') if x])
            if n:
                out.append((str(f), code, n))
        return out
    o, frs, urs = _mo_detail(nm)
    out = _pick(frs, urs)
    if not out:
        # 详情页偶尔被站点限流拿到「提示」页，清缓存再抓一次
        try:
            _MO_D.pop(nm, None)
            o, frs, urs = _mo_detail(nm)
            out = _pick(frs, urs)
        except Exception:
            out = []
    return out


def _mo_play(nm, ep, code):
    o, frs, urs = _mo_detail(nm)
    if not frs:
        return None
    want = '夸克' if code == 'm0' else 'UC'
    for f, u in zip(frs, urs):
        if want not in str(f):
            continue
        segs = [x for x in str(u).split('#') if x]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            res = o.playerContent(f, seg, None) or {}
        except Exception:
            continue
        if str(res.get('url') or '').startswith('http'):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None



# ---------------- 华艺·蓝光4K（四源4K 里的 华谊 AppDrama）：详情页独立一条 ----------------
# 逻辑在 src/huayi4k.py（从稀饭聚合四源4K 抽出，只跑华谊一路，直链已验证可播）
_HY_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/huayi4k.py')
_HY_OBJ = {'o': None}
_HY_D = {}
_HY_LAB = '华艺·蓝光4K'


def _hy_obj():
    if _HY_OBJ['o'] is not None:
        return _HY_OBJ['o'] or None
    _HY_OBJ['o'] = False
    try:
        import os as _os
        src = None
        _loc = _os.environ.get('HY_SRC')
        if _loc and _os.path.exists(_loc):
            src = open(_loc, encoding='utf-8').read()
        if not src:
            src = _xmf_get(_HY_URL)
        ns = {'__name__': 'hy_emb'}
        exec(compile(src, 'hy_emb.py', 'exec'), ns)
        cl = ns['Spider']()
        try:
            cl.init('')
        except Exception:
            pass
        _HY_OBJ['o'] = cl
        return cl
    except Exception:
        return None


def _hy_detail(nm):
    if nm in _HY_D:
        return _HY_D[nm] or None
    cl = _hy_obj()
    if not cl or not nm:
        return None
    try:
        res = cl.searchContent(nm, False, '1') or {}
        vid = ''
        for c in (res.get('list') or [])[:12]:
            if str(c.get('vod_name') or '').strip() == nm:
                vid = str(c.get('vod_id') or '')
                break
        if not vid:
            _HY_D[nm] = False
            return None
        d = cl.detailContent([vid]) or {}
        v = (d.get('list') or [{}])[0]
        fl = str(v.get('vod_play_from') or '').split('$$$')
        ul = str(v.get('vod_play_url') or '').split('$$$')
        if not fl or not ul or not ul[0]:
            _HY_D[nm] = False
            return None
        _HY_D[nm] = (fl[0], ul[0])
    except Exception:
        _HY_D[nm] = False
        return None
    while len(_HY_D) > 30:
        _HY_D.pop(next(iter(_HY_D)), None)
    return _HY_D[nm]


def _hy_line_list(nm):
    got = _hy_detail(nm)
    if not got:
        return []
    cnt = len([x for x in str(got[1]).split('#') if x])
    return [(got[0] or _HY_LAB, 0, cnt)] if cnt else []


def _hy_play(nm, ep):
    got = _hy_detail(nm)
    if not got:
        return None
    cl = _hy_obj()
    if not cl:
        return None
    segs = [x for x in str(got[1]).split('#') if x]
    try:
        _ep = int(ep)
    except Exception:
        _ep = 1
    if not (0 < _ep <= len(segs)):
        return None
    tok = segs[_ep - 1].split('$', 1)[-1]
    try:
        r = cl.playerContent(got[0], tok, None)
    except Exception:
        return None
    if isinstance(r, dict) and str(r.get('url') or '').startswith('http'):
        r.setdefault('parse', 0)
        r.setdefault('jx', 0)
        r.setdefault('header', {'User-Agent': 'okhttp/4.12.0'})
        return r
    return None


# ---------------- 河豚4K（河豚4K2 protobuf 协议）：详情页第 3 条「河豚·蓝光4K」 ----------------
# 逻辑在 src/hetun4k.py，按需拉下来用；取不到片/取不到流就退片帝，不空线。
_HT_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/hetun4k.py')
_HT_OBJ = {'o': None}
_HT_D = {}
_HT_DOWN = [0.0]
_HT_NOISE = re.compile(r"[\u300a\u300b()\uff08\uff09\\[\\]\u3010\u3011:\uff1a\u00b7,\uff0c\u3001!\uff01?\uff1f'\"\s]")


def _ht_obj():
    if _HT_OBJ['o'] is not None:
        return _HT_OBJ['o'] or None
    _HT_OBJ['o'] = False
    try:
        src = _xmf_get(_HT_URL)
        ns = {'__name__': 'ht_emb'}
        exec(compile(src, 'ht_emb.py', 'exec'), ns)
        _HT_OBJ['o'] = ns['Hetun']()
        return _HT_OBJ['o']
    except Exception:
        return None


def _ht_norm(text):
    return _HT_NOISE.sub('', str(text or '')).lower()


def _ht_lines(name):
    """河豚搜索 -> 取「蓝光4K」这条线路的剧集 [(集名, token)]。"""
    if name in _HT_D:
        return _HT_D[name] or None
    if not name or time.time() < _HT_DOWN[0]:
        return None
    o = _ht_obj()
    if not o:
        return None
    try:
        hits = o.search(name) or []
    except Exception:
        _HT_DOWN[0] = time.time() + 600
        _HT_D[name] = False
        return None
    target = _ht_norm(name)
    vid, score0 = '', 0.0
    for v, title in hits:
        other = _ht_norm(title)
        if not other:
            continue
        if other == target:
            vid = str(v)
            break
        if target and (target in other or other in target):
            hit = min(len(target), len(other)) / float(max(len(target), len(other)))
            if hit >= 0.82 and hit > score0:
                vid, score0 = str(v), hit
    if not vid:
        _HT_D[name] = False
        return None
    try:
        lines = o.lines(vid) or []
    except Exception:
        _HT_D[name] = False
        return None
    pick = [kv for kv in lines if '4K' in str(kv[0]).upper()]
    seq = ([kv for kv in pick if '蓝光4K' in str(kv[0])] + pick) if pick else []
    if not seq:
        _HT_D[name] = False
        return None
    flag, eps = seq[0]
    eps = [e for e in eps if e and e[1]]
    if not eps:
        _HT_D[name] = False
        return None
    _HT_D[name] = (flag, eps)
    while len(_HT_D) > 40:
        _HT_D.pop(next(iter(_HT_D)), None)
    return _HT_D[name]


def _ht_play(name, ep):
    got = _ht_lines(name)
    if not got:
        return None
    flag, eps = got
    _epi = int(ep)
    if _epi < 1 or _epi > len(eps):
        return None
    k = _epi - 1
    o = _ht_obj()
    if not o:
        return None
    try:
        r = o.play(flag, eps[k][1])
    except Exception:
        return None
    if not r or not str(r.get('url') or '').startswith('http'):
        return None
    return r


# ---------------- 咖啡4K（咖啡/咕噜 4K 同源 GuluSpiderV2）：详情页第 4 条「咖啡·4K」 ----------------
_KF_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/co4k.py')
_KF_OBJ = {'o': None}
_KF_D = {}
_KF_NOISE = re.compile(r"[\u300a\u300b()\uff08\uff09\\[\\]\u3010\u3011:\uff1a\u00b7,\uff0c\u3001!\uff01?\uff1f'\"\s]")
_KF_LAB = ('咖啡4K超清', '咖啡4K', '玫瑰4K', '新咕噜4K', '咕噜4K-2', '咕噜4K', '鲸宝4K')


def _kf_obj():
    if _KF_OBJ['o'] is not None:
        return _KF_OBJ['o'] or None
    _KF_OBJ['o'] = False
    try:
        src = _xmf_get(_KF_URL)
        ns = {'__name__': 'kf_emb'}
        exec(compile(src, 'kf_emb.py', 'exec'), ns)
        cl = ns['GuluSpiderV2']()
        try:
            cl.init('')
        except Exception:
            pass
        _KF_OBJ['o'] = cl
        return cl
    except Exception:
        return None


def _kf_norm(t):
    return _KF_NOISE.sub('', str(t or '')).lower()


def _kf_lines(name):
    """咖啡4K：按片名取「咖啡4K超清/玫瑰4K」草的剧集 [(集名, 原始串)]"""
    if name in _KF_D:
        return _KF_D[name] or None
    cl = _kf_obj()
    if not cl or not name:
        return None
    try:
        res = cl.searchContent(name, False) or {}
    except Exception:
        _KF_D[name] = False
        return None
    target = _kf_norm(name)
    vid = ''
    best = 0.0
    for c in (res.get('list') or [])[:20]:
        other = _kf_norm(c.get('vod_name'))
        if not other or not c.get('vod_id'):
            continue
        if other == target:
            vid = str(c.get('vod_id'))
            break
        if target and (target in other or other in target):
            hit = min(len(target), len(other)) / float(max(len(target), len(other)))
            if hit >= 0.86 and hit > best:
                vid, best = str(c.get('vod_id')), hit
    if not vid:
        _KF_D[name] = False
        return None
    try:
        d = cl.detailContent([vid]) or {}
    except Exception:
        _KF_D[name] = False
        return None
    v = (d.get('list') or [{}])[0]
    fv = str(v.get('vod_play_from') or '').split('$$$')
    uv = str(v.get('vod_play_url') or '').split('$$$')
    pick, other4k = [], []
    for i, lab in enumerate(fv):
        lab = lab.strip()
        if i >= len(uv) or not uv[i].strip():
            continue
        if any(k in lab for k in _KF_LAB):
            pick.append((lab, uv[i]))
        elif '4K' in lab.upper():
            other4k.append((lab, uv[i]))
    order = sorted(pick, key=lambda t: _KF_LAB.index(t[0]) if t[0] in _KF_LAB else 9)
    seq = order or other4k
    if not seq:
        _KF_D[name] = False
        return None
    flag, block = seq[0]
    eps = []
    for j, e in enumerate(str(block).split('#')):
        if '$' not in e:
            continue
        lb, raw = e.split('$', 1)
        raw = raw.strip()
        if raw:
            eps.append((lb or ('第%d集' % (j + 1)), raw))
    if not eps:
        _KF_D[name] = False
        return None
    _KF_D[name] = (flag, eps)
    while len(_KF_D) > 40:
        _KF_D.pop(next(iter(_KF_D)), None)
    return _KF_D[name]


_KF_LIVE = {}


def _kf_ok(url):
    """咖啡4K 后端会吐同一个已 404 的 mp4（全站同一文件），探测不过就退橘汁，别让用户转圈"""
    u = str(url or '')
    if not u.startswith('http'):
        return False
    if u in _KF_LIVE:
        return _KF_LIVE[u]
    ok = False
    try:
        req = urllib.request.Request(u, headers={
            'User-Agent': 'Dalvik/2.1.0 (Linux; U; Android 11; Pixel 4)',
            'Range': 'bytes=0-1023'})
        with urllib.request.urlopen(req, timeout=12) as r:
            head = r.read(1024)
            ok = bool(head) and (head[4:8] == b'ftyp' or head.startswith(b'#EXTM3U')) or str(getattr(r, 'status', 200)) == '200'
            ok = bool(head) and (head[4:8] == b'ftyp' or head.startswith(b'#EXTM3U'))
    except Exception:
        ok = False
    if len(_KF_LIVE) > 200:
        _KF_LIVE.clear()
    _KF_LIVE[u] = ok
    return ok


def _kf_play(name, ep):
    got = _kf_lines(name)
    if not got:
        return None
    flag, eps = got
    _epi = int(ep)
    if _epi < 1 or _epi > len(eps):
        return None
    k = _epi - 1
    cl = _kf_obj()
    if not cl:
        return None
    try:
        r = cl.playerContent(flag, eps[k][1]) or {}
    except Exception:
        return None
    u = str(r.get('url') or '')
    if not u.startswith('http') or not _kf_ok(u):
        return None
    return {'url': u, 'headers': r.get('header') or {}, 'name': eps[k][0], 'flag': flag}


def _xmf_resolve(nm, ep, li):
    code = str(li or '')
    if code in ('m0', 'm1'):
        # 木偶：夸克 / UC 各一条；木偶是 H.265 4K，解不了就退觅盘 H.264，别黑屏
        try:
            r = _mo_play(nm, ep, code)
            if r:
                return r
        except Exception:
            pass
        try:
            return _hj_play(nm, ep) or None
        except Exception:
            return None
    if code.startswith('y'):
        try:
            return _hy_play(nm, ep)
        except Exception:
            return None
    if code.startswith('p'):
        try:
            return _jz_play(nm, ep)
        except Exception:
            return None
    if code.startswith('x'):
        try:
            return _xpg_play(nm, ep, int(code[1:]))
        except Exception:
            return None
    if code.startswith('h'):
        # 觅盘第 N 条线：网盘文件够就用自己的，不够（集数已按官方补齐）就退回官方 4K
        _r = None
        try:
            _r = _hj_play_idx(nm, ep, int(code[1:]))
        except Exception:
            _r = None
        if _r:
            return _r
        for _s in ('mn0', 'mn1', 'jz'):
            try:
                if _s == 'mn0':
                    _r = _mino_play(nm, ep, 0, idx=0)
                elif _s == 'mn1':
                    _r = _mino_play(nm, ep, 1, idx=1)
                else:
                    _r = _jz_play(nm, ep)
                if _r:
                    return _r
            except Exception:
                continue
        return None
    try:
        li = int(li)
    except Exception:
        li = 0
    # 每条线「自己的源优先，其余源兜底」，避免某站缺片就只剩空线
    chains = {
        0: ('mn0', 'jz'),
        1: ('mn1', 'jz'),
        2: ('ht', 'jz', 'mn1'),
        3: ('jz', 'hj', 'mn1'),
        4: ('sx',),
    }
    for src in chains.get(li, ('jz', 'hj', 'mn1')):
        try:
            if src == 'mn0':
                r = _mino_play(nm, ep, 0, idx=0)
            elif src == 'mn1':
                r = _mino_play(nm, ep, 1, idx=1)
            elif src == 'ht':
                r = _ht_play(nm, ep)
            elif src == 'hy':
                r = _hy_play(nm, ep)
            elif src == 'jz':
                r = _jz_play(nm, ep)
            elif src == 'sx':
                r = _sx_play(nm, ep)
            else:
                r = _hj_play(nm, ep)
            if r and str(r.get('url') or '').startswith('http'):
                return r
        except Exception:
            continue
    return None



class Spider:
    def getName(self):
        return '芒果TV'

    def init(self, extend=''):
        return None

    def _get(self, u, ref='https://www.mgtv.com/'):
        r = urllib.request.Request(u, headers={
            'User-Agent': UA, 'Referer': ref,
            'Accept': 'application/json, text/plain, */*',
            'Accept-Encoding': 'identity'})
        return urllib.request.urlopen(r, timeout=10).read().decode('utf-8', 'ignore')

    def homeContent(self, filter):
        return {'class': [{'type_id': c, 'type_name': n} for c, n in CH], 'filters': {}}

    def homeVideoContent(self):
        try:
            r = self.categoryContent('2', 1, False, {})
            return {'list': (r.get('list') or [])[:30]}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        u = ('https://pianku.api.mgtv.com/rider/list/pcweb/v3?platform=pcweb'
             '&channelId=%s&pn=%d&pc=30&hudong=1&_support=10000000&kind=a1&area=a1'
             % (str(tid), pg))
        out = []
        try:
            j = json.loads(self._get(u))
            for it in ((j.get('data') or {}).get('hitDocs') or []):
                t = str(it.get('title') or '').strip()
                if not t:
                    continue
                rc = it.get('rightCorner') or {}
                rem = rc.get('text') if isinstance(rc, dict) else ''
                rem = rem or it.get('updateInfo') or ''
                out.append({'vod_id': 'mg|' + t, 'vod_name': t,
                            'vod_pic': it.get('img') or '',
                            'vod_remarks': str(rem)[:30]})
        except Exception:
            out = []
        return {'list': out, 'page': pg, 'pagecount': 999, 'limit': 30, 'total': 999999}

    def searchContent(self, key, quick, pg='1'):
        try:
            lst = _mg_search_api(key, pg)
        except Exception:
            lst = []
        if lst:
            return {'list': lst, 'page': int(pg or 1), 'pagecount': 1,
                    'limit': 30, 'total': len(lst)}
        return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0}

    def detailContent(self, ids):
        try:
            _raw = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
            if isinstance(_raw, str) and _raw.startswith('XF|'):
                r = _xf_detail(XF_PREFIX_CUT(_raw))
                it = (r.get('list') or [{}])[0]
                if it:
                    new = []
                    for grp in (it.get('vod_play_url') or '').split('$$$'):
                        segs = []
                        for sg in grp.split('#'):
                            if '$' in sg:
                                t_, sid = sg.split('$', 1)
                                segs.append('%s$XF|%s' % (t_, sid))
                            elif sg:
                                segs.append('XF|' + sg)
                        new.append('#'.join(segs))
                    it['vod_play_url'] = '$$$'.join(new)
                return r
        except Exception:
            pass
        try:
            _raw2 = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
            if isinstance(_raw2, str) and '@@' in _raw2:
                _a = _mg_album_detail(_raw2)
                if _a:
                    _nm4 = _a['title'] or str(_raw2)
                    _n = len(_a['eps'])
                    _fourk = '#'.join('第%d集$MG4K|%s|%d' % (k, _nm4, k)
                                      for k in range(1, _n + 1))
                    _tv4 = '#'.join('第%d集$MGTV4K|%s|%d|%s' % (k, _nm4, k, _a['eps'][k - 1][1])
                                    for k in range(1, _n + 1))
                    return {'list': [{
                        'vod_id': _raw2,
                        'vod_name': _a['title'] or _raw2,
                        'vod_pic': _a['pic'],
                        'vod_remarks': '%d集' % _n,
                        'vod_content': '',
                        'vod_play_from': '芒果TV·4K',
                        'vod_play_url': _tv4}]}
        except Exception:
            pass
        return self._detail_orig(ids)

    def _detail_orig(self, ids):
        raw = ids[0] if isinstance(ids, list) else ids
        nm = str(raw).split('|', 1)[-1] if '|' in str(raw) else str(raw)
        nm = nm.replace('|', ' ').strip()
        eps = 0
        pic = ''
        vid = _xmf_vid(nm)
        if vid:
            try:
                d = _xmf_get('%s/detail/%s.html' % (_XMF_HOST, vid))
                ns = [int(m.group(1)) for m in
                      re.finditer(r'/vodplay/%s-[A-Za-z0-9_]+-(\d+)\.html' % vid, d)]
                eps = max(ns) if ns else 0
                pm = re.search(r'<img[^>]+src="(https?://[^"]+)"', d)
                if pm:
                    pic = pm.group(1)
            except Exception:
                eps = 0
        if eps <= 0:
            eps = 40
        parts = []
        names = ['芒果TV·4K']
        parts.append('#'.join(
            '第%d集$MGTV4K|%s|%d' % (k, nm, k) for k in range(1, eps + 1)))
        for li in range(len(_XMF_LINES) - 1):
            names.append(_XMF_LINES[li])
            parts.append('#'.join(
                '第%d集$XMF|%s|%d|%d' % (k, nm, k, li) for k in range(1, eps + 1)))
        _res = _multi({'sx': lambda: _sx_line_list(nm),
                       'hj': lambda: _hj_line_list(nm),
                       'xpg': lambda: _xpg_line_list(nm)}, 2.5)
        sxx = _res.get('sx') or []
        hjx = _res.get('hj') or []
        if sxx:
            for label, idx, cnt in sxx:
                names.append(label)
                parts.append('#'.join(
                    '第%d集$XMF|%s|%d|4' % (k, nm, k) for k in range(1, cnt + 1)))
        else:
            names.append('双星·夸克4K')
            parts.append('#'.join(
                '第%d集$XMF|%s|%d|4' % (k, nm, k) for k in range(1, eps + 1)))
        if hjx:
            for label, idx, cnt in hjx:
                if cnt < eps and eps >= 5:
                    cnt = eps
                names.append(label)
                parts.append('#'.join(
                    '第%d集$XMF|%s|%d|h%d' % (k, nm, k, idx) for k in range(1, cnt + 1)))
        else:
            names.append(_XMF_LINES[-1])
            parts.append('#'.join(
                '第%d集$XMF|%s|%d|h0' % (k, nm, k) for k in range(1, eps + 1)))
        xpx = _res.get('xpg') or []
        names.append(_HY_LAB)
        parts.append('#'.join(
            '第%d集$XMF|%s|%d|y' % (k, nm, k) for k in range(1, eps + 1)))
        for label, idx, cnt in xpx:
            names.append(label)
            parts.append('#'.join(
                '第%d集$XMF|%s|%d|x%d' % (k, nm, k, idx) for k in range(1, cnt + 1)))
        item = {'vod_id': 'mg|' + nm, 'vod_name': nm, 'vod_pic': pic,
                'vod_content': '', 'vod_remarks': '%d集' % eps,
                'vod_play_from': '$$$'.join(names),
                'vod_play_url': '$$$'.join(parts)}
        return {'list': [item]}

    def playerContent(self, flag, id, vipFlags):
        try:
            if isinstance(id, str) and id.startswith('MGTV4K|'):
                _p = id.split('|', 3)
                if len(_p) >= 3:
                    _m, _e = _p[1], _p[2]
                    _pg = _p[3] if len(_p) > 3 else ''
                    if not _pg.startswith('http'):
                        _c = _mg_code_by_name(_m)
                        _a = _mg_album_detail(_c) if _c else None
                        if _a:
                            try:
                                _k = int(_e)
                                if 1 <= _k <= len(_a['eps']):
                                    _pg = _a['eps'][_k - 1][1]
                            except Exception:
                                _pg = ''
                    _u = _ox_play(_pg, True) or _ox_play(_pg, False)
                    if not _u:
                        try:
                            _r = _hy_play(_m, _e)
                        except Exception:
                            _r = None
                        if isinstance(_r, dict):
                            _u = str(_r.get('url') or '')
                        elif isinstance(_r, str):
                            _u = _r
                    if _u:
                        return {'parse': 0, 'url': _u, 'header': {
                            'User-Agent': UA, 'Referer': 'https://www.mgtv.com/'}}
                return {'parse': 0, 'url': '', 'header': {'User-Agent': UA}}
        except Exception:
            pass
        try:
            if isinstance(id, str) and id.startswith('MG4K|'):
                _p = id.split('|')
                if len(_p) >= 3:
                    _m, _e = _p[1], _p[2]
                    for _f in (lambda: _hy_play(_m, _e),
                               lambda: _xpg_play(_m, _e, 0),
                               lambda: _jz_play(_m, _e),
                               lambda: _hj_play(_m, _e)):
                        try:
                            _r = _f()
                        except Exception:
                            _r = None
                        if isinstance(_r, dict) and str(_r.get('url') or '').startswith('http'):
                            return _r
                return {'parse': 0, 'url': '', 'header': {'User-Agent': UA}}
        except Exception:
            pass
        try:
            if isinstance(id, str) and id.startswith('XF|'):
                r = _xf_play(flag, id[3:])
                if r:
                    return r
        except Exception:
            pass
        try:
            if isinstance(id, str) and id.startswith('XMF|'):
                _, nm, ep, li = id.split('|', 3)
                r = _xmf_resolve(nm, int(ep), li)
                if r:
                    return r
        except Exception:
            pass
        if isinstance(id, str) and 'mgtv.com/' in id:
            return {'parse': 1, 'url': id, 'header': {'User-Agent': UA}}
        return {'parse': 1, 'url': 'https://www.mgtv.com/', 'header': {'User-Agent': UA}}

    def localProxy(self, param):
        return [404, 'text/plain', b'', {}]

_XF_O_SEARCH = Spider.searchContent


def _xf_patch_search(self, key, quick=False, pg='1'):
    base = {}
    try:
        base = _XF_O_SEARCH(self, key, quick, pg) or {}
    except Exception:
        base = {}
    try:
        if len(base.get('list') or []) < 5:
            extra = _xf_search(key)
            if extra:
                base.setdefault('list', [])
                known = set(str(x.get('vod_name') or '').strip() for x in base['list'])
                for it in extra:
                    nm = str(it.get('vod_name') or '')
                    if nm in known:
                        continue
                    known.add(nm)
                    base['list'].append(it)
                base.setdefault('page', 1)
                base.setdefault('pagecount', 1)
                base.setdefault('limit', 20)
                base.setdefault('total', len(base['list']))
    except Exception:
        pass
    return base


Spider.searchContent = _xf_patch_search

# ---------------------------------------------------------------------------
# 官方弹幕（腾讯源）：按片名+集号取腾讯官方 mfm 弹幕，本机 XML 服务给壳读
# ---------------------------------------------------------------------------
def _dmp_push(u):
    """老壳不读 playerContent.danmaku，走壳本地 9978 接口补推一次（只投递不等）"""
    if not u:
        return
    def _run():
        try:
            import urllib.request as _ur
            from urllib.parse import quote as _q
            q = ('http://127.0.0.1:9978/action?do=refresh&type=danmaku&path='
                 + _q(str(u), safe=''))
            _ur.urlopen(_ur.Request(q, headers={'User-Agent': 'okhttp/3.12.0'}), timeout=1).read()
        except Exception:
            pass
    try:
        import threading as _th
        _th.Thread(target=_run, daemon=True).start()
    except Exception:
        pass

_DMX_SRV = {'port': 0, 'data': {}}
_DMX_CID = {}
_DMX_OUT = {}
_DMX_TX_SEARCH = ('https://pbaccess.video.qq.com/trpc.videosearch.mobile_search.'
                  'MultiTerminalSearch/MbSearch?vplatform=2')
_DMX_TX_DETAIL = 'https://node.video.qq.com/x/api/float_vinfo2?cid='


def _dmx_json(url, body=None, timeout=10):
    import urllib.request as _ur
    data = None
    if body is not None:
        data = json.dumps(body).encode('utf-8')
    req = _ur.Request(url, data=data, headers={
        'User-Agent': 'Mozilla/5.0', 'Referer': 'https://v.qq.com/',
        'Origin': 'https://v.qq.com', 'Content-Type': 'application/json'})
    return json.loads(_ur.urlopen(req, timeout=timeout).read().decode('utf-8', 'replace'))


def _dmx_clean(v):
    return re.sub(r'<[^>]*>', '', str(v or '')).replace('&amp;', '&').strip()


def _dmx_serve():
    if _DMX_SRV['port']:
        return _DMX_SRV['port']
    try:
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class _H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                k = self.path.split('/dm/', 1)[-1].split('.xml')[0]
                x = _DMX_SRV['data'].get(k) or b''
                if not x:
                    self.send_response(404)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'application/xml; charset=utf-8')
                self.send_header('Content-Length', str(len(x)))
                self.end_headers()
                self.wfile.write(x)

        srv = ThreadingHTTPServer(('127.0.0.1', 0), _H)
        _DMX_SRV['port'] = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    except Exception:
        _DMX_SRV['port'] = 0
    return _DMX_SRV['port']


def _dmx_xml(rows):
    out = ['<?xml version="1.0" encoding="UTF-8"?><i><chatid>0</chatid><maxlimit>100000</maxlimit>']
    for sec, txt in rows:
        t = str(txt).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        out.append('<p p="%.2f,1,25,16777215,0,0,0,0">%s</p>' % (float(sec), t))
    out.append('</i>')
    return ''.join(out).encode('utf-8')


def _dmx_vids(name, budget=9.0):
    key = re.sub(r'\s+', '', str(name or ''))
    if not key:
        return []
    hit = _DMX_CID.get(key)
    if hit and hit[1] > time.time():
        return hit[0]
    vids = []
    try:
        body = {"version": "25042201", "clientType": 1, "filterValue": "",
                "uuid": "dmx-%d" % int(time.time()), "retry": 0, "query": name,
                "pagenum": 0, "isPrefetch": True, "pagesize": 30, "queryFrom": 0,
                "searchDatakey": "", "transInfo": "", "isneedQc": True, "preQid": "",
                "adClientInfo": "", "extraInfo": {"isNewMarkLabel": "1",
                "multi_terminal_pc": "1", "themeType": "1", "sugRelatedIds": "{}", "appVersion": ""}}
        p = _dmx_json(_DMX_TX_SEARCH, body, budget)
        best = None
        rows = (((p.get('data') or {}).get('normalList') or {}).get('itemList') or [])
        for r in rows:
            doc = r.get('doc') or {}
            if doc.get('dataType') != 2:
                continue
            cid = str(doc.get('id') or '')
            nm = re.sub(r'\s+', '', _dmx_clean((r.get('videoInfo') or {}).get('title')))
            if not cid or not nm:
                continue
            sc = 2 if nm == key else (1 if (nm in key or (key in nm and len(nm) <= len(key) + 8)) else 0)
            if sc and (best is None or sc > best[0]):
                best = (sc, cid)
        if best:
            d = _dmx_json(_DMX_TX_DETAIL + best[1], None, budget)
            vids = [v for v in ((d.get('c') or {}).get('video_ids') or []) if v]
    except Exception:
        vids = []
    _DMX_CID[key] = (vids, time.time() + 1800)
    return vids


def _dmx_rows(vid, budget=9.0):
    """腾讯官方弹幕全片：/barrage/base 拿分段索引，逐段 /barrage/segment 拉取"""
    if not vid:
        return []
    hit = _DMX_OUT.get(vid)
    if hit and hit[1] > time.time():
        return hit[0]
    import threading
    import urllib.request
    hdr = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://v.qq.com/'}
    segs = []
    try:
        b = json.loads(urllib.request.urlopen(urllib.request.Request(
            'https://dm.video.qq.com/barrage/base/' + vid, headers=hdr), timeout=6
        ).read().decode('utf-8', 'replace'))
        segs = [x.get('segment_name') for x in (b.get('segment_index') or {}).values()
                if isinstance(x, dict) and x.get('segment_name')]
    except Exception:
        segs = []
    got, lock = [], threading.Lock()

    def one(sn):
        try:
            d = json.loads(urllib.request.urlopen(urllib.request.Request(
                'https://dm.video.qq.com/barrage/segment/%s/%s' % (vid, sn), headers=hdr
            ), timeout=7).read().decode('utf-8', 'replace'))
        except Exception:
            return
        cur = []
        for c in (d.get('barrage_list') or []):
            try:
                sec = float(c.get('time_offset') or 0) / 1000.0
            except Exception:
                sec = 0.0
            tx = re.sub(r'\s+', ' ', str(c.get('content') or '')).strip()
            if tx:
                cur.append((sec, tx))
        if cur:
            with lock:
                got.extend(cur)

    pool = []
    for sn in segs:
        t = threading.Thread(target=one, args=(sn,), daemon=True)
        t.start()
        pool.append(t)
        if len(pool) >= 8:
            pool[0].join(7)
            pool = pool[1:]
    for t in pool:
        t.join(7)
    rows = sorted(set(got), key=lambda x: x[0])
    if rows:
        _DMX_OUT[vid] = (rows, time.time() + 1800)
    return rows


def _dmx_danmaku(name, ep):
    nm = str(name or '').strip()
    try:
        n = int(ep)
    except Exception:
        n = 1
    if not nm or n < 1:
        return []
    k = (nm, n)
    hit = _DMX_OUT.get(k)
    if hit and hit[1] > time.time():
        return hit[0]
    dm = []
    try:
        vids = _dmx_vids(nm)
        if vids and n <= len(vids):
            rows = _dmx_rows(vids[n - 1])
            port = _dmx_serve() if rows else 0
            if rows and port:
                key = 'dmx_%s_%d' % (re.sub(r'[^0-9a-zA-Z]', '', nm)[-16:], n)
                _DMX_SRV['data'][key] = _dmx_xml(rows)
                dm = [{'name': '腾讯官方弹幕',
                       'url': 'http://127.0.0.1:%d/dm/%s.xml' % (port, key)}]
    except Exception:
        dm = []
    _DMX_OUT[k] = (dm, time.time() + 1800)
    return dm


_DMX_O_PC = Spider.playerContent


def _pc_with_danmaku(self, flag, id, vipFlags=None):
    res = _DMX_O_PC(self, flag, id, vipFlags)
    try:
        if isinstance(res, dict) and not res.get('danmaku') and isinstance(id, str):
            nm = ep = ''
            if id.startswith('XMF|'):
                p = id.split('|')
                if len(p) >= 3:
                    nm, ep = p[1], p[2]
            elif id.startswith('MGTV4K|'):
                p = id.split('|')
                if len(p) >= 3:
                    nm, ep = p[1], p[2]
            if nm and ep:
                dm = _dmx_danmaku(nm, ep)
                if dm:
                    res['danmaku'] = dm
                    res['danmaku_url'] = dm[0].get('url') or ''
                    _dmp_push(res['danmaku_url'])
    except Exception:
        pass
    return res


Spider.playerContent = _pc_with_danmaku
