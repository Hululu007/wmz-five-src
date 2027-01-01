# -*- coding: utf-8 -*-
# 洛雪TV（tv.lxyy.club）
# 首页/分类/元数据：站内 TMDB 代理 /api/tmdb.php?path=
# 搜索：/list.php?t=关键词（SSE 流，需过站内 LocalHumanGate 的 PoW 人机验证）
# 详情/播放：/go.php?k=&g= → 302 到夸克/UC 分享页 → 免登录直取（rich_text → video preview → file/download）
import sys
import re
import json
import time
import base64
import hashlib
import threading
from urllib.parse import quote, unquote

import requests

sys.path.append('..')
try:
    from base.spider import Spider
except Exception:
    class Spider(object):
        def init(self, extend=""):
            pass

HOST = 'https://tv.lxyy.club'
UA = ('Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36')
GUEST_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
UC_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
         'uc-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 '
         'Safari/537.36 Channel/pckk_other_ch')
IMG = 'https://image.tmdb.org/t/p/w342'
VIDEO_EXT = ('.mp4', '.mkv', '.m3u8', '.ts', '.iso', '.rmvb', '.avi', '.mov',
             '.mpeg', '.mpg', '.wmv', '.3gp', '.asf', '.m4v', '.flv', '.webm')

NAME = '洛雪TV'

CATS = [
    ('movie_cn', '电影', 'discover/movie',
     {'with_original_language': 'zh', 'with_origin_country': 'CN', 'region': 'CN',
      'sort_by': 'primary_release_date.desc', 'include_adult': 'false', 'primary_release_date_lte': 'today'}),
    ('tv_cn', '剧集', 'discover/tv',
     {'with_original_language': 'zh', 'with_origin_country': 'CN',
      'sort_by': 'first_air_date.desc', 'include_null_first_air_dates': 'false', 'first_air_date_lte': 'today'}),
    ('anime_cn', '国漫', 'discover/tv',
     {'with_genres': '16', 'with_original_language': 'zh', 'with_origin_country': 'CN',
      'sort_by': 'popularity.desc'}),
    ('us_tv', '美剧', 'discover/tv',
     {'with_original_language': 'en', 'with_origin_country': 'US', 'sort_by': 'popularity.desc'}),
    ('jp_anime', '日漫', 'discover/tv',
     {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'}),
    ('kr_tv', '韩剧', 'discover/tv',
     {'with_original_language': 'ko', 'with_origin_country': 'KR', 'sort_by': 'popularity.desc'}),
    ('movie_anim', '动画电影', 'discover/movie',
     {'with_genres': '16', 'sort_by': 'popularity.desc'}),
    ('tv_hot', '热播剧', 'discover/tv',
     {'sort_by': 'popularity.desc'}),
]


def _b(s):
    return base64.urlsafe_b64encode(str(s or '').encode('utf-8')).decode('ascii').rstrip('=')


def _ub(s):
    s = str(s or '')
    try:
        return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4)).decode('utf-8', 'ignore')
    except Exception:
        return ''


def _clean(s):
    s = re.sub(r'<[^>]+>', '', str(s or ''))
    s = s.replace('&amp;', '&').replace('&quot;', '"').replace('&#39;', "'").replace('&nbsp;', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def _ep_no(name):
    """从文件名里取集号：SxxExx > EPxx > 第x集 > 末尾数字"""
    n = str(name or '')
    m = re.search(r'[Ss](\d{1,2})\s*[Ee][Pp]?(\d{1,4})', n)
    if m:
        return int(m.group(2))
    m = re.search(r'(?:^|[^A-Za-z])(?:EP?|E)(\d{1,4})(?![0-9A-Za-z])', n, re.I)
    if m:
        return int(m.group(1))
    m = re.search(r'第\s*(\d{1,4})\s*[集话話期]', n)
    if m:
        return int(m.group(1))
    m = re.findall(r'(?<![0-9A-Za-z])(\d{1,4})(?![0-9A-Za-z])', n)
    for x in reversed(m):
        v = int(x)
        if 0 < v <= 2000:
            return v
    return 9999


def _ep_key(name):
    return (_ep_no(name), str(name or ''))


def _ep_title(name, idx):
    n = re.sub(r'\.(mp4|mkv|m3u8|ts|iso|rmvb|avi|mov|flv|wmv|m4v|webm)$', '', str(name or ''), flags=re.I)
    n = _clean(n)
    if not n:
        return '第%d集' % idx
    if re.fullmatch(r'\d{1,4}', n):
        return '第%d集' % int(n)
    no = _ep_no(n)
    if no != 9999:
        tail = re.sub(r'^.*?(?:[Ss]\d{1,2}\s*[Ee][Pp]?\d{1,4}|(?:EP?|E)\d{1,4}|第\s*\d{1,4}\s*[集话話期]|(?<![0-9A-Za-z])\d{1,4}(?![0-9A-Za-z]))', '', n).strip(' .-_')
        if tail and len(tail) <= 14:
            return '第%d集 %s' % (no, tail)
        return '第%d集' % no
    return n[:36]


class _Pan(object):
    """夸克 / UC 免登录直取"""

    CFG = {
        'quark': {
            'api': 'https://drive-pc.quark.cn/1/clouddrive',
            'ref': 'https://pan.quark.cn',
            'rich': 'https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview',
            'preview': [('https://drive.quark.cn/1/clouddrive', 'h5', 'https://vt.quark.cn'),
                        ('https://drive-pc.quark.cn/1/clouddrive', 'pc', 'https://pan.quark.cn'),
                        ('https://drive-h.quark.cn/1/clouddrive', 'h5', 'https://pan.quark.cn')],
            'cdnh': {'User-Agent': GUEST_UA, 'Accept': '*/*', 'Accept-Encoding': 'identity'},
        },
        'uc': {
            'api': 'https://pc-api.uc.cn/1/clouddrive',
            'ref': 'https://drive.uc.cn',
            'rich': 'https://pc-api.uc.cn/1/clouddrive/share/sharepage/rich_text/preview',
            'preview': [('https://pc-api.uc.cn/1/clouddrive', 'pc', 'https://drive.uc.cn'),
                        ('https://pc-api.uc.cn/1/clouddrive', 'h5', 'https://drive.uc.cn')],
            'cdnh': {'User-Agent': UC_UA, 'Accept': '*/*', 'Accept-Encoding': 'identity'},
        },
    }

    def __init__(self, kind):
        self.kind = kind if kind in self.CFG else 'quark'
        self.cfg = self.CFG[self.kind]
        self.api = self.cfg['api']
        self.ref = self.cfg['ref']
        self.s = requests.Session()
        self.s.headers.update({'User-Agent': GUEST_UA, 'Referer': self.ref + '/',
                               'Accept': 'application/json, text/plain, */*'})
        self._st = {}

    @staticmethod
    def pwd_id(url):
        m = re.search(r'/(?:s|list/share)/([0-9A-Za-z_-]+)', str(url or ''))
        if m:
            return m.group(1)
        m = re.search(r'[?&]pwd_id=([0-9A-Za-z_-]+)', str(url or ''))
        return m.group(1) if m else ''

    @staticmethod
    def passcode(url):
        m = re.search(r'(?:pwd|passcode|code)=([0-9A-Za-z]{4})', str(url or ''))
        return m.group(1) if m else ''

    def _post(self, url, body, extra=None, timeout=15):
        h = {'User-Agent': GUEST_UA, 'Content-Type': 'application/json; charset=utf-8',
             'Referer': self.ref + '/', 'Accept': 'application/json, text/plain, */*'}
        if extra:
            h.update(extra)
        try:
            r = self.s.post(url, data=json.dumps(body), headers=h, timeout=timeout)
            return json.loads(r.text or '{}')
        except Exception:
            return {}

    def _get(self, url, params=None, extra=None, timeout=15):
        h = {'User-Agent': GUEST_UA, 'Accept': 'application/json, text/plain, */*',
             'Referer': self.ref + '/'}
        if extra:
            h.update(extra)
        try:
            r = self.s.get(url, params=params, headers=h, timeout=timeout)
            if 'text/html' in (r.headers.get('Content-Type') or '').lower():
                return {}
            return json.loads(r.text or '{}')
        except Exception:
            return {}

    def token(self, pid, pc=''):
        if self._st.get(pid):
            return self._st[pid]
        j = self._post('%s/share/sharepage/token?__t=%d' % (self.api, int(time.time() * 1000)),
                       {'pwd_id': pid, 'passcode': pc or ''})
        st = ((j.get('data') or {}).get('stoken') or '') if j.get('code') == 0 else ''
        if st:
            self._st[pid] = st
        return st

    def _detail(self, pid, st, pdir='0', page=1, ptok=''):
        params = {'pr': 'ucpro', 'fr': 'pc', 'pwd_id': pid, 'stoken': st,
                  'pdir_fid': pdir, 'force': 0, '_fetch_banner': 0, '_fetch_share': 0,
                  '_fetch_total': 1, '_sort': 'file_type:asc,file_name:asc',
                  'share_fid_token': ptok or '', '_page': page, '_size': 100}
        return self._get(self.api + '/share/sharepage/detail', params=params)

    def walk(self, pid, st, pdir='0', depth=0, out=None, ptok='', cap=800):
        out = [] if out is None else out
        if depth > 8 or len(out) >= cap:
            return out
        page = 1
        while page <= 20 and len(out) < cap:
            j = self._detail(pid, st, pdir, page, ptok)
            if j.get('code') != 0:
                break
            items = (j.get('data') or {}).get('list') or []
            if not items:
                break
            for it in items:
                nm = it.get('file_name') or ''
                if it.get('dir') or it.get('file_type') == 0:
                    self.walk(pid, st, str(it.get('fid') or ''), depth + 1, out,
                              it.get('share_fid_token') or '', cap)
                elif nm.lower().endswith(VIDEO_EXT):
                    out.append({'name': nm, 'fid': str(it.get('fid') or ''),
                                'tok': it.get('share_fid_token') or it.get('fid_token') or ''})
                if len(out) >= cap:
                    break
            meta = j.get('metadata') or {}
            size = int(meta.get('_size') or 100)
            total = int(meta.get('_total') or len(items))
            if len(items) < size or page * size >= total:
                break
            page += 1
        return out

    @staticmethod
    def _urls(data):
        if isinstance(data, dict):
            for v in data.values():
                for x in _Pan._urls(v):
                    yield x
        elif isinstance(data, list):
            for v in data:
                for x in _Pan._urls(v):
                    yield x
        elif isinstance(data, str) and data.startswith('http'):
            yield data

    def rich(self, pid, st, fid, ftok):
        j = self._get(self.cfg['rich'],
                      {'fid': fid, 'fid_token': ftok, 'fr': 'h5', 'pr': 'ucpro',
                       'pwd_id': pid, 'stoken': st},
                      extra={'Referer': self.ref + '/', 'Origin': self.ref,
                             'x-clouddrive-st': 'null'})
        if j.get('code') == 0:
            return ((j.get('data') or {}).get('download_url') or '')
        return ''

    def preview(self, pid, st, fid, ftok):
        fb = ''
        for base, fr, site in self.cfg['preview']:
            j = self._get(base + '/share/sharepage/video/preview',
                          {'fid': fid, 'fid_token': ftok, 'fr': fr, 'pr': 'ucpro',
                           'pwd_id': pid, 'stoken': st,
                           'resolution': 'low,normal,high,super,2k,4k',
                           'supports': 'fmp4,m3u8,dolby_vision'},
                          extra={'Referer': site + '/', 'Origin': site,
                                 'x-clouddrive-st': 'null'})
            if j.get('code') != 0:
                continue
            for u in self._urls(j.get('data') or {}):
                if '.m3u8' in u.lower():
                    fb = fb or u
                else:
                    return u
        return fb

    def download(self, pid, st, fid, ftok):
        j = self._post('%s/file/download?pr=ucpro&fr=pc' % self.api,
                       {'fids': [fid], 'fids_token': [ftok], 'pwd_id': pid, 'stoken': st})
        arr = j.get('data') or []
        return (arr[0].get('download_url') or '') if arr else ''

    def alive(self, url, timeout=7):
        if not url:
            return False
        h = dict(self.cfg['cdnh'])
        h['Range'] = 'bytes=0-0'
        try:
            r = self.s.get(url, headers=h, timeout=timeout, stream=True, allow_redirects=True)
            ok = r.status_code in (200, 206)
            try:
                r.close()
            except Exception:
                pass
            return ok
        except Exception:
            return False

    def resolve(self, pid, pc, fid, ftok):
        last = '未取到直链'
        for attempt in range(3):
            st = self.token(pid, pc)
            if not st:
                last = '分享 token 失败'
                time.sleep(0.5)
                continue
            cands = []
            u = self.rich(pid, st, fid, ftok)
            if u:
                cands.append((u, 'rich'))
            if not cands:
                u = self.preview(pid, st, fid, ftok)
                if u:
                    cands.append((u, 'preview'))
            if not cands:
                u = self.download(pid, st, fid, ftok)
                if u:
                    cands.append((u, 'download'))
            if cands:
                for u, how in cands:
                    if self.alive(u):
                        return u, dict(self.cfg['cdnh']), how
                return cands[0][0], dict(self.cfg['cdnh']), cands[0][1] + '(未探活)'
            last = '未取到直链'
            time.sleep(0.6)
        return '', {}, last


class Spider(Spider):
    def __init__(self):
        self._s = None
        self._gate_ts = 0

    def getName(self):
        return NAME

    def init(self, extend=""):
        pass

    def destroy(self):
        pass

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        pass

    # ---------------- 会话 / 人机验证 ----------------
    def _session(self):
        if self._s is None:
            self._s = requests.Session()
            self._s.headers.update({'User-Agent': UA, 'Referer': HOST + '/',
                                    'Accept-Language': 'zh-CN,zh;q=0.9'})
        return self._s

    @staticmethod
    def _ncc(A, aw, ah, P, pw, ph, M, xs):
        """在候选 x 上算归一化互相关，返回 (best_x, score)"""
        # 预取 piece 有效像素
        idx = [i for i in range(pw * ph) if M[i]]
        if not idx:
            return 0, -2.0
        pi = [P[i] for i in idx]
        mp = sum(pi) / len(pi)
        pi = [v - mp for v in pi]
        pn = sum(v * v for v in pi) ** 0.5 or 1.0
        best = (-2.0, 0)
        for x in xs:
            if x < 0 or x + pw > aw:
                continue
            vals = []
            ok = True
            for i in idx:
                yy, xx = divmod(i, pw)
                k = yy * aw + x + xx
                vals.append(A[k])
            m = sum(vals) / len(vals)
            vals = [v - m for v in vals]
            an = sum(v * v for v in vals) ** 0.5
            if not an:
                continue
            sc = sum(a * b for a, b in zip(vals, pi)) / (an * pn)
            if sc > best[0]:
                best = (sc, x)
        return best[1], best[0]

    def _slider_x(self, ch):
        """滑块题：bg 为 jpeg 底图、piece 为整列 RGBA 图，用 alpha 掩码求 NCC 缺口"""
        try:
            import io
            from PIL import Image
        except Exception:
            return None
        try:
            bg_b = str(ch.get('bg') or '')
            pc_b = str(ch.get('piece') or '')
            bg_b = bg_b.split(',', 1)[1] if ',' in bg_b else bg_b
            pc_b = pc_b.split(',', 1)[1] if ',' in pc_b else pc_b
            bg = Image.open(io.BytesIO(base64.b64decode(bg_b))).convert('L')
            pim = Image.open(io.BytesIO(base64.b64decode(pc_b)))
            has_a = pim.mode in ('RGBA', 'LA', 'PA') or 'A' in pim.getbands()
            pm = pim.convert('L')
            if has_a:
                mk = pim.convert('RGBA').split()[-1].point(lambda v: 255 if v > 128 else 0)
            else:
                mk = Image.new('L', pm.size, 255)
            W, H = bg.size
            pw0, ph0 = pm.size
            # 粗搜：1/3 分辨率；细搜：全分辨率局部
            f = 3
            aw, ah = max(1, W // f), max(1, H // f)
            A3 = bg.resize((aw, ah), Image.BILINEAR).tobytes()
            bpm = pm.resize((max(1, pw0 // f), max(1, ph0 // f)), Image.BILINEAR)
            bmk = mk.resize((max(1, pw0 // f), max(1, ph0 // f)), Image.NEAREST)
            P3, M3 = bpm.tobytes(), bmk.tobytes()
            p3w, p3h = bpm.size
            xs = list(range(0, max(1, aw - p3w) + 1))
            bx, sc = self._ncc(A3, aw, ah, P3, p3w, p3h, M3, xs)
            # 细搜
            A = bg.tobytes()
            P, M = pm.tobytes(), mk.tobytes()
            c0 = bx * f
            xs2 = list(range(max(0, c0 - f - 3), min(W - pw0, c0 + f + 3) + 1))
            fx, fs = self._ncc(A, W, H, P, pw0, ph0, M, xs2)
            if fs > 0.75:
                return int(fx)
            if sc > 0.75:
                return int(bx * f)
            return None
        except Exception:
            return None

    def _gate(self, force=False):
        """过站内 LocalHumanGate：拿题（PoW 或滑块）→ 解 → POST 换 cookie"""
        s = self._session()
        if not force and self._gate_ts and time.time() - self._gate_ts < 900:
            return True
        for _ in range(4):
            try:
                d = json.loads(s.get(HOST + '/turnstile_gate.php', timeout=12).text or '{}')
            except Exception:
                time.sleep(1)
                continue
            if d.get('verified'):
                self._gate_ts = time.time()
                return True
            ch = d.get('challenge') or {}
            mode = d.get('mode')
            body = None
            if mode == 'pow' and ch.get('salt'):
                bits = int(ch.get('bits') or 14)
                target = 1 << (32 - bits)
                pref = (str(ch['salt']) + ':').encode()
                t0 = time.time()
                n = 0
                while n < 4000000:
                    if int.from_bytes(hashlib.sha256(pref + str(n).encode()).digest()[:4], 'big') < target:
                        break
                    n += 1
                body = {'mode': 'pow', 'id': ch.get('id'), 'sig': ch.get('sig'),
                        'nonce': n, 'elapsed_ms': int((time.time() - t0) * 1000)}
            elif mode == 'slider' and ch.get('bg'):
                x = self._slider_x(ch)
                if x is None:
                    time.sleep(0.8)
                    continue
                step = max(1, x // 10)
                trail = [[i, int(i * 0.6), int(i * 7)] for i in range(0, x + 1, step)]
                body = {'mode': 'slider', 'id': ch.get('id'), 'sig': ch.get('sig'),
                        'x': x, 'duration_ms': 820, 'trail': trail}
            if not body:
                time.sleep(0.8)
                continue
            try:
                v = json.loads(s.post(HOST + '/turnstile_gate.php', data=json.dumps(body),
                                      headers={'Content-Type': 'application/json'},
                                      timeout=12).text or '{}')
            except Exception:
                time.sleep(1)
                continue
            if v.get('verified'):
                self._gate_ts = time.time()
                return True
            time.sleep(0.6)
        return False

    # ---------------- TMDB 代理 ----------------
    def _tmdb(self, path, **params):
        q = {'path': '/' + str(path).lstrip('/'), 'api_key': 'server-configured',
             'language': 'zh-CN'}
        q.update({k: str(v) for k, v in params.items()})
        for _ in range(3):
            try:
                r = self._session().get(HOST + '/api/tmdb.php', params=q, timeout=14)
                if r.status_code == 200:
                    return json.loads(r.text or '{}')
            except Exception:
                pass
            time.sleep(0.6)
        return {}

    # ---------------- 资源搜索（SSE） ----------------
    def _list(self, kw, limit=60):
        if not self._gate():
            return []
        for attempt in (0, 1):
            items = []
            try:
                r = self._session().get(HOST + '/list.php', params={'t': kw},
                                        stream=True, timeout=(6, 10),
                                        headers={'Accept': 'text/event-stream'})
                bad = False
                t0 = time.time()
                for raw in r.iter_lines(decode_unicode=True):
                    if time.time() - t0 > 4.5 and items:
                        break
                    if not raw:
                        continue
                    line = raw.strip()
                    if line.startswith('data:'):
                        line = line[5:].strip()
                    if not line.startswith('{'):
                        continue
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    if d.get('type') == 'error':
                        bad = True
                        break
                    if d.get('type') == 'item' and isinstance(d.get('item'), dict):
                        items.append(d['item'])
                        if len(items) >= limit:
                            break
                try:
                    r.close()
                except Exception:
                    pass
                if bad and attempt == 0:
                    self._gate(force=True)
                    continue
            except Exception:
                pass
            return items
        return []

    @staticmethod
    def _pan_kind(platform, url=''):
        p = str(platform or '')
        u = str(url or '').lower()
        if '夸克' in p or 'quark' in u or p.lower() == 'quark':
            return 'quark'
        if p.upper() == 'UC' or 'uc网盘' in p or 'drive.uc.cn' in u:
            return 'uc'
        return ''

    def _go(self, item):
        """调 /go.php 拿网盘分享地址"""
        link = str(item.get('link') or '')
        if not link:
            return ''
        if link.startswith('/'):
            link = HOST + link
        try:
            r = self._session().get(link, timeout=14, allow_redirects=False)
            if r.status_code in (301, 302, 303, 307, 308):
                return r.headers.get('Location') or ''
            if r.status_code == 200:
                return r.url if 'go.php' not in r.url else ''
        except Exception:
            return ''
        return ''

    def _files(self, item):
        """返回 (kind, share_url, [files])"""
        url = self._go(item)
        if not url:
            return '', '', []
        kind = self._pan_kind(item.get('platform'), url)
        if not kind:
            return '', url, []
        p = _Pan(kind)
        pid = p.pwd_id(url)
        if not pid:
            return kind, url, []
        st = p.token(pid, p.passcode(url))
        if not st:
            return kind, url, []
        return kind, url, p.walk(pid, st)

    # ---------------- 首页 ----------------
    def homeContent(self, filter):
        classes = [{'type_id': t, 'type_name': n} for t, n, _p, _q in CATS]
        filters = {}
        if filter:
            order = [{'n': '最新', 'v': 'new'}, {'n': '最热', 'v': 'hot'}, {'n': '评分', 'v': 'vote'}]
            for t, _n, _p, _q in CATS:
                filters[t] = [{'key': 'sort', 'name': '排序', 'value': order}]
        return {'class': classes, 'filters': filters}

    def homeVideoContent(self):
        out = []
        try:
            for path, params in (('discover/movie',
                                  {'with_original_language': 'zh', 'with_origin_country': 'CN',
                                   'sort_by': 'popularity.desc', 'page': 1}),
                                 ('discover/tv',
                                  {'with_original_language': 'zh', 'with_origin_country': 'CN',
                                   'sort_by': 'popularity.desc', 'page': 1})):
                out.extend(self._tmdb_list(path, params))
        except Exception:
            pass
        seen, res = set(), []
        for v in out:
            if v['vod_id'] in seen:
                continue
            seen.add(v['vod_id'])
            res.append(v)
        return {'list': res[:30]}

    def _tmdb_list(self, path, params):
        return self._pack_list(self._tmdb(path, **params), path)

    def _pack_list(self, d, path):
        media = 'movie' if 'movie' in path else 'tv'
        out = []
        for it in (d.get('results') or [])[:20]:
            name = it.get('title') or it.get('name') or ''
            if not name:
                continue
            date = it.get('release_date') or it.get('first_air_date') or ''
            score = it.get('vote_average') or 0
            remark = ' '.join([x for x in [date[:4], ('%.1f' % score) if score else ''] if x])
            out.append({
                'vod_id': 'tm|%s|%s|%s' % (media, it.get('id'), _b(name)),
                'vod_name': name,
                'vod_pic': (IMG + it.get('poster_path')) if it.get('poster_path') else '',
                'vod_remarks': remark,
            })
        return out

    def categoryContent(self, tid, pg, filter, extend):
        conf = None
        for t, n, p, q in CATS:
            if t == tid:
                conf = (p, dict(q))
                break
        if not conf:
            return {'list': []}
        path, params = conf
        params['page'] = int(pg or 1)
        sort = ''
        if isinstance(extend, dict):
            sort = str(extend.get('sort') or '')
        if sort == 'hot':
            params['sort_by'] = 'popularity.desc'
        elif sort == 'vote':
            params['sort_by'] = 'vote_average.desc'
            params['vote_count.gte'] = '200'
        elif sort == 'new':
            params['sort_by'] = 'primary_release_date.desc' if 'movie' in path else 'first_air_date.desc'
            params['primary_release_date_lte'] = 'today'
            params['first_air_date_lte'] = 'today'
        d = self._tmdb(path, **params)
        vlist = self._pack_list(d, path)
        if sort == 'vote' and len(vlist) < 8:
            params['vote_count.gte'] = '30'
            d = self._tmdb(path, **params)
            vlist = self._pack_list(d, path)
        try:
            total_page = int(d.get('total_pages') or 1)
        except Exception:
            total_page = 1
        total_page = min(max(total_page, int(pg or 1)), 500)
        return {'list': vlist, 'page': int(pg or 1), 'pagecount': total_page,
                'limit': 20, 'total': total_page * 20}

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg='1'):
        items = self._list(key, 60)
        out = []
        for it in items:
            title = _clean(it.get('title') or '')
            if not title:
                continue
            plat = str(it.get('platform') or '')
            kind = self._pan_kind(plat, it.get('link'))
            remark = plat
            if kind:
                remark = ('夸克' if kind == 'quark' else 'UC') + '·可播'
            elif plat in ('磁力',):
                remark = '磁力'
            vid = 'pan|%s|%s|%s' % (_b(it.get('k') or ''), _b(it.get('g') or ''), _b(title))
            out.append({'vod_id': vid, 'vod_name': title, 'vod_pic': '',
                        'vod_remarks': remark, 'vod_tag': kind})
        return {'list': out[:40], 'page': 1, 'pagecount': 1, 'limit': 40, 'total': len(out)}

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '')
        try:
            if vid.startswith('pan|'):
                return self._detail_pan(vid)
            if vid.startswith('tm|'):
                return self._detail_tm(vid)
        except Exception as e:
            print('[ERROR] detail', e)
        return {'list': []}

    def _wrap(self, vid, name, pic, remarks, content, actor, lines):
        """lines: [(from_name, [(ep_name, pid)], ...)]"""
        froms, urls = [], []
        for fname, eps in lines:
            if not eps:
                continue
            froms.append(fname)
            urls.append('#'.join(['%s$%s' % (n, p) for n, p in eps]))
        if not froms:
            return {'list': [{'vod_id': vid, 'vod_name': name, 'vod_pic': pic,
                              'vod_remarks': remarks, 'vod_content': content,
                              'vod_actor': actor,
                              'vod_play_from': '提示', 'vod_play_url': '暂无$none'}]}
        return {'list': [{'vod_id': vid, 'vod_name': name, 'vod_pic': pic,
                          'vod_remarks': remarks, 'vod_content': content,
                          'vod_actor': actor,
                          'vod_play_from': '$$$'.join(froms),
                          'vod_play_url': '$$$'.join(urls)}]}

    def _detail_pan(self, vid):
        _, bk, bg, bt = (vid.split('|') + ['', '', '', ''])[:4]
        title = _ub(bt)
        k, g = _ub(bk), _ub(bg)
        item = {'k': k, 'g': g, 'title': title,
                'link': '/go.php?k=%s&g=%s' % (quote(k, safe=''), quote(g, safe=''))}
        kind, share, files = self._files(item)
        lines = []
        if files:
            files = sorted(files, key=_ep_key)
            eps = []
            for i, f in enumerate(files[:300], 1):
                pid = 'Q|%s|%s|%s|%s' % (kind, _b(_Pan.pwd_id(share)), _b(f['fid']), _b(f['tok']))
                eps.append((_ep_title(f['name'], i), pid))
            lines.append(('夸克网盘' if kind == 'quark' else 'UC网盘', eps))
        remarks = ('%d集' % len(files)) if files else ('该资源需登录网盘' if not kind else '解析失败')
        return self._wrap(vid, title, '', remarks, '', '', lines)

    def _detail_tm(self, vid):
        parts = vid.split('|')
        media = parts[1] if len(parts) > 1 else 'movie'
        mid = parts[2] if len(parts) > 2 else ''
        title = _ub(parts[3]) if len(parts) > 3 else ''
        d = self._tmdb('%s/%s' % (media, mid))
        name = d.get('title') or d.get('name') or title
        pic = (IMG + d['poster_path']) if d.get('poster_path') else ''
        content = _clean(d.get('overview') or '')
        date = d.get('release_date') or d.get('first_air_date') or ''
        score = d.get('vote_average') or 0
        remarks = ' '.join([x for x in [date[:4], ('%.1f' % score) if score else ''] if x])

        kw = re.sub(r'[（(【\[].*?[)）】\]]', '', name).strip()
        items = self._list(kw, 12)
        cand = [it for it in items if self._pan_kind(it.get('platform'), it.get('link'))]
        if not cand:
            cand = [it for it in items if str(it.get('platform') or '') == '磁力'][:3]

        picked = cand[:4]
        results = [None] * len(picked)

        def work(i, it):
            try:
                results[i] = (it,) + self._files(it)
            except Exception:
                results[i] = (it, '', '', [])

        ths = []
        for i, it in enumerate(picked):
            t = threading.Thread(target=work, args=(i, it))
            t.daemon = True
            t.start()
            ths.append(t)
        deadline = time.time() + 5.5
        for t in ths:
            left = deadline - time.time()
            if left <= 0.3:
                break
            t.join(left)

        lines = []
        for r in results:
            if not r:
                continue
            it, kind, share, files = r
            pt = _clean(it.get('title') or '')
            if not kind:
                continue
            if not files:
                continue
            files = sorted(files, key=_ep_key)
            eps = []
            for i, f in enumerate(files[:300], 1):
                pid = 'Q|%s|%s|%s|%s' % (kind, _b(_Pan.pwd_id(share)), _b(f['fid']), _b(f['tok']))
                eps.append((_ep_title(f['name'], i), pid))
            fname = ('夸克' if kind == 'quark' else 'UC')
            fname += '·%d集' % len(files)
            if pt:
                fname += '·' + pt[:18]
            lines.append((fname, eps))

        if not lines:
            return {'list': [{'vod_id': vid, 'vod_name': name, 'vod_pic': pic,
                              'vod_remarks': remarks, 'vod_content': content,
                              'vod_actor': '',
                              'vod_play_from': '提示',
                              'vod_play_url': '没搜到可播网盘资源$none'}]}
        return self._wrap(vid, name, pic, remarks, content, '', lines)

    # ---------------- 播放 ----------------
    def playerContent(self, flag, id, vipFlags):
        raw = str(id or '')
        if raw.startswith('magnet:'):
            return {'parse': 0, 'playUrl': '', 'url': raw, 'header': ''}
        if not raw.startswith('Q|'):
            return {'parse': 1, 'url': raw, 'header': {}}
        try:
            _flag, kind, bpwd, bfid, btok = raw.split('|', 4)
        except Exception:
            return {'parse': 1, 'url': raw, 'header': {}}
        pid, fid, ftok = _ub(bpwd), _ub(bfid), _ub(btok)
        p = _Pan(kind or 'quark')
        # share_fid_token 与 stoken 同批次才有效，播放前重新 walk 拿当前 token
        try:
            st = p.token(pid)
            if st:
                for f in p.walk(pid, st):
                    if f['fid'] == fid:
                        ftok = f['tok']
                        break
        except Exception:
            pass
        url, hdr, how = p.resolve(pid, '', fid, ftok)
        if url:
            return {'parse': 0, 'playUrl': '', 'url': url, 'header': hdr, 'jx': 0}
        return {'parse': 1, 'url': HOST + '/', 'header': {}}


if __name__ == '__main__':
    s = Spider()
    print('== 首页')
    h = s.homeVideoContent()
    print(len(h['list']), h['list'][:2])
    print('== 分类 电影')
    c = s.categoryContent('movie_cn', '1', False, {'sort': 'new'})
    print(len(c['list']), c['pagecount'], c['list'][:1])
    print('== 搜索 斗破')
    r = s.searchContent('斗破苍穹', False, '1')
    print(len(r['list']))
    for x in r['list'][:5]:
        print('  ', x['vod_remarks'], x['vod_name'][:34])
