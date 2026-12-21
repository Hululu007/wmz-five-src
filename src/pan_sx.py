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

# ---- 优酷官方弹幕（国内直连，无需代理） BEGIN ----
import os, tempfile, threading, time, json, re, hashlib
import urllib.request, urllib.parse, http.cookiejar, concurrent.futures

_YKDU = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
         ' (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
_YKDM = ('Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15'
         ' (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1')
_YKAPP = '24679788'
_YKDIR = os.path.join(tempfile.gettempdir(), 'xmb_ykd')
_YKOP = None
_YKSRV = None
_YKPORT = 0
_YK_INF = {}
_YK_LK = threading.Lock()
_YK_EPS = {}
_YK_SHOW = {}


def _ykd_mkdir():
    try:
        if not os.path.isdir(_YKDIR):
            os.makedirs(_YKDIR, exist_ok=True)
    except Exception:
        pass


def _ykd_jload(fn, ttl=86400):
    try:
        p = os.path.join(_YKDIR, fn)
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < ttl:
            return json.loads(open(p, encoding='utf-8').read())
    except Exception:
        pass
    return None


def _ykd_jsave(fn, obj):
    try:
        _ykd_mkdir()
        open(os.path.join(_YKDIR, fn), 'w', encoding='utf-8').write(
            json.dumps(obj, ensure_ascii=False))
    except Exception:
        pass


def _ykd_opener():
    global _YKOP
    if _YKOP is None:
        jr = http.cookiejar.CookieJar()
        _YKOP = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jr))
        _YKOP._yk_jar = jr
    return _YKOP


def _ykd_token():
    try:
        for c in _ykd_opener()._yk_jar:
            if c.name == '_m_h5_tk':
                return str(c.value).split('_')[0]
    except Exception:
        pass
    return ''


def _ykd_get(url, ua=None, ref='https://www.youku.com/', timeout=8):
    req = urllib.request.Request(url, headers={
        'User-Agent': ua or _YKDU, 'Referer': ref,
        'Accept': 'text/html,application/json,*/*'})
    return _ykd_opener().open(req, timeout=timeout).read().decode('utf-8', 'replace')


def _ykd_call(obj, timeout=8):
    data = json.dumps(obj, separators=(',', ':'))
    t = str(int(time.time() * 1000))
    tk = _ykd_token()
    body = 'data=' + urllib.parse.quote(data)
    sign = hashlib.md5(('%s&%s&%s&%s' % (tk, t, _YKAPP, data)).encode()).hexdigest()
    q = ('jsv=2.5.1&appKey=%s&t=%s&sign=%s&api=mopen.youku.danmu.list&v=1.0'
         '&type=originaljson&dataType=json' % (_YKAPP, t, sign))
    req = urllib.request.Request(
        'https://acs.youku.com/h5/mopen.youku.danmu.list/1.0/?' + q,
        data=body.encode(), method='POST', headers={
            'User-Agent': _YKDM, 'Referer': 'https://v.youku.com/',
            'Content-Type': 'application/x-www-form-urlencoded'})
    return json.loads(_ykd_opener().open(req, timeout=timeout).read()
                      .decode('utf-8', 'replace'))


def _ykd_para(vid, mat):
    obj = {'vid': vid, 'type': 1, 'guid': 'xmb%05d' % (int(time.time()) % 99999),
           'pid': 0, 'sver': '3.1.0', 'ctime': 0, 'mcount': 1, 'mat': mat}
    for _ in (0, 1):
        try:
            r = _ykd_call(obj)
        except Exception:
            return []
        ret = ' '.join([str(x) for x in (r.get('ret') or [])])
        if 'TOKEN_EMPTY' in ret or 'TOKEN_EXOIST' in ret:
            continue
        inner = (r.get('data') or {}).get('result')
        if not inner:
            return []
        try:
            arr = ((json.loads(inner).get('data') or {}).get('result')) or []
        except Exception:
            return []
        out = []
        for x in arr:
            try:
                c = str(x.get('content') or '').strip()
                if c:
                    out.append((int(x.get('playat') or 0) / 1000.0, c))
            except Exception:
                pass
        return out
    return []


def _ykd_norm(s):
    t = str(s or '')
    t = t.replace('（', '(').replace('）', ')').replace('：', ':')
    t = re.sub(r'[\s·:：\-—_、,，.。!！?？《》<>\[\]()（）]', '', t)
    t = re.sub(r'第[一二三四五六七八九十\d]+[季部]', '', t)
    for w in ('4k', '4K', '蓝光', '高清', '超清', 'hd', 'HD', '合集', '全集',
              '聚合', '普通话', '国语', '粤语', 'tv版', '完整版', '未删减',
              '夸克', '网盘', '动漫', '剧集'):
        t = t.replace(w, '')
    return t.lower()


def _ykd_search(name):
    """剧名 -> showId（search.youku.com 公开接口，国内直连）"""
    key = _ykd_norm(name)
    if not key:
        return ''
    hit = _YK_SHOW.get(key)
    if hit and time.time() - hit[1] < 7 * 86400:
        return hit[0]
    if not _YK_SHOW:
        d = _ykd_jload('shows.json', 7 * 86400)
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, list) and len(v) == 2:
                    _YK_SHOW[k] = (str(v[0]), float(v[1]) or time.time())
    hit = _YK_SHOW.get(key)
    if hit and time.time() - hit[1] < 7 * 86400:
        return hit[0]
    for kw in [str(name or '').strip(), re.sub(r'\s+', '', str(name or ''))]:
        if not kw:
            continue
        try:
            raw = _ykd_get('https://search.youku.com/api/search?keyword=%s&page=1'
                           % urllib.parse.quote(kw), _YKDU, 'https://so.youku.com/')
            j = json.loads(raw)
        except Exception:
            continue
        cands = []
        for c in (j.get('pageComponentList') or []):
            cd = c.get('commonData') or {}
            if cd.get('isYouku') != 1 or not cd.get('showId'):
                continue
            nm = ((cd.get('titleDTO') or {}).get('displayName')) or ''
            cands.append((str(cd.get('showId')), nm, int(cd.get('episodeTotal') or 0)))
        if not cands:
            continue
        # 优先：名称归一化后与关键词完全一致的
        best = ''
        for sid, nm, tot in cands:
            if _ykd_norm(nm) == key and tot > 0:
                best = sid
                break
        if not best:
            for sid, nm, tot in cands:
                if tot > 0 and (key in _ykd_norm(nm) or _ykd_norm(nm) in key):
                    best = sid
                    break
        if not best:
            best = cands[0][0]
        _YK_SHOW[key] = (best, time.time())
        _ykd_jsave('shows.json', {k: [v[0], v[1]] for k, v in _YK_SHOW.items()})
        return best
    return ''


def _ykd_eps(sid):
    """showId -> {集号: vid}（m.youku.com 详情页，国内直连不风控）"""
    if not sid:
        return {}
    if sid in _YK_EPS:
        return _YK_EPS[sid]
    fn = 'eps_%s.json' % re.sub(r'[^a-z0-9]', '', sid.lower())[:24]
    d = _ykd_jload(fn, 86400)
    if isinstance(d, dict) and d:
        out = {}
        for k, v in d.items():
            try:
                out[int(k)] = str(v)
            except Exception:
                pass
        if out:
            _YK_EPS[sid] = out
            return out
    html = ''
    for tpl in ('https://m.youku.com/video/id_%s.html',
                'https://m.youku.com/alipay_video/id_%s.html'):
        try:
            html = _ykd_get(tpl % sid, _YKDM, 'https://m.youku.com/')
            if 'window.__INITIAL_DATA__' in html:
                break
        except Exception:
            html = ''
    if not html:
        return {}
    i = html.find('window.__INITIAL_DATA__')
    p = html.find('{', i)
    if p < 0:
        return {}
    try:
        d, _ = json.JSONDecoder().raw_decode(html[p:])
    except Exception:
        return {}
    out = {}

    def walk(o):
        if isinstance(o, dict):
            if o.get('componentId') == 'h5-detail-anthology' or \
                    o.get('componentName') == '播放页选集':
                for nd in (o.get('dataNode') or []):
                    dd = nd.get('data') or {}
                    st = dd.get('stage')
                    act = dd.get('action') or {}
                    v = act.get('value')
                    if isinstance(st, int) and isinstance(v, str) and \
                            re.fullmatch(r'X[A-Za-z0-9+/=]{6,}', v):
                        if (dd.get('videoType') or '正片') == '正片':
                            out[st] = v
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    try:
        walk(d)
    except Exception:
        pass
    if out:
        _YK_EPS[sid] = out
        _ykd_jsave(fn, {str(k): v for k, v in out.items()})
    return out


def _ykd_vid(name, ep):
    try:
        ep = int(ep or 1)
    except Exception:
        ep = 1
    sid = _ykd_search(name)
    if not sid:
        return ''
    eps = _ykd_eps(sid)
    return eps.get(ep) or ''


def _ykd_xml(name, ep):
    try:
        ep = int(ep or 1)
    except Exception:
        ep = 1
    vid = _ykd_vid(name, ep)
    if not vid:
        return b''
    fp = os.path.join(_YKDIR, 'dm_%s.xml' % re.sub(r'[^A-Za-z0-9]', '', vid))
    try:
        if os.path.exists(fp) and time.time() - os.path.getmtime(fp) < 6 * 3600:
            d = open(fp, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass
    # 首调取 token
    try:
        _ykd_call({'vid': vid, 'type': 1, 'guid': 'xmb0', 'pid': 0,
                   'sver': '3.1.0', 'ctime': 0, 'mcount': 1, 'mat': 0})
    except Exception:
        pass
    items = []
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            for part in ex.map(lambda m: _ykd_para(vid, m), range(0, 61)):
                if part:
                    items.extend(part)
    except Exception:
        pass
    items = [x for x in items if x[1]]
    items.sort()
    head = ('<?xml version="1.0" encoding="UTF-8"?><i>'
            '<chatserver>chat.bilibili.com</chatserver><chatid>yk%s</chatid>'
            '<mission>0</mission><maxlimit>99999</maxlimit>' % vid)
    body = ''.join(
        '<d p="%.2f,1,25,16777215,0,0,0,0">%s</d>'
        % (t, c.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
        for t, c in items)
    data = (head + body + '</i>').encode('utf-8')
    if len(data) > 200:
        try:
            _ykd_mkdir()
            open(fp, 'wb').write(data)
        except Exception:
            pass
    return data


def _ykd_prefetch(name, ep):
    try:
        key = (_ykd_norm(name), max(1, int(ep or 1)))
    except Exception:
        return
    if not key[0]:
        return
    with _YK_LK:
        if key in _YK_INF:
            return
        ev = threading.Event()
        _YK_INF[key] = [ev, None]

    def run():
        try:
            d = _ykd_xml(name, ep)
        except Exception:
            d = b''
        _YK_INF[key] = [ev, d]
        ev.set()

    try:
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        pass


def _ykd_wait(name, ep, timeout=16):
    key = (_ykd_norm(name), max(1, int(ep or 1)))
    _ykd_prefetch(name, ep)
    ent = _YK_INF.get(key)
    if ent:
        ent[0].wait(timeout)
        if ent[1]:
            return ent[1]
    try:
        return _ykd_xml(name, ep)
    except Exception:
        return b''


def _ykd_serve():
    global _YKSRV, _YKPORT
    if _YKSRV is not None:
        return _YKPORT
    try:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import urllib.parse as _up

        class _H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_GET(self):
                try:
                    q = _up.parse_qs(_up.urlparse(self.path).query)
                    nm = _up.unquote((q.get('n') or q.get('name') or
                                      q.get('title') or [''])[0])
                    epr = (q.get('ep') or q.get('episode') or ['1'])[0]
                    mm = re.search(r'(\d+)', str(epr))
                    ep = int(mm.group(1)) if mm else 1
                    try:
                        data = _ykd_wait(nm, ep, 16) or b''
                    except Exception:
                        data = b''
                    if len(data) < 60:
                        data = (b'<?xml version="1.0" encoding="UTF-8"?>'
                                b'<i></i>')
                    g = False
                    try:
                        import gzip as _gz
                        if 'gzip' in (self.headers.get('Accept-Encoding') or '').lower():
                            data = _gz.compress(data, 6)
                            g = True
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
                srv = ThreadingHTTPServer(('127.0.0.1', _p), _H)
                break
            except Exception:
                srv = None
        if srv is None:
            return 0
        srv.daemon_threads = True
        _YKPORT = int(srv.server_address[1])
        _YKSRV = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return _YKPORT
    except Exception:
        return 0


def _ykd_url(name, ep):
    try:
        _ykd_prefetch(name, ep)
        port = _ykd_serve()
        if not port:
            return ''
        return 'http://127.0.0.1:%d/dm?n=%s&ep=%d' % (
            port, urllib.parse.quote(re.sub(r'\s+', '', str(name))),
            max(1, int(ep or 1)))
    except Exception:
        return ''


# ---- 网络加固：优酷域名强制 IPv4（家里 WiFi 常因 IPv6 黑洞导致弹幕为空） ----
try:
    import socket as _yksk
    if not getattr(_yksk, '_ykd_v4', False):
        _ykd_ogai = _yksk.getaddrinfo

        def _ykd_gai(host, port, family=0, type=0, proto=0, flags=0):
            try:
                if isinstance(host, str) and host.lower().endswith('youku.com'):
                    return _ykd_ogai(host, port, _yksk.AF_INET, type, proto, flags)
            except Exception:
                pass
            return _ykd_ogai(host, port, family, type, proto, flags)

        _yksk.getaddrinfo = _ykd_gai
        _yksk._ykd_v4 = True
except Exception:
    pass

# ---- 优酷官方弹幕 END ----


_YK_MAP = {}
_YK_MAPF = None


def _ykd_note(r):
    """详情阶段：把 播放id -> (剧名, 集号) 记下来"""
    global _YK_MAPF
    try:
        if _YK_MAPF is None:
            _YK_MAPF = os.path.join(_YKDIR, 'map.json')
            d = _ykd_jload('map.json', 30 * 86400) or {}
            if isinstance(d, dict):
                for k, v in d.items():
                    if isinstance(v, list) and len(v) == 2:
                        _YK_MAP[k] = (str(v[0]), int(v[1]))
        for it in ((r or {}).get('list') or []):
            nm = re.sub(r'\s+', '', str(it.get('vod_name') or ''))
            pu = str(it.get('vod_play_url') or '')
            if not nm or not pu:
                continue
            for grp in pu.split('$$$'):
                i = 0
                for seg in [x for x in grp.split('#') if x]:
                    i += 1
                    sid = str(seg.split('$', 1)[-1])
                    if sid and len(sid) < 4000:
                        _YK_MAP[sid] = (nm, i)
        _ykd_jsave('map.json', dict(list(_YK_MAP.items())[-20000:]))
    except Exception:
        pass


def _ykd_attach(res, pid):
    try:
        if not isinstance(res, dict):
            return res
        p = str(pid or '')
        v = _YK_MAP.get(p) or _YK_MAP.get(p.split('$', 1)[-1])
        if not v:
            return res
        nm, ep = v
        u = _ykd_url(nm, ep)
        if u:
            res['danmaku'] = [{'name': '优酷', 'url': u}]
            res['danmu'] = u
            res['danmaku_url'] = u
    except Exception:
        pass
    return res


# ==== 优酷官方弹幕挂载（只追加字段，不改原播放逻辑） ====
try:
    _YKSP = globals().get('Spider')
    if _YKSP is not None and not getattr(_YKSP, '_ykd_on', False):
        _ykd_odc = _YKSP.detailContent
        _ykd_opc = _YKSP.playerContent

        def _ykd_dc(self, *a, **k):
            r = _ykd_odc(self, *a, **k)
            try:
                _ykd_note(r)
            except Exception:
                pass
            return r

        def _ykd_pc(self, *a, **k):
            r = _ykd_opc(self, *a, **k)
            try:
                pid = a[1] if len(a) > 1 else k.get('id', '')
                _ykd_attach(r, pid)
            except Exception:
                pass
            return r

        _YKSP.detailContent = _ykd_dc
        _YKSP.playerContent = _ykd_pc
        _YKSP._ykd_on = True
except Exception:
    pass

# ---------------- 哔哩哔哩 官方弹幕（免登录，仅需 buvid3，国内直连） ----------------
import ssl as _bl_ssl
import urllib.parse as _bl_up
import urllib.request as _bl_ur
import json as _bl_json
import os as _bl_os
import re as _bl_re
import time as _bl_time
import tempfile as _bl_temp
import threading as _bl_th
import concurrent.futures as _bl_cf

_BL_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
_BL_DIR = _bl_os.path.join(_bl_temp.gettempdir(), 'xmb_bld')
_BL_EPMAP = _bl_os.path.join(_bl_temp.gettempdir(), 'xmb_bld_eps.json')
_BL_CK = {'v': '', 't': 0}
_BL_CK_LOCK = _bl_th.Lock()

try:
    _bl_ctx = _bl_ssl.create_default_context()
    _bl_ctx.check_hostname = False
    _bl_ctx.verify_mode = _bl_ssl.CERT_NONE
    _bl_op = _bl_ur.build_opener(_bl_ur.HTTPSHandler(context=_bl_ctx))
except Exception:
    _bl_op = _bl_ur.build_opener()


def _bl_buvid():
    """免登录只需要 buvid3，10 小时一换。"""
    with _BL_CK_LOCK:
        if _BL_CK['v'] and _bl_time.time() - _BL_CK['t'] < 10 * 3600:
            return _BL_CK['v']
    v = ''
    try:
        j = _bl_json.loads(_bl_get('https://api.bilibili.com/x/frontend/finger/spi', 8)
                           .decode('utf-8', 'replace'))
        v = str((j.get('data') or {}).get('b_3') or '')
    except Exception:
        v = ''
    with _BL_CK_LOCK:
        _BL_CK['v'] = v
        _BL_CK['t'] = _bl_time.time()
    return v


def _bl_get(u, t=10, ref='https://www.bilibili.com/'):
    h = {'User-Agent': _BL_UA, 'Referer': ref}
    b3 = _BL_CK['v']
    if b3:
        h['Cookie'] = 'buvid3=%s' % b3
    return _bl_op.open(_bl_ur.Request(u, headers=h), timeout=t).read()


def _bl_j(u, t=10, ref='https://www.bilibili.com/'):
    return _bl_json.loads(_bl_get(u, t, ref).decode('utf-8', 'replace'))


def _bl_norm(s):
    s = str(s or '')
    s = _bl_re.sub(r'[\s\u3000]+', '', s)
    s = _bl_re.sub(r'[（(【\[].*?[）)】\]]', '', s)
    for x in ('全集', '全剧', '电视剧', '国语', '高清', '4K', '更新至', '第季', '番剧'):
        s = s.replace(x, '')
    return s.strip().lower()


def _bl_search(name):
    """剧名 → (kind, id)。先按原名/去后缀名分别搜番剧，命中 season 就用；全落空才退回 UGC。"""
    _bl_buvid()
    raw = str(name or '').strip()
    if not raw:
        return ('', '')
    vars_ = []

    def _add(x):
        x = _bl_re.sub(r'\s+', '', str(x or ''))
        if x and x not in vars_:
            vars_.append(x)

    _add(raw)
    _add(_bl_re.sub(r'(年番|新番|周更|全集|全剧|完整版|国语版|国语|高清|4K|更新至.*)$', '', raw))
    _add(_bl_re.sub(r'(第[一二三四五六七八九十\d]+[季部篇]|Season\s*\d+)$', '', vars_[-1] if len(vars_) > 1 else raw))
    _add(_bl_re.sub(r'[（(【\[].*?[）)】\]]', '', vars_[-1]))
    for v in vars_:
        try:
            j = _bl_j('https://api.bilibili.com/x/web-interface/search/type'
                      '?search_type=media_bangumi&keyword=%s&page=1' % _bl_up.quote(v), 10)
        except Exception:
            continue
        res = ((j.get('data') or {}).get('result') or [])
        if not res:
            continue
        nv = _bl_norm(v)
        best = ''
        for it in res:
            sid = str(it.get('season_id') or '')
            if not sid.isdigit():
                continue
            t = _bl_re.sub(r'<[^>]+>', '', str(it.get('title') or ''))
            if _bl_norm(t) == nv:
                return ('season', sid)
            if not best:
                best = sid
        if best:
            return ('season', best)
    for v in vars_[:3]:
        try:
            j = _bl_j('https://api.bilibili.com/x/web-interface/search/type'
                      '?search_type=video&keyword=%s&page=1' % _bl_up.quote(v), 10)
        except Exception:
            continue
        for it in ((j.get('data') or {}).get('result') or []):
            bv = str(it.get('bvid') or '')
            if bv.startswith('BV'):
                return ('ugc', bv)
    return ('', '')


def _bl_eps(kind, ident):
    """→ [(集号, cid)]。按 title 里的数字对齐集号，预告/PV 一律排除。"""
    out = []
    if kind == 'season':
        try:
            j = _bl_j('https://api.bilibili.com/pgc/view/web/season?season_id=%s' % ident, 12)
            eps = ((j.get('result') or {}).get('episodes') or [])
            for e in eps:
                badge = str(e.get('badge') or '')
                if '预告' in badge or 'PV' in badge.upper() or '花絮' in badge:
                    continue
                cid = e.get('cid')
                if not cid:
                    continue
                m = _bl_re.search(r'(\d+)', str(e.get('title') or ''))
                idx = int(m.group(1)) if m else 0
                out.append((idx or (len(out) + 1), str(cid)))
            if not out:
                for i, e in enumerate(eps, 1):
                    if e.get('cid'):
                        out.append((i, str(e.get('cid'))))
        except Exception:
            pass
    else:
        try:
            j = _bl_j('https://api.bilibili.com/x/web-interface/view?bvid=%s' % ident, 10)
            pages = ((j.get('data') or {}).get('pages') or [])
            for i, pg in enumerate(pages, 1):
                if pg.get('cid'):
                    out.append((i, str(pg.get('cid'))))
        except Exception:
            pass
    return out


def _bl_varint(b, i):
    r = 0
    s = 0
    while i < len(b):
        c = b[i]
        i += 1
        r |= (c & 0x7f) << s
        s += 7
        if not c & 0x80:
            break
    return r, i


def _bl_pb(b):
    out = []
    i = 0
    while i < len(b):
        try:
            k, i = _bl_varint(b, i)
            f = k >> 3
            w = k & 7
            if w == 0:
                v, i = _bl_varint(b, i)
                out.append((f, 0, v))
            elif w == 2:
                n, i = _bl_varint(b, i)
                out.append((f, 2, b[i:i + n]))
                i += n
            elif w == 5:
                out.append((f, 5, b[i:i + 4]))
                i += 4
            elif w == 1:
                out.append((f, 1, b[i:i + 8]))
                i += 8
            else:
                break
        except Exception:
            break
    return out


def _bl_seg(cid, n):
    try:
        d = _bl_get('https://api.bilibili.com/x/v2/dm/web/seg.so?type=1&oid=%s&segment_index=%d'
                    % (cid, n), 10, 'https://www.bilibili.com/video/BV1xx411c7mD')
        if not d or len(d) < 20:
            return []
        rows = []
        for f, w, v in _bl_pb(d):
            if f != 1:
                continue
            t = {'p': 0, 'c': ''}
            for f2, w2, v2 in _bl_pb(v):
                if f2 == 2 and w2 == 0:
                    t['p'] = v2
                elif f2 == 7 and w2 == 2:
                    t['c'] = v2.decode('utf-8', 'replace')
            if t['c']:
                rows.append((t['p'] / 1000.0, t['c']))
        return rows
    except Exception:
        return []


def _bl_xml(name, ep, budget=14.0):
    """B站官方弹幕 → bilibili 兼容 XML。免登录、国内直连。"""
    name = str(name or '').strip()
    ep = max(1, int(ep or 1))
    if not name:
        return b''
    safe = _bl_re.sub(r'[^\w\u4e00-\u9fa5\-]+', '_', name)[:40]
    p = _bl_os.path.join(_BL_DIR, 'bl_%s_%d.xml' % (safe, ep))
    try:
        if _bl_os.path.isfile(p) and _bl_time.time() - _bl_os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 400:
                return d
    except Exception:
        pass
    kind, ident = _bl_search(name)
    if not ident:
        return b''
    eps = _bl_eps(kind, ident)
    if not eps:
        return b''
    cid = ''
    for i, c in eps:
        if int(i) == ep:
            cid = c
            break
    if not cid:
        cid = eps[ep - 1][1] if len(eps) >= ep else ''
    if not cid:
        return b
    segs = list(range(1, 7))
    rows = []
    with _bl_cf.ThreadPoolExecutor(max_workers=5) as ex:
        for part in ex.map(lambda n: _bl_seg(cid, n), segs):
            if part:
                rows.extend(part)
    if not rows:
        return b''
    rows.sort()
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com</chatserver>'
            '<chatid>bl%s</chatid><mission>0</mission><maxlimit>99999</maxlimit>' % cid)
    body = ''.join('<d p="%.2f,1,25,16777215,0,0,0,0">%s</d>'
                   % (t, c.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
                   for t, c in rows)
    data = (head + body + '</i>').encode('utf-8')
    try:
        if not _bl_os.path.isdir(_BL_DIR):
            _bl_os.makedirs(_BL_DIR, exist_ok=True)
        open(p, 'wb').write(data)
    except Exception:
        pass
    return data
# ---------------- 哔哩哔哩 官方弹幕 结束 ----------------


# ==== 哔哩哔哩官方弹幕（B站优先；B站没有才回退优酷） ====
try:
    _BLD_WAIT0 = _ykd_wait

    def _ykd_wait(name, ep, timeout=16):
        try:
            b = _bl_xml(name, ep)
            if b and len(b) > 400:
                return b
        except Exception:
            pass
        return _BLD_WAIT0(name, ep, timeout)
except Exception:
    pass
