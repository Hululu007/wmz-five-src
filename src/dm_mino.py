# -*- coding: utf-8 -*-
"""MINO 弹幕模块（原样移植）：自建库 + 爱奇艺官方弹幕 + 本机 XML 服务"""
import base64
import json
import re
import time
import requests

_UA = 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Safari/537.36'

_DM_MIRROR_CACHE = {}


def _dm_ok(u, timeout=12.0):
    """只读一小段就判断，避免为了校验把整份大 XML 拉完"""
    if not u:
        return False
    try:
        r = requests.get(u, timeout=timeout, stream=True)
        if r.status_code != 200:
            return False
        if int(r.headers.get('Content-Length') or 0) > 20000:
            r.close()
            return True
        buf = b''
        for chunk in r.iter_content(4096):
            buf += chunk or b''
            if len(buf) > 65536:
                break
        r.close()
        return len(buf) > 2000 and b'<d p=' in buf
    except Exception:
        return False


def _mirror_dm(name, ep, budget=6.0):
    """自建镜像弹幕：先查静态库，没有再建表（剧名→eid）后取镜像"""
    import threading
    key = (name, ep)
    hit = _DM_MIRROR_CACHE.get(key)
    if hit and hit[1] > time.time():
        return hit[0]
    N = globals().get('_XMB_NS') or {}
    if not N or not name:
        return []
    out = []
    try:
        p = N.get('_dm_pick')
        if p:
            got = p(name, ep) or []
            if got and _dm_ok((got[0] or {}).get('url') or ''):
                out = [{'name': '自建镜像弹幕', 'url': got[0]['url']}]
    except Exception:
        out = []
    if not out:
        try:
            tn = N.get('_title_norm')
            series = N.get('_DM3_SERIES') or {}
            if tn and N.get('_dm3_build') and not series.get(tn(name)):
                th = threading.Thread(target=lambda: N['_dm3_build'](name), daemon=True)
                th.start()
                th.join(budget)
            u = N.get('_dm3_url')(name, ep, '') if N.get('_dm3_url') else ''
            if u and _dm_ok(u):
                out = [{'name': '自建镜像弹幕', 'url': u}]
        except Exception:
            out = []
    if out:
        _DM_MIRROR_CACHE[key] = (out, time.time() + 1800)
    return out


# ================================================================= 官方弹幕
_DM_SRV = {'port': 0, 'data': {}, 'lock': None}


def _dm_serve():
    if _DM_SRV['port']:
        return _DM_SRV['port']
    try:
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        if _DM_SRV['lock'] is None:
            _DM_SRV['lock'] = threading.Lock()

        class _H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                k = self.path.split('/dm/', 1)[-1].split('.xml')[0]
                x = _DM_SRV['data'].get(k) or b''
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
        _DM_SRV['port'] = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    except Exception:
        _DM_SRV['port'] = 0
    return _DM_SRV['port']


def _dm_xml(rows):
    """[(秒, 文本)] -> B 站 XML（各壳原生认）"""
    out = ['<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com'
           '</chatserver><chatid>0</chatid><mission>0</mission><maxlimit>100000</maxlimit>']
    for sec, txt in rows or []:
        t = (str(txt) or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        if not t:
            continue
        out.append('<d p="%s,1,25,16777215,0,0,0,0">%s</d>' % (int(float(sec or 0) * 1000), t))
    out.append('</i>')
    return ''.join(out).encode('utf-8')


def _iq_tvids(name, timeout=8):
    """爱奇艺魔镜搜索 -> 剧集 tvId 列表；片名对不上就不返回（防止串剧）"""
    def walk(o, acc):
        if isinstance(o, dict):
            ai = o.get('albumInfo')
            if isinstance(ai, dict) and ai.get('qipuId'):
                acc.append((str(ai.get('title') or ''), str(ai.get('qipuId'))))
            for v in o.values():
                walk(v, acc)
        elif isinstance(o, list):
            for v in o:
                walk(v, acc)

    h = {'User-Agent': 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Safari/537.36',
         'Referer': 'https://www.iqiyi.com/'}
    r = requests.get('https://mesh.if.iqiyi.com/portal/lw/search/homePageV3',
                     params={'key': name, 'pageNum': 1}, headers=h, timeout=timeout)
    cands = []
    walk(r.json(), cands)
    if not cands:
        return []
    key = re.sub(r'[\s·:：\-—_《》()（）\[\]【】]', '', str(name))
    best = None
    for t, q in cands:
        nt = re.sub(r'[\s·:：\-—_《》()（）\[\]【】]', '', t)
        sc = 2 if nt == key else (1 if (nt and (key in nt or nt in key)) else 0)
        if best is None or sc > best[0]:
            best = (sc, q)
    if not best or best[0] == 0:
        return []
    av = requests.get('https://pcw-api.iqiyi.com/albums/album/avlistinfo',
                      params={'aid': best[1], 'page': 1, 'size': 120},
                      headers=h, timeout=timeout).json()
    dd = av.get('data') if isinstance(av, dict) else None
    if not isinstance(dd, dict):
        return []
    eps = dd.get('epsodelist') or dd.get('eps') or []
    out = []
    for e in eps:
        tv = str((e or {}).get('tvId') or '')
        if tv:
            out.append(tv)
    return out


def _iq_rows(tv, timeout=6):
    """爱奇艺官方弹幕：cmts.iqiyi.com/bullet/<tvId>/300_<n>.z（zlib），并发 12 页"""
    import threading
    import zlib as _z
    h = {'User-Agent': 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Safari/537.36',
         'Referer': 'https://www.iqiyi.com/'}
    pages = []
    lk = threading.Lock()

    def one(i):
        try:
            u = 'https://cmts.iqiyi.com/bullet/%s/%s/%s_300_%d.z' % (tv[-4:-2], tv[-2:], tv, i)
            rr = requests.get(u, headers=h, timeout=timeout)
            if rr.status_code != 200 or not rr.content:
                return
            raw = _z.decompress(bytearray(rr.content), 15 + 32).decode('utf-8', 'replace')
            with lk:
                pages.append(raw)
        except Exception:
            return

    ts = [threading.Thread(target=one, args=(i,), daemon=True) for i in range(1, 13)]
    [t.start() for t in ts]
    [t.join(timeout) for t in ts]
    rows = []
    for raw in pages:
        for block in re.findall(r'<bulletInfo>(.*?)</bulletInfo>', raw, re.S):
            m1 = re.search(r'<content>(.*?)</content>', block, re.S)
            m2 = re.search(r'<showTime>(.*?)</showTime>', block, re.S)
            if not m1 or not m2:
                continue
            try:
                sec = float(m2.group(1))
            except Exception:
                continue
            txt = re.sub(r'<[^>]+>', '', m1.group(1)).strip()
            if txt:
                rows.append((sec, txt))
    rows.sort(key=lambda x: x[0])
    return rows


_DMC = {}
_IQC = {}


def _official_rows(name, ep, budget=8.0):
    import threading
    key = (name, ep)
    hit = _DMC.get(key)
    if hit and hit[1] > time.time():
        return hit[0]
    res = [None]

    def run():
        try:
            tvs = _IQC.get(name)
            if tvs is None:
                tvs = _iq_tvids(name)
                _IQC[name] = tvs
            if not tvs:
                res[0] = []
                return
            tv = tvs[min(max(ep, 1), len(tvs)) - 1]
            res[0] = _iq_rows(tv)
        except Exception:
            res[0] = []

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(budget)
    rows = res[0] or []
    if rows:
        _DMC[key] = (rows, time.time() + 3600)
    return rows


def danmaku(name, ep):
    """返回壳要的 danmaku 列表：爱奇艺官方弹幕，走本机 XML 服务"""
    out = []
    if not name:
        return out
    try:
        rows = _official_rows(name, ep)
    except Exception:
        rows = []
    if rows:
        port = _dm_serve()
        if port:
            k = '%08x_%d' % (abs(hash((name, int(ep or 1)))) & 0xffffffff, int(ep or 1))
            _DM_SRV['data'][k] = _dm_xml(rows)
            out.append({'name': '爱奇艺官方弹幕',
                        'url': 'http://127.0.0.1:%d/dm/%s.xml' % (port, k)})
    return out
