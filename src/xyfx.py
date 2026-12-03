# -*- coding: utf-8 -*-
"""新云帧享（白云视频 com.baiyunvideo.app）——首页/分类/搜索/详情/播放
接口来自「新云帧享」海阔规则 v86：
  /cache/channel/首页.json          首页分组（明文 JSON）
  /cache/zhaopian/<类型>/<分类>/<地区>/<年份>/<排序>/<页>.json   分类（AES-GCM）
  /vc/api/search/<关键词>/1.json    搜索（明文 JSON）
  /cache/videos/<id//1000>/<id>.json?version=1&baoming=&channel=1000  详情（AES-GCM）
播放：详情里的 ji 令牌 → 设备态取直链
"""
import base64, hashlib, json, os, random, re, tempfile, threading, time, zlib
import urllib.parse
from urllib.parse import quote
import requests

UA = ('Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0.0.0 Mobile Safari/537.36')
_YF_HOST = 'https://js.trgfd.cn'
_YF_PKG = 'com.baiyunvideo.app'
_YF_VER = '3.4.0'
_YF_CH = 'fenxiang'
_YF_MODEL = 'Redmi Note 12'
_YF_VUK_KEY = 'uiju6talkolp98lll7VH7yuDxih7ujh'
_YF_KEYS = ('JPT5fjptd0qi1TZZxu53cA7XI2TvQkol',\
            'qvn1u7FCfu8uao9oi80i8uVHVS8Dxih7',\
            '8uiju6talkolp98lll7VH7yuDxih7ujh')
_YF_UA = {'User-Agent': 'okhttp/4.12.0',\
          'Accept': 'application/json, text/plain, */*'}
_YF_CACHE = {}
_YF_DEV = {'b': '', 'uid': 0, 'ndev': '', 'dc': '', 'at': 0}
\
_YF_GATE = {'at': 0}
\
\
def _yf_gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = ((a << 1) & 0xFF) ^ (0x1B if hi else 0)
        b >>= 1
    return p
def _yf_sbox():
    box = []
    for i in range(256):
        inv = 0
        if i:
            for j in range(1, 256):
                if _yf_gmul(i, j) == 1:
                    inv = j
                    break
        v = inv
        s_ = v ^ (((v << 1) | (v >> 7)) & 0xFF)
        s_ ^= (((v << 2) | (v >> 6)) & 0xFF)
        s_ ^= (((v << 3) | (v >> 5)) & 0xFF)
        s_ ^= (((v << 4) | (v >> 4)) & 0xFF)
        s_ ^= 0x63
        box.append(s_ & 0xFF)
    return box
_YF_SBOX = None
\
\
class _YFAES256(object):
    """AES-256 ECB 单块（只为 CTR 服务）"""
    \
    def __init__(self, key):
        self.rk = self._expand(key)
    def _expand(self, key):
        nk, nr = 8, 14
        w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
        rcon = 1
        for i in range(nk, 4 * (nr + 1)):
            t = list(w[i - 1])
            if i % nk == 0:
                t = t[1:] + t[:1]
                t = [_YF_SBOX[x] for x in t]
                t[0] ^= rcon
                rcon = ((rcon << 1) ^ 0x1B) & 0xFF if rcon & 0x80 else (rcon << 1) & 0xFF
            elif i % nk == 4:
                t = [_YF_SBOX[x] for x in t]
            w.append([w[i - nk][j] ^ t[j] for j in range(4)])
        return w
    def enc(self, block):
        s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
        self._ark(s, 0)
        for rnd in range(1, 14):
            self._sub(s) 
            self._shift(s)
            self._mix(s)
            self._ark(s, rnd)
        self._sub(s)
        self._shift(s)
        self._ark(s, 14)
        return bytes(s[r][c] for c in range(4) for r in range(4))
    def _ark(self, s, rnd):
        for c in range(4):
            w = self.rk[rnd * 4 + c]
            for r in range(4):
                s[r][c] ^= w[r]
    def _sub(self, s):
        for r in range(4):
            for c in range(4):
                s[r][c] = _YF_SBOX[s[r][c]]
    def _shift(self, s):
        for r in range(1, 4):
            s[r] = s[r][r:] + s[r][:r]
    def _mix(self, s):
        for c in range(4):
            a = [s[r][c] for r in range(4)]
            s[0][c] = _yf_gmul(a[0], 2) ^ _yf_gmul(a[1], 3) ^ a[2] ^ a[3]
            s[1][c] = a[0] ^ _yf_gmul(a[1], 2) ^ _yf_gmul(a[2], 3) ^ a[3]
            s[2][c] = a[0] ^ a[1] ^ _yf_gmul(a[2], 2) ^ _yf_gmul(a[3], 3)
            s[3][c] = _yf_gmul(a[0], 3) ^ a[1] ^ a[2] ^ _yf_gmul(a[3], 2)
def _yf_ctr(key, iv, ct):
    aes = _YFAES256(key)
    out = bytearray()
    ctr = (int.from_bytes(iv, 'big') << 32) | 0x00000002
    for off in range(0, len(ct), 16):
        ks = aes.enc(ctr.to_bytes(16, 'big'))
        out.extend(bytes(x ^ y for x, y in zip(ct[off:off + 16], ks)))
        ctr += 1
    return bytes(out)
def _yf_dec(txt):
    """站点的加密体：plain JSON 直接回，密文走 AES-256-GCM 的 CTR 段"""
    global _YF_SBOX
    t = str(txt or '').strip()
    if not t:
        return ''
    if t[0] in '{[':
        return t
    if _YF_SBOX is None:
        _YF_SBOX = _yf_sbox()
    try:
        import base64 as _b64
        raw = _b64.b64decode(t + '=' * (-len(t) % 4))
    except Exception:
        return ''
    if len(raw) < 29:
        return ''
    iv, ct = raw[:12], raw[12:-16]
    for k in _YF_KEYS:
        try:
            p = _yf_ctr(k.encode(), iv, ct).decode('utf-8', 'replace')
        except Exception:
            continue
        if p.lstrip()[:1] in ('{', '['):
            return p
    return ''
def _yf_req(path, headers=None, post=None, timeout=9.0):
    import requests
    h = dict(_YF_UA)
    if headers:
        h.update(headers)
    url = path if path.startswith('http') else _YF_HOST + path
    try:
        if post is None:
            r = requests.get(url, headers=h, timeout=timeout, verify=False)
        else:
            import json as _js
            _h = dict(h)
            _h['Content-Type'] = 'application/json; charset=utf-8'
            r = requests.post(url, data=_js.dumps(post).encode(), headers=_h,\
                              timeout=timeout, verify=False)
        return r.text
    except Exception:
        return ''
def _yf_dev(force=False):
    """设备注册：拿 b / uid / newDeviceCode（不注册播不了）"""
    now = time.time()
    if not force and _YF_DEV.get('b') and now - _YF_DEV.get('at', 0) < 3600:
        return _YF_DEV
    import hashlib as _hl
    import os as _os
    \
\
    if force or not _YF_DEV.get('dc'):
        dc = _hl.md5(_os.urandom(16)).hexdigest()[:16]
    else:
        dc = _YF_DEV['dc']
    txt = _yf_req('/vc/api/device/isnew', post={\
        'packageName': _YF_PKG, 'baoming': _YF_PKG, 'version': _YF_VER,\
        'channel': _YF_CH, 'uid': 0, 'modelName': _YF_MODEL, 'isOld000': 0,\
        'deviceCode': dc, 'newDeviceCode': ''})
    j = {}
    try:
        j = json.loads(_yf_dec(txt) or '{}')
    except Exception:
        j = {}
    d = j.get('data') or {}
    if d.get('b'):
        _YF_DEV.update({'b': str(d['b']), 'uid': d.get('uid') or 0,\
                        'ndev': str(d.get('newDeviceCode') or ''), 'dc': dc,\
                        'at': now})
    return _YF_DEV
def _yf_unlock():
    """广告解锁：不做这一步 playurl 只回片头广告（hao.trgfd.cn/66.m3u8）"""
    dev = _yf_dev()
    if not dev.get('b'):
        return False
    if dev.get('unlock_at') and time.time() - dev['unlock_at'] < 3600:
        return True
    base = {'baoming': _YF_PKG, 'packageName': _YF_PKG, 'version': _YF_VER,\
            'channel': _YF_CH, 'uid': dev.get('uid') or 0,\
            'deviceCode': dev.get('dc', ''), 'newDeviceCode': dev.get('ndev', ''),\
            'b': dev.get('b', ''), 'androidId': dev.get('dc', ''),\
            'modelName': _YF_MODEL}
    try:
        _yf_req('/vc/api/getadjson', post=base)
        for _w in ('show', 'clicked', 'closed'):
            _bb = dict(base)
            _bb['dongzhuo'] = _w
            _yf_req('/vc/api/addadian', post=_bb)
        for _s in (0, 1):
            _yf_req('/vc/api/tongjiguanggao', post={\
                'uid': dev.get('uid') or 0, 'androidId': dev.get('dc', ''),\
                'newDeviceCode': dev.get('ndev', ''), 'b': dev.get('b', ''),\
                'leixing': 1, 'baoming': _YF_PKG, 'channel': _YF_CH,\
                'version': _YF_VER, 'shiji': _s})
        dev['unlock_at'] = time.time()
        return True
    except Exception:
        return False
def _yf_is_ad(u):
    """广告/片头 CDN 判死"""
    s = str(u or '')
    return any(k in s for k in ('hao.trgfd.cn', '/66.m3u8', 'static.shihuocdn.cn',\
                                'advert', '/ad/', 'piantou'))
_YF_DISK = [None]
def _yf_disk_load():
    if _YF_DISK[0] is not None:
        return _YF_DISK[0]
    _YF_DISK[0] = {}
    try:
        import tempfile as _tf
        p = os.path.join(_tf.gettempdir(), 'xmb_yf_cache.json')
        _YF_DISK[0] = {'p': p}
        if os.path.exists(p):
            js = json.load(open(p, encoding='utf-8'))
            for k, v in (js or {}).items():
                try:
                    _YF_CACHE[k] = (float(v[0]), v[1])
                except Exception:
                    pass
    except Exception:
        pass
    return _YF_DISK[0]
def _yf_disk_save():
    try:
        info = _yf_disk_load()
        p = (info or {}).get('p')
        if not p:
            return
        out = {}
        for k, v in list(_YF_CACHE.items()):
            try:
                if time.time() - float(v[0]) < 86400 * 7:
                    out[k] = [float(v[0]), v[1]]
            except Exception:
                pass
        json.dump(out, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
    except Exception:
        pass
def _yf_search(name, budget=9.0):
    _yf_disk_load()
    t = time.time()
    key = 's|' + str(name)
    hit = _YF_CACHE.get(key)
    if hit and time.time() - hit[0] < 900:
        return hit[1]
    txt = _yf_req('/vc/api/search/%s/1.json' % quote(str(name)), timeout=budget)
    out = []
    try:
        for x in (json.loads(_yf_dec(txt) or '[]') or []):
            if not isinstance(x, dict):
                continue
            out.append({'id': str(x.get('videoId') or ''),\
                        'name': str(x.get('videoName') or ''),\
                        'pic': str(x.get('fengmiantu') or '')})
    except Exception:
        out = []
    _YF_CACHE[key] = (time.time(), out)
    if out:
        _yf_disk_save()
    return out
def _yf_pick(name):
    nm = str(name or '').strip()
    if not nm:
        return None
    cands = []
    seen = set()
    for q in _yf_queries(nm):
        for x in (_yf_search(q) or []):
            k = x['id']
            if k in seen:
                continue
            seen.add(k)
            cands.append(x)
        if cands:
            for x in cands:
                if x['name'].strip() == nm:
                    return x
            break
    if not cands:
        return None
    _nm2 = re.sub(r'[^0-9a-zA-Z\u4e00-\u9fa5]', '', nm)
    def _sc(x):
        t = re.sub(r'[^0-9a-zA-Z\u4e00-\u9fa5]', '', str(x.get('name') or ''))
        if not t:
            return 0
        if t == _nm2:
            return 100
        if _nm2 in t or t in _nm2:
            return 60 + min(len(t), len(_nm2))
        c = 0
        for a, b in zip(_nm2, t):
            if a != b:
                break
            c += 1
        return c
    return max(cands, key=_sc)
def _yf_queries(nm):
    out = [nm]
    t = re.sub(r'([（(][^)）]*[)）]|【[^】]*】|\[[^\]]*\])', '', nm).strip()
    t = re.sub(r'第[一二三四五六七八九十\d]+季', '', t).strip()
    t = re.sub(r'(全\s*\d+\s*集|更至\s*\d+\s*集|\d+\s*集全|4K|60帧|国语|中字)', '', t, flags=re.I).strip(' -')
    for x in (t, re.split(r'之|：|:|·|\s', t)[0].strip()):
        if x and x not in out:
            out.append(x)
    for L in (8, 6, 4):
        if len(t) > L and t[:L] not in out:
            out.append(t[:L])
    return out
def _yf_eps(sid):
    """详情 → [(集名, ji)]"""
    _yf_disk_load()
    key = 'd|' + str(sid)
    hit = _YF_CACHE.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    txt = ''
    for _u in ('/cache/videos/%d/%s.json?version=%s&baoming=&channel=%s'
               % (int(sid) // 1000, sid, _YF_VER, _YF_CH),
               '/cache/videos/%d/%s.json' % (int(sid) // 1000, sid)):
        try:
            txt = _yf_req(_u, timeout=6.0)
        except Exception:
            txt = ''
        if txt and not str(txt).lstrip().startswith('<'):
            break
    eps = []
    try:
        j = json.loads(_yf_dec(txt) or '{}')
        pl = j.get('playUrlList') or []
        for i, e in enumerate(pl):
            if not isinstance(e, dict):
                continue
            nm = str(e.get('name') or '').strip() or str(i + 1)
            if nm.isdigit():
                nm = '第%s集' % nm
            eps.append((nm, e.get('ji', '')))
    except Exception:
        eps = []
    _YF_CACHE[key] = (time.time(), eps)
    if eps:
        _yf_disk_save()
    return eps
def _yf_play(sid, idx, ji, retry=False):
    """取直链：vuk 头 + 设备态，t/y/isjiid 四组参数降级"""
    import hashlib as _hl
    dev = _yf_dev()
    if not dev.get('b'):
        return ''
    key = 'p|%s|%s|%s' % (sid, idx, ji)
    hit = _YF_CACHE.get(key)
    if hit and time.time() - hit[0] < 1500:
        return hit[1]
    _yf_unlock()
    vuk = _hl.md5(('%s8%s' % (sid, _YF_VUK_KEY)).encode()).hexdigest()
    combos = ((0, 0, 1), (2, 0, 1), (0, 1, 1), (0, 0, 0))
    for t_, y_, isj in combos:
        q = ('/vc/api/video/playurl?sid=%s&ji=%s&jiIndex=%s&t=%d&y=%d&isjiid=%d'\
             '&androidId=%s&modelName=%s&newDeviceCode=%s&b=%s&version=%s&baoming=%s&channel=%s'\
             % (sid, quote(str(ji if ji not in ('', None) else idx)), idx, t_, y_, isj,\
                dev.get('dc', ''), quote(_YF_MODEL), quote(dev.get('ndev', '')),\
                quote(dev.get('b', '')), _YF_VER, _YF_PKG, _YF_CH))
        txt = _yf_req(q, headers={'vuk': vuk}, timeout=10.0)
        try:
            j = json.loads(_yf_dec(txt) or '{}')
        except Exception:
            j = {}
        d = j.get('data') or {}
        \
        if not isinstance(d.get('urlarr'), list) and _yf_is_ad(d.get('url')):
            _YF_GATE['at'] = time.time()
        cand = []
        arr = d.get('urlarr')
        if isinstance(arr, list):
            cand += [str(x) for x in arr if x]
        for k2 in ('url', 'm3u8', 'playUrl'):
            if d.get(k2):
                cand.append(str(d[k2]))
        https = [u for u in cand if u.lower().startswith('https://') and not _yf_is_ad(u)]
        http = [u for u in cand if u.lower().startswith('http://') and not _yf_is_ad(u)]
        for u in https + http:
            _YF_CACHE[key] = (time.time(), u)
            return u
    if not retry:
        _yf_dev(force=True)
        return _yf_play(sid, idx, ji, retry=True)
    return ''
def _yf_line(name, budget=10.0):
    """剧名 → 一条 云帧享·4K 线（29 集整）"""
    nm = str(name or '').strip()
    if not nm:
        return None
    x = _yf_pick(nm)
    if not x:
        return None
    eps = _yf_eps(x['id'])
    if not eps:
        return None
    items = []
    for i, (lab, ji) in enumerate(eps):
        items.append('%s$yfx:%s_%d_%s' % (lab, x['id'], i, ji))
    return ('云帧享·4K·%d集·v5' % len(eps), '#'.join(items), x)
_TYPES = ['剧集', '电影', '短剧', '动漫', '少儿', '纪录片']
_HOME_CACHE_ITEMS = {'items': []}
def _cat(name):
    return urllib.parse.quote(str(name or '全部'))

def _mk(it):
    return {
        'vod_id': str(it.get('videoId') or ''),
        'vod_name': str(it.get('videoName') or ''),
        'vod_pic': str(it.get('fengmiantu') or it.get('dahengtu') or ''),
        'vod_remarks': str(it.get('newchapter') or it.get('serialDesc') or ''),
        'vod_year': str(it.get('year') or ''),
        'vod_area': str(it.get('region') or ''),
        'vod_actor': str(it.get('actor') or it.get('yanyuan') or ''),
        'vod_content': str(it.get('blurb') or it.get('shortBlurb') or ''),
        'type_name': str(it.get('typeName') or ''),
    }

class Spider(object):
    def __init__(self):
        self.extend = ''
    def init(self, extend=''):
        self.extend = extend or ''
    def getName(self):
        return '新云帧享'
    def homeContent(self, filter=True):
        classes = [{'type_id': t, 'type_name': t} for t in _TYPES]
        vods = []
        try:
            r = requests.get(_YF_HOST + '/cache/channel/' + _cat('首页') + '.json',
                             headers=_YF_UA, timeout=10)
            js = r.json()
        except Exception:
            js = []
        for g in (js or []):
            if not isinstance(g, dict):
                continue
            if str(g.get('mokuaiming') or '') == '轮播图':
                continue
            for it in (g.get('data') or []):
                if isinstance(it, dict) and it.get('videoId'):
                    vods.append(_mk(it))
        _HOME_CACHE_ITEMS['items'] = vods
        return {'class': classes, 'list': vods, 'filters': {}}
    def homeVideoContent(self):
        return {'list': self.homeContent(True)['list'][:30]}
    def categoryContent(self, tid, pg='1', filter=True, extend=None):
        pg = int(pg) if str(pg).isdigit() else 1
        t = str(tid or '剧集')
        if t not in _TYPES:
            t = '剧集'
        url = '%s/cache/zhaopian/%s/%s/%s/%s/%s/%d.json' % (
            _YF_HOST, _cat(t), _cat('全部'), _cat('全部'), _cat('全部'), _cat('最新'), pg)
        try:
            r = requests.get(url, headers=_YF_UA, timeout=10)
            js = json.loads(_yf_dec(r.text) or '[]')
        except Exception:
            js = []
        vods = [_mk(x) for x in (js or []) if isinstance(x, dict)]
        return {'list': vods, 'page': pg, 'pagecount': pg + 1,
                'limit': 21, 'total': 999999}
    def detailContent(self, ids):
        vid = str((ids or [''])[0]).split('|')[-1]
        if not vid.isdigit():
            return {'list': []}
        x = {'id': vid, 'name': ''}
        eps = _yf_eps(vid)
        try:
            txt = _yf_req('/cache/videos/%d/%s.json?version=%s&baoming=%s&channel=%s'
                          % (int(vid) // 1000, vid, _YF_VER, _YF_PKG, _YF_CH))
            d = json.loads(_yf_dec(txt) or '{}')
        except Exception:
            d = {}
        name = str(d.get('videoName') or d.get('name') or vid)
        play = ''
        if eps:
            play = '#'.join('%s$yfx:%s_%d_%s' % (lb, vid, i, ji) for i, (lb, ji) in enumerate(eps))
        froms = '云帧享·4K·%d集' % len(eps) if eps else '云帧享·暂无'
        return {'list': [{
            'vod_id': vid, 'vod_name': name,
            'vod_pic': str(d.get('fengmiantu') or ''),
            'vod_remarks': str(d.get('remarks') or d.get('serialDesc') or ''),
            'vod_year': str(d.get('year') or ''), 'vod_area': str(d.get('region') or ''),
            'vod_actor': str(d.get('actor') or ''), 'vod_content': str(d.get('blurb') or ''),
            'vod_play_from': froms, 'vod_play_url': play}]}
    def searchContent(self, key, quick=True, pg='1'):
        kw = str(key or '').strip()
        xs = []
        for i in range(3):
            try:
                xs = _yf_search(kw) or []
            except Exception:
                xs = []
            if xs:
                break
            time.sleep(0.6 + i * 0.6)
        out = []
        for x in xs:
            out.append(_mk({'videoId': x.get('id'), 'videoName': x.get('name'),
                            'fengmiantu': x.get('pic')}))
        if not out:
            try:
                for it in (_HOME_CACHE_ITEMS.get('items') or []):
                    if kw and kw in str(it.get('vod_name') or ''):
                        out.append(_mk({'videoId': it.get('vod_id'),
                                        'videoName': it.get('vod_name'),
                                        'fengmiantu': it.get('vod_pic'),
                                        'newchapter': it.get('vod_remarks')}))
            except Exception:
                pass
        return {'list': out, 'page': 1, 'pagecount': 1, 'limit': len(out), 'total': len(out)}
    def playerContent(self, flag, id, vipFlags=None):
        s = str(id or '')
        tok = s[4:] if s.startswith('yfx:') else s
        p = tok.split('_')
        if len(p) >= 3:
            try:
                u = _yf_play(p[0], int(p[1]), p[2])
            except Exception:
                u = ''
            if u:
                return {'parse': 0, 'jx': 0, 'url': u,
                        'header': {'User-Agent': 'okhttp/4.12.0', 'Referer': _YF_HOST + '/'}}
        return {'parse': 0, 'jx': 0, 'url': '', 'msg': '云帧享这条没取到流'}
