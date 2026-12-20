# -*- coding: utf-8 -*-
"""
四大平台合体源（tx / iq / yk / mg 一文件）
- 编码：腾讯 wx / 爱奇艺 iq / 优酷 yk / 芒果 mg；搜索结果自动四平台合并
- 详情 id 形如 tx|<原 id> / iq|… / yk|… / mg|…，播放按前缀原路派回
- 每个平台原脚本完整内嵌（zlib+base64），运行时各自独立命名空间，互不干扰
- 生成脚本: build_four.py；源: wmz-five-src/src/{tencent,iqiyi,youku,mgtv}.py
"""
import base64
import concurrent.futures
import os
import tempfile
import threading
import time
import urllib.request
import urllib.parse
import json
import re
import zlib

_TAGS = ('tx', 'iq', 'yk', 'mg')
_NAMES = {'tx': '腾讯', 'iq': '爱奇艺', 'yk': '优酷', 'mg': '芒果'}
_B64 = {}
_NS = {}
_OBJ = {}
_SRC_EVENTS = {}
_OBJ_EVENTS = {}


_SRC_FILES = {'tx': 'tencent', 'iq': 'iqiyi', 'yk': 'youku', 'mg': 'mgtv'}
_SRC_Q = 'v=1430&k=tqP'
_POOL = {}
_SRC_BASE = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
             'gaijinxiang/wmz-five-src/main/src/',
             'https://cdn.jsdelivr.net/gh/gaijinxiang/wmz-five-src@main/src/',
             'https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/',
             'https://ghproxy.net/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/')



# ---------------- 四大平台弹幕（腾讯官方弹幕 → B站 XML，本机小服务中转） ----------------
_DM_H = {'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)',
         'Referer': 'https://v.qq.com/'}
_DM_ALBUM = {}
_DM_VIDS = {}
_DM_XC = {}
_DM_LOCK = threading.Lock()
_DM_SRV = None
_DM_PORT = 0
_DM_DIR = os.path.join(tempfile.gettempdir(), 'xmb_dmk')
_DM_ALBUM_FILE = os.path.join(tempfile.gettempdir(), 'xmb_dm_album.json')


def _dm_get(u, t=12):
    return urllib.request.urlopen(urllib.request.Request(u, headers=_DM_H), timeout=t).read()


def _dm_album_load():
    try:
        d = json.loads(open(_DM_ALBUM_FILE, encoding='utf-8').read())
        if isinstance(d, dict):
            _DM_ALBUM.update({str(k): str(v) for k, v in d.items() if k and v})
    except Exception:
        pass


def _dm_album_note(name, album):
    n = re.sub(r'\s+', '', str(name or ''))
    a = str(album or '').strip()
    if not n or not a or len(a) < 6:
        return
    if not (a.startswith('mzc') or a.isalnum()):
        return
    _DM_ALBUM[n] = a
    try:
        old = {}
        if os.path.exists(_DM_ALBUM_FILE):
            old = json.loads(open(_DM_ALBUM_FILE, encoding='utf-8').read()) or {}
        old[n] = a
        if len(old) > 800:
            old = dict(list(old.items())[-800:])
        open(_DM_ALBUM_FILE, 'w', encoding='utf-8').write(json.dumps(old, ensure_ascii=False))
    except Exception:
        pass


def _dm_album_of(name):
    if not _DM_ALBUM:
        _dm_album_load()
    n = re.sub(r'\s+', '', str(name or ''))
    if n in _DM_ALBUM:
        return _DM_ALBUM[n]
    for k, v in list(_DM_ALBUM.items()):
        if n and (n in k or k in n):
            return v
    return ''


def _dm_vids(album):
    now = time.time()
    hit = _DM_VIDS.get(album)
    if hit and now - hit[0] < 6 * 3600:
        return hit[1]
    try:
        raw = _dm_get('https://node.video.qq.com/x/api/float_vinfo2?cid=%s' % album)
        d = json.loads(raw.decode('utf-8', 'replace'))

        def _f(o):
            if isinstance(o, dict):
                if 'video_ids' in o:
                    return o
                for v in o.values():
                    r = _f(v)
                    if r:
                        return r
            return None

        vids = (_f(d) or {}).get('video_ids') or []
    except Exception:
        vids = []
    _DM_VIDS[album] = (now, vids)
    return vids


def _dm_tx_xml(vid, budget=9.0):
    now = time.time()
    hit = _DM_XC.get(vid)
    if hit and now - hit[0] < 6 * 3600:
        return hit[1]
    try:
        p = os.path.join(_DM_DIR, vid + '.xml')
        if os.path.exists(p) and now - os.path.getmtime(p) < 6 * 3600:
            data = open(p, 'rb').read()
            if len(data) > 200:
                _DM_XC[vid] = (now, data)
                return data
    except Exception:
        pass
    t0 = time.time()
    items = []
    try:
        base = json.loads(_dm_get('https://dm.video.qq.com/barrage/base/' + vid).decode('utf-8', 'replace'))
        keys = sorted((base.get('segment_index') or {}).keys(), key=lambda x: int(x))
    except Exception:
        keys = []

    def _one(k):
        try:
            s = int(k)
            u = 'https://dm.video.qq.com/barrage/segment/%s/t/v1/%d/%d' % (vid, s, s + 30000)
            j = json.loads(_dm_get(u).decode('utf-8', 'replace'))
            r = []
            for it in (j.get('barrage_list') or []):
                try:
                    c = str(it.get('content') or '').replace('\n', ' ').strip()
                    if c:
                        r.append((int(float(it.get('time_offset') or 0)) / 1000.0, c))
                except Exception:
                    pass
            return r
        except Exception:
            return []

    if keys:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            for r in ex.map(_one, keys):
                items.extend(r)
                if time.time() - t0 > budget:
                    break
    items.sort()
    esc = [(t, c.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')) for t, c in items]
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com</chatserver>'
            '<chatid>%s</chatid><mission>0</mission><maxlimit>99999</maxlimit>' % vid)
    body = ''.join('<d p="%.2f,1,25,16777215,0,0,0,0">%s</d>' % (t, c) for t, c in esc)
    data = (head + body + '</i>').encode('utf-8')
    _DM_XC[vid] = (now, data)
    try:
        if not os.path.isdir(_DM_DIR):
            os.makedirs(_DM_DIR, exist_ok=True)
        import gzip as _gz
        open(os.path.join(_DM_DIR, vid + '.xml'), 'wb').write(data)
    except Exception:
        pass
    return data


def _dm_serve():
    global _DM_SRV, _DM_PORT
    if _DM_SRV is not None:
        return _DM_PORT
    try:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import urllib.parse as _up

        class _H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_GET(self):
                try:
                    q = _up.parse_qs(_up.urlparse(self.path).query)
                    vid = (q.get('vid') or [''])[0]
                    if not re.match(r'^[A-Za-z0-9_\-]{6,40}$', vid or ''):
                        self.send_response(400)
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    try:
                        data = _dm_tx_xml(vid)
                    except Exception:
                        data = b'<?xml version="1.0"?><i></i>'
                    try:
                        import gzip as _gz
                        _g = 'gzip' in (self.headers.get('Accept-Encoding') or '').lower()
                        if _g:
                            data = _gz.compress(data, 6)
                    except Exception:
                        _g = False
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/xml; charset=utf-8')
                    if _g:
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

        srv = ThreadingHTTPServer(('127.0.0.1', 0), _H)
        srv.daemon_threads = True
        _DM_PORT = int(srv.server_address[1])
        _DM_SRV = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return _DM_PORT
    except Exception:
        return 0


def _dm_url(name, ep):
    try:
        album = _dm_album_of(name)
        if not album:
            return ''
        vids = _dm_vids(album)
        ep = int(ep or 0)
        if not vids or ep < 1 or ep > len(vids):
            return ''
        port = _dm_serve()
        if not port:
            return ''
        return 'http://127.0.0.1:%d/dm?vid=%s' % (port, vids[ep - 1])
    except Exception:
        return ''


def _dm_push(u):
    def _run():
        try:
            q = ('http://127.0.0.1:9978/action?do=refresh&type=danmaku&path='
                 + urllib.parse.quote(u, safe=''))
            urllib.request.urlopen(urllib.request.Request(q, headers={'User-Agent': 'okhttp/3.12.0'}), timeout=1).read()
        except Exception:
            pass
    try:
        threading.Thread(target=_run, daemon=True).start()
    except Exception:
        pass
# ---------------- 弹幕结束 ----------------


_DETAIL_CACHE = {}
_DETAIL_CACHE_TTL = 6 * 3600
_DETAIL_LOCK = threading.Lock()
_WARM_LOCK = threading.Lock()
_WARMING = set()


def _detail_cache_get(key):
    with _DETAIL_LOCK:
        row = _DETAIL_CACHE.get(str(key))
    if not isinstance(row, tuple) or len(row) != 2:
        return None
    ts, data = row
    if time.time() - float(ts or 0) > _DETAIL_CACHE_TTL:
        return None
    return json.loads(json.dumps(data, ensure_ascii=False))


def _detail_cache_put(key, data):
    if not isinstance(data, dict) or not (data.get('list') or []):
        return
    with _DETAIL_LOCK:
        _DETAIL_CACHE[str(key)] = (time.time(), json.loads(json.dumps(data, ensure_ascii=False)))
        if len(_DETAIL_CACHE) > 200:
            for _k in sorted(_DETAIL_CACHE, key=lambda k: float(_DETAIL_CACHE[k][0] or 0))[:50]:
                _DETAIL_CACHE.pop(_k, None)

_SRC_CACHE_TTL = 12 * 3600
_SRC_CACHE_DIR = os.path.join(tempfile.gettempdir(), 'hg_src_cache')


def _src_cache_path(name):
    return os.path.join(_SRC_CACHE_DIR, '%s_%s.py' % (name, _SRC_Q.replace('=', '').replace('&', '_')))


def _src(tag):
    """运行时按需下载子脚本（文件里不内嵌，避免盒子把 base64 渲染成乱码）。

    2026-12-19：原来每次都现下、超时 25 秒、依次试 4 个镜像，
    一次冷启动能把「四平台」搜索拖到 17 秒、详情 13 秒——这就是详情页卡的根因。
    现在脚本落盘缓存 12 小时，命中直接读本地；单次下载超时压到 8 秒。
    """
    if tag in _POOL:
        ev = _SRC_EVENTS.get(tag)
        if ev is not None:
            ev.wait(20)
        return _POOL.get(tag) or ''
    _POOL[tag] = None
    _ev = threading.Event()
    _SRC_EVENTS[tag] = _ev
    try:
        return _src_load(tag)
    finally:
        _ev.set()


def _src_load(tag):
    name = _SRC_FILES.get(tag)
    if not name:
        return ''
    path = _src_cache_path(name)
    try:
        if time.time() - os.path.getmtime(path) < _SRC_CACHE_TTL:
            with open(path, 'r', encoding='utf-8', errors='replace') as fp:
                txt = fp.read()
            if len(txt) > 1000 and 'def ' in txt:
                _POOL[tag] = txt
                return txt
    except Exception:
        pass
    for base in _SRC_BASE:
        try:
            u = '%s%s.py?%s' % (base, name, _SRC_Q)
            req = urllib.request.Request(u, headers={'User-Agent': 'okhttp/4.12.0'})
            txt = urllib.request.urlopen(req, timeout=8).read().decode('utf-8', 'replace')
            if len(txt) > 1000 and 'def ' in txt:
                _POOL[tag] = txt
                try:
                    os.makedirs(_SRC_CACHE_DIR, exist_ok=True)
                    tmp = path + '.tmp'
                    with open(tmp, 'w', encoding='utf-8') as fp:
                        fp.write(txt)
                    os.replace(tmp, path)
                except Exception:
                    pass
                return txt
        except Exception:
            continue
    return ''


def _preload_all(wait=0.0):
    """并发预热四个平台的子脚本：首页/搜索在跑的时候，详情要用的脚本已经在下载了。"""
    ths = []
    for t in _TAGS:
        if t in _POOL:
            continue
        th = threading.Thread(target=lambda _t=t: _obj(_t), daemon=True)
        th.start()
        ths.append(th)
    if wait and ths:
        end = time.time() + float(wait)
        for th in ths:
            left = end - time.time()
            if left <= 0:
                break
            th.join(left)


def _obj(tag):
    """按平台懒加载：各自独立命名空间，互不污染"""
    if tag in _OBJ:
        ev = _OBJ_EVENTS.get(tag)
        if ev is not None:
            ev.wait(30)
        return _OBJ.get(tag)
    _OBJ[tag] = None
    _ev = threading.Event()
    _OBJ_EVENTS[tag] = _ev
    try:
        return _obj_load(tag)
    finally:
        _ev.set()


def _obj_load(tag):
    src = _src(tag)
    if not src:
        return None
    try:
        ns = {'__name__': 'plat_%s' % tag}
        _NS[tag] = ns
        exec(compile(src, 'plat_%s.py' % tag, 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _OBJ[tag] = o
        return o
    except Exception:
        return None


def _split(tag_id):
    s = str(tag_id or '')
    if '|' in s:
        t, rest = s.split('|', 1)
        if t in _TAGS:
            return t, rest
    return '', s


def _tag_play_urls(tag, pu):
    out = []
    for grp in str(pu or '').split('$$$'):
        segs = []
        for sg in grp.split('#'):
            if not sg:
                continue
            if '$' in sg:
                t, sid = sg.split('$', 1)
                segs.append('%s$%s|%s' % (t, tag, sid))
            else:
                segs.append('%s|%s' % (tag, sg))
        out.append('#'.join(segs))
    return '$$$'.join(out)


class Spider:
    def __init__(self):
        self._tags = list(_TAGS)

    def init(self, extend=''):
        ext = str(extend or '').strip().lower()
        want = [t for t in re.split(r'[^a-z]+', ext) if t in _TAGS]
        self._tags = want or list(_TAGS)
        try:
            _preload_all()
        except Exception:
            pass
        return None

    def getName(self):
        return '四平台合体'

    def isVideoFormat(self, url):
        return any(str(url).lower().split('?')[0].endswith(x)
                   for x in ('.m3u8', '.mp4', '.mkv', '.flv'))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        for o in list(_OBJ.values()):
            try:
                o.destroy()
            except Exception:
                pass

    def _first(self):
        for t in self._tags:
            o = _obj(t)
            if o:
                return t, o
        return None, None

    def homeContent(self, filter=False):
        out = []
        for t in self._tags:
            o = _obj(t)
            if not o:
                continue
            try:
                r = o.homeContent(filter) or {}
            except Exception:
                continue
            for c in (r.get('class') or []):
                try:
                    c2 = dict(c)
                    c2['type_id'] = '%s|%s' % (t, c.get('type_id'))
                    c2['type_name'] = '%s·%s' % (_NAMES.get(t, t), c.get('type_name'))
                    out.append(c2)
                except Exception:
                    pass
        t0 = self._tags[0]
        o0 = _obj(t0)
        vids = []
        if o0:
            try:
                vids = (o0.homeContent(filter) or {}).get('list') or []
            except Exception:
                vids = []
        for it in vids:
            try:
                it['vod_id'] = '%s|%s' % (t0, it.get('vod_id'))
            except Exception:
                pass
        return {'class': out, 'list': vids}

    def homeVideoContent(self):
        t, o = self._first()
        if not o:
            return {'list': []}
        try:
            r = o.homeVideoContent() or {}
        except Exception:
            r = {}
        for it in (r.get('list') or []):
            try:
                if not str(it.get('vod_id') or '').startswith(t + '|'):
                    it['vod_id'] = '%s|%s' % (t, it.get('vod_id'))
            except Exception:
                pass
        return r

    def categoryContent(self, tid, pg, filter, extend=''):
        tag, rest = _split(tid)
        if not tag:
            tag, rest = self._tags[0], str(tid)
        o = _obj(tag) or self._first()[1]
        if not o:
            return {'list': [], 'page': int(pg or 1), 'pagecount': 1, 'limit': 20, 'total': 0}
        try:
            r = o.categoryContent(rest, pg, filter, extend)
        except Exception:
            r = {}
        r = r if isinstance(r, dict) else {}
        for it in (r.get('list') or []):
            try:
                if not str(it.get('vod_id') or '').startswith(tag + '|'):
                    it['vod_id'] = '%s|%s' % (tag, it.get('vod_id'))
            except Exception:
                pass
        return r

    def searchContent(self, key, quick=False, pg='1'):
        first_page = str(pg or '1') == '1'
        try:
            _preload_all(wait=6.0)
        except Exception:
            pass
        res = {}

        def _one(t):
            o = _obj(t)
            if not o:
                return
            try:
                res[t] = o.searchContent(key, quick, pg) or {}
            except Exception:
                res[t] = {}

        try:
            import threading as _th
            ths = [_th.Thread(target=_one, args=(t,)) for t in self._tags]
            for th in ths:
                th.start()
            for th in ths:
                th.join(12)
        except Exception:
            for t in self._tags:
                _one(t)

        k = re.sub(r'\s+', '', str(key or ''))
        cand = []
        for t in self._tags:
            for it in ((res.get(t) or {}).get('list') or []):
                nm = re.sub(r'\s+', '', str(it.get('vod_name') or ''))
                if not nm or not k:
                    continue
                if nm == k:
                    rank = 0
                elif nm.startswith(k) or k.startswith(nm):
                    rank = 1
                elif k in nm:
                    rank = 2
                else:
                    continue
                cand.append((rank, len(nm), t, it))

        cand.sort(key=lambda x: (x[0], x[1]))
        out, seen = [], set()
        for _r, _ln, t, it in cand:
            nm = re.sub(r'\s+', '', str(it.get('vod_name') or ''))
            if nm in seen:
                continue
            seen.add(nm)
            it = dict(it)
            it['vod_id'] = '%s|%s' % (t, it.get('vod_id') or '')
            # 来源·年份·分类·原备注：卡片上一眼看出是哪家、哪年、什么类型
            _rk = str(it.get('vod_remarks') or '').strip()
            _nmc = re.sub(r'\s+', '', str(it.get('vod_name') or ''))
            if _rk and _nmc and (_nmc in re.sub(r'\s+', '', _rk) or re.sub(r'\s+', '', _rk) in _nmc):
                _rk = ''
            if _rk and not re.search(r'\d', _rk) and len(_rk) > 6:
                _rk = ''
            it['_rk0'] = _rk
            _yr = str(it.get('vod_year') or '').strip()
            _ty = str(it.get('vod_type') or '').strip()
            _ar = str(it.get('vod_area') or '').strip()
            _bits = [_NAMES.get(t, t)]
            if _yr:
                _bits.append(_yr)
            if _ty:
                _bits.append(_ty)
            elif _ar:
                _bits.append(_ar)
            if _rk and _rk not in _bits:
                _bits.append(_rk)
            it['vod_remarks'] = ' · '.join(_bits)
            out.append(it)
            if len(out) >= 30:
                break
        # 集数：先跨平台互借（同名剧别家可能写着「全36集/更新至24集」），再从腾讯浮层补已更新集数
        try:
            import json as _js
            _rkmap = {}
            for _x in out:
                _n2 = re.sub(r'\s+', '', str(_x.get('vod_name') or ''))
                _q = str(_x.get('_rk0') or '')
                if _q and re.search(r'\d', _q):
                    _rkmap.setdefault(_n2, _q)
            for _x in out:
                if not str(_x.get('_rk0') or '').strip():
                    _n2 = re.sub(r'\s+', '', str(_x.get('vod_name') or ''))
                    if _n2 in _rkmap:
                        _x['_rk0'] = _rkmap[_n2]

            def _tx_eps(album):
                try:
                    u = 'https://node.video.qq.com/x/api/float_vinfo2?cid=%s' % album
                    rq = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0 Chrome/122', 'Referer': 'https://v.qq.com/'})
                    b = urllib.request.urlopen(rq, timeout=8).read().decode('utf-8', 'replace')
                    d = _js.loads(re.sub(r'^[^(]*\(', '', b).rstrip(')')) if b[:1] in 'Qq' else _js.loads(b)
                    def _f(o):
                        if isinstance(o, dict):
                            if 'video_ids' in o:
                                return o
                            for v in o.values():
                                r = _f(v)
                                if r:
                                    return r
                        return None
                    c = _f(d) or {}
                    vids = c.get('video_ids') or []
                    if not vids:
                        return 0
                    # 条数会把预告/彩蛋算进来；取最后一集的官方标题「剧名_36」，用集号当准数
                    for _vid in (vids[-1], vids[-2] if len(vids) > 1 else ''):
                        if not _vid:
                            continue
                        try:
                            u2 = 'https://vv.video.qq.com/getinfo?vids=%s&platform=10201&otype=json&defn=shd&charge=0&qn=0' % _vid
                            b2 = urllib.request.urlopen(urllib.request.Request(u2, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://v.qq.com/'}), timeout=8).read().decode('utf-8', 'replace')
                            mm = re.search(r'"ti":"([^"]*)"', b2)
                            if mm:
                                tt = str(mm.group(1))
                                nm2 = re.search(r'第\s*(\d+)\s*集', tt) or re.search(r'_\s*(\d+)\s*$', tt) or re.search(r'(\d+)\s*$', tt)
                                if nm2:
                                    return int(nm2.group(1))
                        except Exception:
                            continue
                    return len(vids)
                except Exception:
                    return 0

            def _xf_eps(raw):
                try:
                    fx = (_NS.get('tx') or {}).get('_xf_detail')
                    if not fx:
                        return 0
                    r = fx(str(raw).split('|')[-1])
                    it = (r.get('list') or [{}])[0]
                    pu = str(it.get('vod_play_url') or '').split('$$$')[0]
                    return len([s for s in pu.split('#') if s])
                except Exception:
                    return 0

            _mo = [x for x in out if not re.search(r'\d', str(x.get('_rk0') or '')) and re.search(r'XF\|', str(x.get('vod_id') or ''))][:8]
            if _mo:
                with concurrent.futures.ThreadPoolExecutor(max_workers=6) as _ex2:
                    _res2 = list(_ex2.map(lambda x: _xf_eps(str(x.get('vod_id') or '')), _mo))
                for _x, _num in zip(_mo, _res2):
                    if _num:
                        _x['_rk0'] = '已更%d集' % _num
            _tq = [x for x in out if str(x.get('vod_id') or '').startswith('tx|') and not str(x.get('_rk0') or '').strip()][:12]
            if _tq:
                with concurrent.futures.ThreadPoolExecutor(max_workers=6) as _ex:
                    _res = list(_ex.map(lambda x: _tx_eps(str(x.get('vod_id') or '').split('|', 1)[1]), _tq))
                for _x, _num in zip(_tq, _res):
                    if _num:
                        _x['_rk0'] = '已更%d集' % _num

            for _x in out:
                _rk = str(_x.pop('_rk0', '') or '').strip()
                _tag = str(_x.get('vod_id') or '').split('|', 1)[0]
                _yr = str(_x.get('vod_year') or '').strip()
                _ty = str(_x.get('vod_type') or '').strip()
                _ar = str(_x.get('vod_area') or '').strip()
                _bits = [_NAMES.get(_tag, _tag)]
                if _yr and not re.fullmatch(r'(19[5-9]\d|20\d{2})', _yr):
                    _yr = ''
                if _yr:
                    _bits.append(_yr)
                if _ty:
                    _bits.append(_ty)
                elif _ar:
                    _bits.append(_ar)
                if _rk:
                    _bits.append(_rk)
                _x['vod_remarks'] = ' · '.join(_bits)
        except Exception:
            for _x in out:
                _rk = str(_x.pop('_rk0', '') or '').strip()
                _tag = str(_x.get('vod_id') or '').split('|', 1)[0]
                _bits = [_NAMES.get(_tag, _tag)]
                _yr = str(_x.get('vod_year') or '').strip()
                if _yr and not re.fullmatch(r'(19[5-9]\d|20\d{2})', _yr):
                    _yr = ''
                if _yr:
                    _bits.append(_yr)
                if _rk:
                    _bits.append(_rk)
                _x['vod_remarks'] = ' · '.join(_bits)
        if not first_page:
            out = []
        try:
            # 每个平台各预热一条（前三条覆盖最常见的选择），用户点进去时详情已在本地
            _warm_targets, _tag_cnt = [], {}
            for _it in out[:4]:
                _vid = str(_it.get('vod_id') or '')
                _tg = _vid.split('|', 1)[0]
                if not _vid:
                    continue
                if _tag_cnt.get(_tg, 0) >= 2:   # 同平台最多预热两条，避免并发打爆接口
                    continue
                _tag_cnt[_tg] = _tag_cnt.get(_tg, 0) + 1
                _warm_targets.append(_vid)
                if len(_warm_targets) >= 3:
                    break
            for _warm in _warm_targets:
                with _WARM_LOCK:
                    _need = _warm not in _WARMING
                    if _need:
                        _WARMING.add(_warm)
                if not _need:
                    continue

                def _warm_detail(_vid=_warm):
                    try:
                        self.detailContent([_vid])
                    except Exception:
                        pass
                    finally:
                        with _WARM_LOCK:
                            _WARMING.discard(_vid)

                threading.Thread(target=_warm_detail, daemon=True).start()
        except Exception:
            pass
        return {'list': out, 'page': int(pg) if str(pg).isdigit() else 1,
                'pagecount': 1, 'limit': 30, 'total': len(out)}

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        _hit = _detail_cache_get(raw)
        if _hit is not None:
            return _hit
        tag, rest = _split(raw)
        if not tag:
            # 首页推荐等场景可能给的是裸 id：默认按第一个平台解析
            tag, rest = self._tags[0], str(raw)
        try:
            _preload_all(wait=4.0)
        except Exception:
            pass
        o = _obj(tag)
        if not o:
            return {'list': []}
        try:
            r = o.detailContent([rest]) or {}
        except Exception:
            return {'list': []}
        try:
            it = (r.get('list') or [{}])[0]
            if it:
                it['vod_id'] = '%s|%s' % (tag, it.get('vod_id') or rest)
                if tag == 'tx':
                    try:
                        _dm_album_note(it.get('vod_name'), rest)
                    except Exception:
                        pass
                it['vod_play_url'] = _tag_play_urls(tag, it.get('vod_play_url'))
                # 详情页只留平台官方线，网盘线一律不挂（网盘走独立站点搜索）
                _f = str(it.get('vod_play_from') or '')
                _u = str(it.get('vod_play_url') or '')
                if _f and _u:
                    _pan = ('夸克', '觅盘', '趣盘', '双星', '八零', '网盘', 'UC', '百度', '115', '迅雷', '阿里')
                    _fl, _ul = [], []
                    for _a, _b in zip(_f.split('$$$'), _u.split('$$$')):
                        if not _a or not _b:
                            continue
                        if any(_k in _a for _k in _pan):
                            continue
                        _fl.append(_a)
                        _ul.append(_b)
                    if _fl:
                        it['vod_play_from'] = '$$$'.join(_fl)
                        it['vod_play_url'] = '$$$'.join(_ul)
        except Exception:
            pass
        try:
            _detail_cache_put(raw, r)
        except Exception:
            pass
        return r

    def playerContent(self, flag, id, vipFlags=None):
        tag, rest = _split(id)
        if not tag:
            return {'parse': 0, 'url': '', 'header': {}}
        o = _obj(tag)
        if not o:
            return {'parse': 0, 'url': '', 'header': {}}
        try:
            r = o.playerContent(flag, rest, vipFlags) or {}
        except Exception:
            r = {}
        if not isinstance(r, dict):
            return {'parse': 0, 'url': '', 'header': {}}
        try:
            _p = str(rest).split('|')
            _nm = _p[1] if len(_p) > 2 else ''
            _ep = int(_p[2]) if len(_p) > 2 and str(_p[2]).isdigit() else 0
            if tag == 'tx' and _nm and _ep and r.get('url'):
                _u = _dm_url(_nm, _ep)
                if _u:
                    r['danmaku'] = [{'name': '四大平台弹幕', 'url': _u}]
                    r['danmu'] = _u
                    r['danmaku_url'] = _u
                    _dm_push(_u)
        except Exception:
            pass
        return r
