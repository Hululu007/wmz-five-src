# -*- coding: utf-8 -*-
# 4K专区 —— 数据源 fkcms.lyyytv.cn（苹果CMS app 接口）
# 播放：lvdou/云盘链接送本地解析口轮询，得到 baidu.con 加密串后 AES-CBC 解出真直链
import base64
import json
import re
import time
import urllib.parse
import urllib.request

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
        url = _resolve(raw)
        if url:
            hdr = {'User-Agent': 'Mozilla/5.0'}
            # 这些直链其实是 MKV 封装（服务器谎报 mp4），标一下格式免得播放器按 mp4 解失败
            return {'parse': 0, 'url': url, 'header': hdr, 'jx': 0, 'format': 'video/x-matroska'}
        return {'parse': 0, 'url': '', 'header': {}}
