# -*- coding: utf-8 -*-
# 4K专区 —— 数据源 fkcms.lyyytv.cn（苹果CMS app 接口）
# 播放：lvdou/云盘链接送本地解析口轮询，得到 baidu.con 加密串后 AES-CBC 解出真直链
import base64
import json
import os
import re
import sys
import tempfile
import threading
import time
import types
import urllib.parse
import urllib.request

_MINO_URL = ('https://gh-proxy.org/https://raw.githubusercontent.com/'
             'gaijinxiang/wmz-five-src/main/src/mino4k.py?v=mn7')
_MINO = {'o': None, 't': 0.0, 'busy': False}
# 四平台官方弹幕模块（腾讯/爱奇艺/优酷/芒果，本机 127.0.0.1 小服务中转）
_DM_SRC_URLS = (
    'https://ghproxy.net/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/dm4k.py?v=dm1',
    'https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/dm4k.py?v=dm1',
    'https://gh-proxy.org/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/dm4k.py?v=dm1',
    'https://cdn.jsdelivr.net/gh/gaijinxiang/wmz-five-src@main/src/dm4k.py',
)
_DM = {'m': None, 't': 0.0, 'busy': False}
_DM_CACHE = os.path.join(tempfile.gettempdir(), 'xmb_dm4k_mod.py')

_HOME = 'http://fkcms.lyyytv.cn'
_API = _HOME + '/api.php/app/'
_UA = 'okhttp/4.12.0'
_PARSE_HOSTS = ['4kzj.lyyytv.cn', 'yjy.lyyytv.cn', 'fys.lyyytv.cn']
_COMBOS = [(0, 10), (1, 12), (0, 9), (1, 9), (2, 16), (0, 8)]
_CLOUD = re.compile(r'(cmecloud\.cn|pan\.wo\.cn|telecomjs\.com|189\.cn|yuntong\.pan\.wo\.cn)$', re.I)
_BAD = re.compile(r'(ydownload\.pan\.wo\.cn|openapi/download)', re.I)
_CACHE = {}


def _req(url, timeout=8, data=None, headers=None):
    h = {'User-Agent': _UA, 'Accept-Encoding': 'identity'}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h)
    return urllib.request.urlopen(r, timeout=timeout).read()


def _get_json(url, timeout=8):
    try:
        return json.loads(_req(url, timeout).decode('utf-8', 'replace'))
    except Exception:
        return {}


def _clean(s):
    s = str(s or '')
    s = re.sub(r'<[^>]+>', '', s)
    return s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"').strip()


# ------------------------------------------------------------------ MINO 兜底
# fkcms 第 2 集起是 lvdou+ 私有密文，任何解析口都解不出（海阔也解不出，
# 它靠 gz70 引擎回落 MINO 同名剧的 4K 直链）。这里做同一件事：
# 详情页追加一条「MINO·4K」线，token 前缀 mn|，播放直接走 MINO。
def _nkey(s):
    return re.sub(r'[\s\u200b-\u200f\ufeff·・:：\-—_《》\"\'“”‘’()（）\[\]]+', '',
                  str(s or '')).lower()


def _mino():
    """懒加载 mino4k.py（远程），失败返回 None；5 分钟内不重复拉"""
    o = _MINO.get('o')
    if o is not None:
        return o
    if _MINO.get('busy'):
        return None
    if time.time() - _MINO.get('t', 0.0) < 300:
        return None
    _MINO['busy'] = True
    try:
        src = _req(_MINO_URL, 25).decode('utf-8', 'replace')
        if 'class Spider' not in src:
            return None
        if 'base.spider' not in sys.modules:
            _bm = types.ModuleType('base')
            _sm = types.ModuleType('base.spider')

            class _BS(object):
                def __init__(self, *a, **k):
                    pass

                def init(self, *a, **k):
                    pass

                def getCache(self, *a, **k):
                    return ''

                def setCache(self, *a, **k):
                    pass
            _sm.Spider = _BS
            _sm.BaseSpider = _BS
            _bm.spider = _sm
            sys.modules.setdefault('base', _bm)
            sys.modules.setdefault('base.spider', _sm)
        ns = {'__name__': 'mino_lite'}
        exec(compile(src, 'mino_lite.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _MINO['o'] = o
        return o
    except Exception:
        _MINO['t'] = time.time()
        return None
    finally:
        _MINO['busy'] = False


def _dmmod():
    """懒加载 dm4k.py（四平台官方弹幕），失败返回 None；5 分钟内不重复拉"""
    m = _DM.get('m')
    if m is not None:
        return m
    if _DM.get('busy') or time.time() - _DM.get('t', 0.0) < 300:
        return None
    _DM['busy'] = True
    src = ''
    try:
        # 先用上次下载到本地的副本，省一次网络
        try:
            src = open(_DM_CACHE, 'r', encoding='utf-8').read()
        except Exception:
            src = ''
        if 'def dm_url' not in src:
            src = ''
            for u in _DM_SRC_URLS:
                try:
                    got = _req(u, 10).decode('utf-8', 'replace')
                except Exception:
                    continue
                if 'def dm_url' in got:
                    src = got
                    try:
                        open(_DM_CACHE, 'w', encoding='utf-8').write(got)
                    except Exception:
                        pass
                    break
        if 'def dm_url' not in src:
            _DM['t'] = time.time()
            return None
        ns = {'__name__': 'dm_lite'}
        exec(compile(src, 'dm_lite.py', 'exec'), ns)
        _DM['m'] = ns
        return ns
    except Exception:
        _DM['t'] = time.time()
        return None
    finally:
        _DM['busy'] = False


def _dm_url_of(name, ep):
    ns = _dmmod()
    if not ns:
        return ''
    try:
        return str(ns['dm_url'](name, ep) or '')
    except Exception:
        return ''


def _dm_warm(name):
    """详情页后台预热弹幕：把剧名+集号的解析提前做好"""
    def _run():
        try:
            ns = _dmmod()
            if ns and name:
                ns['dm_warm'](name)
        except Exception:
            pass
    try:
        threading.Thread(target=_run, daemon=True).start()
    except Exception:
        pass


def _b64d(s):
    try:
        s = str(s or '')
        s += '=' * (-len(s) % 4)
        return base64.urlsafe_b64decode(s.encode('ascii')).decode('utf-8', 'replace')
    except Exception:
        return ''


def _mino_lines(name, year):
    """同名剧的真蓝光4K，返回 [(线路名, '名称$mn|剧名b64|集号|token#...')]"""
    o = _mino()
    if not o or not name:
        return []
    try:
        r = o.searchContent(name) or {}
    except Exception:
        return []
    hits = [x for x in (r.get('list') or []) if x.get('vod_id')]
    if not hits:
        return []
    n0 = _nkey(name)
    hits.sort(key=lambda x: (0 if _nkey(x.get('vod_name')) == n0 else
                             (1 if n0 and n0 in _nkey(x.get('vod_name')) else 2)))
    out = []
    for it in hits[:2]:
        if _nkey(it.get('vod_name')) not in (n0,) and not (n0 and n0 in _nkey(it.get('vod_name'))):
            continue
        try:
            d = o.detailContent([it.get('vod_id')]) or {}
        except Exception:
            continue
        v = (d.get('list') or [{}])[0]
        fs = str(v.get('vod_play_from') or '').split('$$$')
        us = str(v.get('vod_play_url') or '').split('$$$')

        def qs(nm):
            nm = str(nm or '').lower()
            if '4k' not in nm and '2160' not in nm:
                return 0
            # 纯「4K」线给的是 HLS(m3u8)，壳能放；「蓝光4K」给 MKV，很多壳吃不下
            if '蓝光4k' in nm or '4k蓝光' in nm:
                return 2
            return 3
        idx = sorted(range(len(fs)), key=lambda i: (-qs(fs[i]), i))
        idx = [i for i in idx if qs(fs[i]) >= 2][:3]
        if not idx:
            continue
        # 同集把多条候选串起来（|||），播放时优先给 m3u8
        _t64 = base64.urlsafe_b64encode(_clean(name).encode('utf-8')).decode('ascii').rstrip('=')
        per = {}
        order = []
        for i in idx:
            if i >= len(us) or not us[i]:
                continue
            for pos, seg in enumerate(us[i].split('#')):
                if '$' not in seg:
                    continue
                en, tk = seg.split('$', 1)
                if not tk:
                    continue
                _m = re.search(r'\d+', en or '')
                _no = int(_m.group()) if _m else pos + 1
                if _no < 1 or _no > 2000:
                    _no = pos + 1
                if _no not in per:
                    per[_no] = {'name': en or ('第%d集' % (pos + 1)), 'toks': []}
                    order.append(_no)
                per[_no]['toks'].append(tk)
        eps = []
        for _no in order:
            e = per[_no]
            eps.append('%s$mn|%s|%d|%s' % (e['name'], _t64, _no, '|||'.join(e['toks'])))
        if eps:
            out.append(('真蓝光4K', '#'.join(eps)))
            break
        if out:
            break
    return out


def _baidu_decrypt(url):
    """https://baidu.con/<16字节key><base64密文> -> 真直链（AES-128-CBC，iv=key，pkcs7）"""
    u = str(url or '').strip()
    if not u.startswith('https://baidu.con/'):
        return u
    rest = u[len('https://baidu.con/'):]
    if len(rest) <= 16:
        return ''
    key = rest[:16].encode('utf-8')
    try:
        ct = base64.b64decode(rest[16:])
    except Exception:
        return ''
    try:
        from Crypto.Cipher import AES as _AES
        out = _AES.new(key, _AES.MODE_CBC, key).decrypt(ct)
    except Exception:
        try:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
            d = Cipher(algorithms.AES(key), modes.CBC(key)).decryptor()
            out = d.update(ct) + d.finalize()
        except Exception:
            return ''
    if not out:
        return ''
    pad = out[-1]
    if 0 < pad <= 16:
        out = out[:-pad]
    return out.decode('utf-8', 'replace').strip()


def _resolve(raw):
    """按组合顺序试解析口，拿到 baidu.con 后解密；下载中转链接直接跳过"""
    raw = str(raw or '').strip()
    if not raw:
        return ''
    if '|||' in raw:
        for one in raw.split('|||'):
            got = _resolve(one)
            if got:
                return got
        return ''
    if not re.match(r'^https?://', raw) and not raw.startswith('lvdou+'):
        return ''
    if _BAD.search(raw):
        return ''
    key = 'r|' + raw
    hit = _CACHE.get(key)
    if hit and time.time() - hit[1] < 1800:
        return hit[0]
    if re.match(r'^https?://', raw) and _CLOUD.search((urllib.parse.urlparse(raw).netloc or '')):
        _CACHE[key] = (raw, time.time())
        return raw
    quoted = urllib.parse.quote(raw, safe='')
    for hi, pid in _COMBOS:
        if hi >= len(_PARSE_HOSTS):
            continue
        u = 'http://%s/api/index?appid=10001&videoUrl=%s&parsesId=%d' % (_PARSE_HOSTS[hi], quoted, pid)
        try:
            j = _get_json(u, 5)
        except Exception:
            continue
        got = str(j.get('url') or '').strip()
        if not got:
            continue
        got = _baidu_decrypt(got)
        if not got or _BAD.search(got):
            continue
        _CACHE[key] = (got, time.time())
        return got
    return ''


class Spider(object):
    def __init__(self):
        self.extend = ''
        self._cats = []

    def init(self, extend=''):
        self.extend = extend or ''

    def getName(self):
        return '4K专区'

    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return ('.mp4' in u) or ('.m3u8' in u) or ('video_mp4' in u)

    def manualVideoCheck(self):
        return False

    def destroy(self):
        return None

    def action(self, action):
        return ''

    # ---------------- 首页 ----------------
    def homeContent(self, filter=False):
        if not self._cats:
            j = _get_json(_API + 'nav?token=', 10)
            lst = j.get('list') or []
            self._cats = [{'type_id': str(x.get('type_id')), 'type_name': _clean(x.get('type_name'))}
                          for x in lst if x.get('type_id')]
        return {'class': self._cats, 'filters': {}}

    def homeVideoContent(self):
        j = _get_json(_API + 'video?tid=1&pg=1&limit=18', 10)
        return {'list': self._vodlist(j.get('list') or [])}

    # ---------------- 分类 ----------------
    def categoryContent(self, tid, pg, filter=False, extend=None):
        pg = str(pg or 1)
        j = _get_json(_API + 'video?tid=%s&pg=%s&limit=18' % (urllib.parse.quote(str(tid)), pg), 10)
        lst = self._vodlist(j.get('list') or [])
        try:
            total = int(j.get('total') or 0)
        except Exception:
            total = 0
        return {'list': lst, 'page': int(pg), 'pagecount': max(1, int(j.get('pagecount') or 1)),
                'limit': len(lst) or 18, 'total': total or len(lst)}

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick=False, pg='1'):
        j = _get_json(_API + 'search?text=%s&pg=%s' % (urllib.parse.quote(str(key)), str(pg or 1)), 10)
        return {'list': self._vodlist(j.get('list') or [])}

    def _vodlist(self, arr):
        out = []
        for it in arr:
            vid = it.get('vod_id')
            if vid is None:
                continue
            out.append({
                'vod_id': str(vid),
                'vod_name': _clean(it.get('vod_name')),
                'vod_pic': str(it.get('vod_pic') or ''),
                'vod_remarks': _clean(it.get('vod_remarks') or it.get('vod_time') or ''),
                'vod_year': str(it.get('vod_year') or ''),
                'vod_area': _clean(it.get('vod_area') or ''),
            })
        return out

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        vid = str(vid or '').split('|')[-1]
        d = _get_json(_API + 'video_detail?id=%s' % urllib.parse.quote(vid), 12)
        it = d.get('data') or {}
        if not it:
            return {'list': []}
        # 优先用 vod_url_with_player：这是给播放器的完整 http 列表；
        # vod_play_url 除第一集外都是 lvdou+ 加密串，解析口解不出来
        _wp = it.get('vod_url_with_player') or []
        if _wp:
            froms = [_clean(w.get('code') or w.get('name') or '') for w in _wp]
            groups = [str(w.get('url') or '') for w in _wp]
        else:
            froms = str(it.get('vod_play_from') or '').split('$$$')
            groups = str(it.get('vod_play_url') or '').split('$$$')
        nf, nu = [], []
        for a, b in zip(froms, groups):
            if not a or not b:
                continue
            name = _clean(a)
            # qq 线是加密 token，解析口解不出；YD 线解出来是下载中转，都不要
            if 'qq' == name or 'YD' in name:
                continue
            eps = [x for x in b.split('#') if x]
            if not eps:
                continue
            nf.append(name)
            nu.append('#'.join(eps))
        if not nf:
            return {'list': []}
        # 4K(123) 是 8bit HEVC、多数盒子能硬解；4K(BD) 是 10bit HEVC，盒子基本放不动，排到最后
        try:
            _ord = sorted(range(len(nf)), key=lambda i: (2 if 'BD' in nf[i] else (0 if '123' in nf[i] else 1), i))
            nf = [nf[i] for i in _ord]
            nu = [nu[i] for i in _ord]
        except Exception:
            pass
        # 只要真蓝光4K：自家线第 2 集起是 lvdou+ 密文放不了，直接由 MINO 同名剧的真蓝光4K 顶替
        try:
            name = _clean(it.get('vod_name'))
            extra = _mino_lines(name, str(it.get('vod_year') or ''))
            if extra:
                nf = [x[0] for x in extra]
                nu = [x[1] for x in extra]
                _dm_warm(name)
        except Exception:
            pass
        return {'list': [{
            'vod_id': vid,
            'vod_name': _clean(it.get('vod_name')),
            'vod_pic': str(it.get('vod_pic') or ''),
            'vod_year': str(it.get('vod_year') or ''),
            'vod_area': _clean(it.get('vod_area') or ''),
            'vod_remarks': _clean(it.get('vod_remarks') or ''),
            'vod_actor': _clean(it.get('vod_actor') or ''),
            'vod_director': _clean(it.get('vod_director') or ''),
            'vod_content': _clean(it.get('vod_content') or ''),
            'vod_play_from': '$$$'.join(nf),
            'vod_play_url': '$$$'.join(nu),
        }]}

    # ---------------- 播放 ----------------
    def playerContent(self, flag, id, vipFlags=None):
        raw = str(id or '')
        # MINO 线：mn|剧名b64|集号|token
        if 'mn|' in raw:
            parts = raw.split('mn|', 1)[1].split('|', 3)
            title, ep, tok = '', 0, ''
            if len(parts) >= 3:
                title = _b64d(parts[0])
                try:
                    ep = int(parts[1] or 0)
                except Exception:
                    ep = 0
                tok = parts[2] if len(parts) == 3 else '|'.join(parts[2:])
            else:
                tok = parts[-1]
            out = {'parse': 0, 'url': '', 'header': {}}
            o = _mino()
            if o:
                best = ''
                best_hdr = None
                for one in [x for x in tok.split('|||') if x.strip()]:
                    try:
                        r = o.playerContent(flag, one.strip(), None) or {}
                    except Exception:
                        continue
                    u = str(r.get('url') or '')
                    if not u.startswith('http'):
                        continue
                    # m3u8 分片壳最稳，直接就用；mkv 直链先记着当兜底
                    if '.m3u8' in u.split('?')[0]:
                        best, best_hdr = u, (r.get('header') or {'User-Agent': 'okhttp/4.12.0'})
                        break
                    if not best:
                        best, best_hdr = u, (r.get('header') or {'User-Agent': 'okhttp/4.12.0'})
                if best:
                    out = {'parse': 0, 'url': best, 'jx': 0,
                           'header': best_hdr or {'User-Agent': 'okhttp/4.12.0'}}
            # 四平台官方弹幕（腾讯/爱奇艺/优酷/芒果依次兜底）
            if out.get('url') and title and ep:
                try:
                    du = _dm_url_of(title, ep)
                    if du:
                        out['danmaku'] = [{'name': '四大平台弹幕', 'url': du}]
                        out['danmu'] = du
                        out['danmaku_url'] = du
                except Exception:
                    pass
            return out
        url = _resolve(raw)
        if url:
            hdr = {'User-Agent': 'Mozilla/5.0'}
            # 这些直链其实是 MKV 封装（服务器谎报 mp4），标一下格式免得播放器按 mp4 解失败
            return {'parse': 0, 'url': url, 'header': hdr, 'jx': 0, 'format': 'video/x-matroska'}
        return {'parse': 0, 'url': '', 'header': {}}
