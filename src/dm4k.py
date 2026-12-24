# -*- coding: utf-8 -*-
# 四平台官方弹幕模块（腾讯 / 爱奇艺 / 优酷 / 芒果，全部国内直连）
# 从 four_in_one.py 抽出，供 4K专区 等其它源复用：dm_url(剧名, 集号) 返回本机弹幕服务地址
import base64
import concurrent.futures
import json
import os
import re
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zlib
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


_DM_EPMAP = {}
_DM_NAME = {}
_DM_MAP_FILE = os.path.join(tempfile.gettempdir(), 'xmb_dm_epmap.json')


def _dm_map_load():
    try:
        d = json.loads(open(_DM_MAP_FILE, encoding='utf-8').read())
        for k, v in (d.get('ep') or {}).items():
            t, _, sid = k.partition('\x01')
            _DM_EPMAP[(t, sid)] = int(v)
        _DM_NAME.update({str(k): str(v) for k, v in (d.get('name') or {}).items()})
    except Exception:
        pass


def _dm_note_eps(tag, name, pu):
    """把 (平台, 该集 id) -> 集号 记下来，供 id 里不含集号的线路兜底。"""
    try:
        nm = re.sub(r'\s+', '', str(name or ''))
        if nm:
            _DM_NAME[tag] = nm
        n = 0
        for grp in str(pu or '').split('$$$'):
            for i, seg in enumerate([x for x in grp.split('#') if x], 1):
                sid = seg.split('$', 1)[-1]
                if '|' in sid:
                    sid = sid.split('|', 1)[1]
                if sid:
                    _DM_EPMAP[(tag, sid)] = i
                n += 1
        if n:
            _dm_map_save()
    except Exception:
        pass


def _dm_map_save():
    try:
        if len(_DM_EPMAP) > 40000:
            return
        d = {'ep': {'%s\x01%s' % (k[0], k[1]): v for k, v in list(_DM_EPMAP.items())[-30000:]},
             'name': dict(list(_DM_NAME.items())[-200:])}
        open(_DM_MAP_FILE, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))
    except Exception:
        pass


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
    n = _dm_norm(name)
    if not n:
        return ''
    for k, v in list(_DM_ALBUM.items()):
        if _dm_norm(k) == n:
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


def _dm_host():
    """壳会把 127.0.0.1 改写成自己的代理口（502），弹幕中转走本机局域网 IP。"""
    ip = getattr(_dm_host, '_ip', '')
    if ip:
        return ip
    ip = ''
    try:
        import socket as _s
        u = _s.socket(_s.AF_INET, _s.SOCK_DGRAM)
        u.settimeout(0.35)
        try:
            u.connect(('223.5.5.5', 53))
            ip = u.getsockname()[0]
        finally:
            u.close()
    except Exception:
        ip = ''
    if (not ip) or ip.startswith('127.') or ip.startswith('169.254.'):
        ip = ''
        try:
            import socket as _s
            for info in _s.getaddrinfo(_s.gethostname(), None, _s.AF_INET):
                a = info[4][0]
                if a and not a.startswith('127.') and not a.startswith('169.254.'):
                    ip = a
                    break
        except Exception:
            ip = ''
    if (not ip) or ip.startswith('127.') or ip.startswith('169.254.'):
        ip = '127.0.0.1'
    _dm_host._ip = ip
    return _dm_host._ip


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
                    _nm = _up.unquote((q.get('n') or [''])[0])
                    _ep = (q.get('ep') or ['1'])[0]
                    _tg = (q.get('t') or [''])[0]
                    try:
                        if _tg == 'all':
                            data = _dm_all(_nm, _ep) or b''
                        else:
                            data = _dm_fetch(_nm, _ep, _tg) or b''
                    except Exception:
                        data = b''
                    if len(data) < 60:
                        data = b'<?xml version="1.0" encoding="UTF-8"?><i></i>'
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

        srv = ThreadingHTTPServer(('0.0.0.0', 0), _H)
        srv.daemon_threads = True
        _DM_PORT = int(srv.server_address[1])
        _DM_SRV = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return _DM_PORT
    except Exception:
        return 0


def _dm_norm(s):
    t = str(s or '')
    t = t.replace('（', '(').replace('）', ')').replace('：', ':').replace('，', ',')
    t = re.sub(r'[\s·:：\-—_、,，.。!！?？《》<>\[\]()（）]', '', t)
    return t.lower()


def _dm_clean(s):
    t = _dm_norm(s)
    t = re.sub(r'第[一二三四五六七八九十\d]+[季部]', '', t)
    for w in ('4k', '蓝光', '高清', '超清', 'hd', '合集', '全集', '聚合', '普通话', '国语', '粤语', 'tv版', '完整版', '未删减'):
        t = t.replace(w, '')
    return t


_TX_SEARCH = ('https://pbaccess.video.qq.com/trpc.videosearch.mobile_search.'
              'MultiTerminalSearch/MbSearch?vplatform=2')


def _tx_album_search(name):
    """直接问腾讯搜索接口要 album（不依赖 tencent.py 子源）"""
    kw = re.sub(r'\s+', '', str(name or ''))
    if not kw:
        return ''
    for attempt in range(2):
        body = {
            'version': '25042201', 'clientType': 1, 'filterValue': '',
            'uuid': 'tx-dm-%d-%d' % (int(time.time()), attempt), 'retry': 0,
            'query': kw, 'pagenum': 0, 'isPrefetch': True, 'pagesize': 30,
            'queryFrom': 0, 'searchDatakey': '', 'transInfo': '', 'isneedQc': True,
            'preQid': '', 'adClientInfo': '',
            'extraInfo': {'isNewMarkLabel': '1', 'multi_terminal_pc': '1', 'themeType': '1',
                          'sugRelatedIds': '{}', 'appVersion': ''},
        }
        try:
            req = urllib.request.Request(
                _TX_SEARCH, data=json.dumps(body).encode('utf-8'),
                headers={'Content-Type': 'application/json',
                         'User-Agent': _DM_H['User-Agent'],
                         'Origin': 'https://v.qq.com', 'Referer': 'https://v.qq.com/'},
                method='POST')
            txt = urllib.request.urlopen(req, timeout=15).read().decode('utf-8', 'replace')
            j = json.loads(txt)
        except Exception:
            time.sleep(0.3)
            continue
        data = j.get('data') or {}
        rows = list((data.get('normalList') or {}).get('itemList') or [])
        for box in (data.get('areaBoxList') or []):
            rows += list((box or {}).get('itemList') or [])
        n0 = _dm_norm(kw)
        c0 = _dm_clean(kw)
        hit = ''
        for row in rows:
            if not isinstance(row, dict):
                continue
            doc = row.get('doc') or {}
            info = row.get('videoInfo') or {}
            aid = str(doc.get('id') or '').strip()
            title = doc.get('title') or info.get('title') or ''
            if not aid:
                continue
            tn = _dm_norm(title)
            if tn == n0 or (c0 and _dm_clean(title) == c0):
                return aid
            if not hit and n0 and len(n0) >= 2 and n0 in tn:
                hit = aid
        if hit:
            return hit
        if rows:
            return ''
    return ''


def _dm_album_search(name):
    """按剧名找腾讯 album；只认归一化后完全同名，宁缺勿错。"""
    n = _dm_norm(name)
    c = _dm_clean(name)
    if not n:
        return ''
    try:
        aid = _tx_album_search(name)
        if aid:
            _dm_album_note(name, aid)
            return aid
    except Exception:
        pass
    return ''


def _dm_resolve(name, ep):
    """剧名 + 集号 → vid；任何一环拿不到就返回空。"""
    n = re.sub(r'\s+', '', str(name or ''))
    if not n:
        return ''
    album = _dm_album_of(n) or _dm_album_search(n)
    if not album:
        return ''
    vids = _dm_vids(album)
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if not vids or ep < 1 or ep > len(vids):
        return ''
    return vids[ep - 1]


def _dm_warm(name):
    """详情阶段后台预热：把 album 和 vids 提前拉好，开播时只剩抓弹幕。"""
    def _run():
        try:
            album = _dm_album_of(name) or _dm_album_search(name)
            if album:
                _dm_vids(album)
        except Exception:
            pass
    try:
        threading.Thread(target=_run, daemon=True).start()
    except Exception:
        pass


_DM3_BASE = 'https://dm.66608880.xyz/87654321'
_DM3_C = {}
_DM3_DIR = os.path.join(tempfile.gettempdir(), 'xmb_dm3')
_DM3_LOCK = threading.Lock()


def _dm3_get(path, timeout=20, retries=2):
    last = None
    for i in range(max(1, retries)):
        try:
            req = urllib.request.Request(_DM3_BASE + path, headers={'User-Agent': 'okhttp/3.12.0'})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception as e:
            last = e
            time.sleep(0.6)
    return b''


def _dm3_search(name):
    """按剧名在 dm3 里找片，返回 (候选集号 -> episodeId)。"""
    key = _dm_norm(name)
    if not key:
        return {}
    with _DM3_LOCK:
        hit = _DM3_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    raw = _dm3_get('/api/v2/search/episodes?anime=' + urllib.parse.quote(str(name)))
    m = {}
    try:
        an = (json.loads(raw.decode('utf-8', 'replace')).get('animes') or []) if raw else []
    except Exception:
        an = []
    n = _dm_norm(name)
    c = _dm_clean(name)
    best, bs = None, 0
    for a in an:
        t = str(a.get('animeTitle') or '')
        tn = _dm_norm(re.split(r'[（(\[【]', t)[0])
        tc = _dm_clean(tn)
        sc = 3 if tn == n else (2 if (c and tc == c) else 0)
        if sc > bs:
            best, bs = a, sc
    if best and bs:
        for e in (best.get('episodes') or []):
            t = str(e.get('episodeTitle') or '')
            mm = re.search(r'第\s*(\d+)\s*集', t) or re.search(r'(\d+)', t)
            eid = e.get('episodeId')
            if mm and eid:
                m.setdefault(int(mm.group(1)), str(eid))
    with _DM3_LOCK:
        _DM3_C[key] = (time.time(), m)
    return m


def _dm3_xml(name, ep):
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if ep < 1:
        return b''
    m = _dm3_search(name)
    eid = m.get(ep) or ''
    if not eid:
        return b''
    now = time.time()
    p = os.path.join(_DM3_DIR, eid + '.xml')
    try:
        if os.path.exists(p) and now - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass
    d = _dm3_get('/api/v2/comment/%s?withRelated=true&format=xml' % eid, timeout=25, retries=2)
    if len(d) > 200:
        try:
            if not os.path.isdir(_DM3_DIR):
                os.makedirs(_DM3_DIR, exist_ok=True)
            open(p, 'wb').write(d)
        except Exception:
            pass
    return d if len(d) > 60 else b''


# ---------------- 爱奇艺官方弹幕 ----------------
_IQ_C = {}


def _iq_album(name):
    key = _dm_norm(name)
    hit = _IQ_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1], hit[2]
    aid, title = '', ''
    try:
        u = ('https://search.video.iqiyi.com/o?if=html5&key=%s&pageNum=1&pageSize=12'
             % urllib.parse.quote(re.sub(r'\s+', '', str(name))))
        d = json.loads(_dm_get(u).decode('utf-8', 'replace'))
        best = None
        for x in ((d.get('data') or {}).get('docinfos') or []):
            a = x.get('albumDocInfo') or {}
            t = str(a.get('albumTitle') or '')
            if _dm_norm(t) == key:
                aid, title = a.get('albumId'), t
                break
            if best is None and key and key in _dm_norm(t):
                best = (a.get('albumId'), t)
        if not aid and best:
            aid, title = best
    except Exception:
        pass
    _IQ_C[key] = (time.time(), aid, title)
    return aid, title


def _iq_eps(aid):
    out = {}
    for p in range(1, 4):
        try:
            u = 'https://pcw-api.iqiyi.com/albums/album/avlistinfo?aid=%s&page=%d&size=50' % (aid, p)
            d = json.loads(_dm_get(u).decode('utf-8', 'replace'))
        except Exception:
            break
        _data = d.get('data') if isinstance(d, dict) else None
        lst = (_data.get('epsodelist') if isinstance(_data, dict) else None) or []
        if not lst:
            break
        for e in lst:
            n = e.get('itemNumber') or e.get('order')
            m = re.search(r'第\s*(\d+)\s*集', str(e.get('name') or ''))
            if m:
                n = int(m.group(1))
            try:
                n = int(n or 0)
            except Exception:
                n = 0
            if n and e.get('tvId') and n not in out:
                out[n] = str(e.get('tvId'))
    return out


def _iq_seg(tvid, n):
    s_ = str(tvid)
    u = 'https://cmts.iqiyi.com/bullet/%s/%s/%s_300_%d.z' % (s_[-4:-2], s_[-2:], s_, n)
    try:
        raw = _dm_get(u, 12)
        try:
            return zlib.decompress(raw).decode('utf-8', 'replace')
        except Exception:
            import gzip as _gz
            return _gz.decompress(raw).decode('utf-8', 'replace')
    except Exception:
        return ''


def _iq_xml(name, ep):
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if ep < 1:
        return b''
    aid, title = _iq_album(name)
    if not aid:
        return b''
    m = _iq_eps(aid)
    tv = m.get(ep)
    if not tv:
        return b''
    p = os.path.join(_DM3_DIR, 'iq_%s.xml' % tv)
    try:
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        txts = list(ex.map(lambda n: _iq_seg(tv, n), range(1, 17)))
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
            if not os.path.isdir(_DM3_DIR):
                os.makedirs(_DM3_DIR, exist_ok=True)
            open(p, 'wb').write(data)
        except Exception:
            pass
    return data


# ---------------- 优酷官方弹幕 ----------------
_YK_LOCK = threading.Lock()
_YK_OP = None
_YK_TK = {'t': 0, 'v': ''}
_YK_C = {}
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
    op = _yk_opener()
    for c in op._dm_jar:
        if c.name == '_m_h5_tk':
            return str(c.value).split('_')[0]
    return ''


def _yk_call(obj):
    import hashlib
    op = _yk_opener()
    data = json.dumps(obj, separators=(',', ':'))
    t = str(int(time.time() * 1000))
    token = _yk_token()
    body = 'data=' + urllib.parse.quote(data)
    sign = hashlib.md5(('%s&%s&%s&%s' % (token, t, _YK_APP, data)).encode()).hexdigest()
    q = ('jsv=2.5.1&appKey=%s&t=%s&sign=%s&api=mopen.youku.danmu.list&v=1.0'
         '&type=originaljson&dataType=json' % (_YK_APP, t, sign))
    req = urllib.request.Request(_YK_URL + '?' + q, data=body.encode(), headers={
        'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)',
        'Referer': 'https://v.youku.com/', 'Content-Type': 'application/x-www-form-urlencoded'},
        method='POST')
    raw = op.open(req, timeout=15).read().decode('utf-8', 'replace')
    return json.loads(raw)


def _yk_find(name):
    key = _dm_norm(name)
    hit = _YK_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    out = {}
    try:
        u = 'https://so.youku.com/search_video/q_' + urllib.parse.quote(re.sub(r'\s+', '', str(name)))
        h = _dm_get(u, 15).decode('utf-8', 'replace')
        for m in re.finditer(r'"displayName":"(\d+)","chapterName":"[^"]*","videoId":"([^"]+)"', h):
            n = int(m.group(1))
            if n and n not in out:
                out[n] = m.group(2)
        if not out:
            # 退化：按标题里的集号配
            for m in re.finditer(r'"videoId":"([^"]+)"[^{}]{0,400}?"title":"([^"]+)"', h):
                mm = re.search(r'(\d{1,4})\s*$', m.group(2))
                if mm:
                    out.setdefault(int(mm.group(1)), m.group(1))
    except Exception:
        out = {}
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
    m = _yk_find(name)
    vid = m.get(ep)
    if not vid:
        return b''
    p = os.path.join(_DM3_DIR, 'yk_%s.xml' % vid)
    try:
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass
    base = {'vid': vid, 'type': 1, 'guid': 'xmb%d' % (int(time.time()) % 100000),
            'pid': 0, 'sver': '3.1.0', 'ctime': 0, 'mcount': 1}

    def _one(mat):
        with _YK_LOCK:
            try:
                if mat == 0:
                    _yk_call(dict(base, mat=0))  # 预热拿 token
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

    with _YK_LOCK:
        try:
            _yk_call(dict(base, mat=0))  # 预热拿 token，之后并发才不会被判定非法请求
        except Exception:
            pass
    items = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for part in ex.map(lambda mt: (_yk_para(base, mt)), range(0, 61)):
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
            if not os.path.isdir(_DM3_DIR):
                os.makedirs(_DM3_DIR, exist_ok=True)
            open(p, 'wb').write(data)
        except Exception:
            pass
    return data


# ==================== 云盘加密链接解析（4K专区那套） ====================
# 有些线路不直接给视频流，只丢一个加密串（lvdou+… / https://baidu.con/…），
# 送 4K专区 的三个解析口轮询，再把结果 AES-128-CBC 解出真直链。
_K4_PARSE_HOSTS = ['4kzj.lyyytv.cn', 'yjy.lyyytv.cn', 'fys.lyyytv.cn']
_K4_COMBOS = [(0, 10), (1, 12), (0, 9), (1, 9), (2, 16), (0, 8)]
_K4_BAD = re.compile(r'(ydownload\.pan\.wo\.cn|openapi/download)', re.I)
_K4_HINT = re.compile(r'^(lvdou|kuaikan|kuyun)\+|baidu\.con/|ym4kjx\.lyyytv\.cn', re.I)
_K4_CACHE = {}


def _dm_fetch(name, ep, tag=''):
    """各线路优先自己的官方弹幕，拿不到再按 dm3 → 腾讯官方 兜底。"""
    # 全官方，不碰第三方：本平台拿不到就按 腾讯 -> 爱奇艺 -> 优酷 依次兜底
    order = {'tx': ('tx', 'iq', 'yk'), 'iq': ('iq', 'tx', 'yk'),
             'yk': ('yk', 'iq', 'tx'), 'mg': ('mg', 'iq', 'tx')}.get(tag, ('tx', 'iq', 'yk'))
    for src in order:
        try:
            if src == 'iq':
                d = _iq_xml(name, ep)
            elif src == 'yk':
                d = _yk_xml(name, ep)
            elif src == 'mg':
                d = _mgd_xml(name, ep)
            elif src == 'dm3':
                d = _dm3_xml(name, ep)
            else:
                _v = _dm_resolve(name, ep)
                d = _dm_tx_xml(_v) if _v else b''
        except Exception:
            d = b''
        # 2 条弹幕的「命中」基本是搜错专辑（同名电影/花絮），跳过去试下一家
        if d and (d.count(b'<d p=') >= 20 or len(d) > 4000):
            return d
    return b''


_DM_ALL_CACHE = {}


def _dm_all(name, ep, budget=18.0):
    """把腾讯/爱奇艺/优酷/芒果四家官方弹幕并成一个 XML。"""
    key = (str(name or ''), max(1, int(ep or 1)))
    now = time.time()
    hit = _DM_ALL_CACHE.get(key)
    if hit and now - hit[0] < 1800 and len(hit[1]) > 60:
        return hit[1]
    jobs = [
        lambda: (_dm_tx_xml(_dm_resolve(name, ep)) if _dm_resolve(name, ep) else b''),
        lambda: _iq_xml(name, ep),
        lambda: _yk_xml(name, ep),
        lambda: _mgd_xml(name, ep),
    ]
    t0 = time.time()
    items, seen = [], set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        fus = [ex.submit(f) for f in jobs]
        for fu in fus:
            left = budget - (time.time() - t0)
            try:
                d = fu.result(timeout=max(1.0, left))
            except Exception:
                continue
            if not d:
                continue
            try:
                txt = d.decode('utf-8', 'replace') if isinstance(d, bytes) else d
            except Exception:
                continue
            for m in re.finditer(r'<d p="([^"]*)">(.*?)</d>', txt, re.S):
                pas, c = m.group(1), m.group(2).strip()
                if not c:
                    continue
                try:
                    t = float(pas.split(',')[0])
                except Exception:
                    t = 0.0
                k = (round(t, 1), c)
                if k in seen:
                    continue
                seen.add(k)
                items.append((t, c))
    if not items:
        return b''
    items.sort()
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com</chatserver>'
            '<chatid>%s_%d</chatid><mission>0</mission><maxlimit>99999</maxlimit>'
            % (urllib.parse.quote(str(name or '')), key[1]))
    body = ''.join('<d p="%.2f,1,25,16777215,0,0,0,0">%s</d>' % (t, c) for t, c in items)
    data = (head + body + '</i>').encode('utf-8')
    _DM_ALL_CACHE[key] = (now, data)
    return data


def _dm_url(name, ep, tag=''):
    try:
        port = _dm_serve()
        if not port:
            return ''
        return 'http://%s:%d/dm?n=%s&ep=%d&t=%s' % (
            _dm_host(), port, urllib.parse.quote(re.sub(r'\s+', '', str(name or ''))),
            max(1, int(ep or 1)), urllib.parse.quote(str(tag or '')))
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
# ---------------- 芒果TV 官方弹幕（国内直连，无需登录/代理） ----------------
import hashlib as _mg_hash
import random as _mg_rand
import ssl as _mg_ssl
import urllib.parse as _mg_up
import urllib.request as _mg_ur
import time as _mg_time
import json as _mg_json
import os as _mg_os
import re as _mg_re
import tempfile as _mg_temp
import concurrent.futures as _mg_cf

_MGD_SALT = 'xHAa3YZflWLogZUOzl'
_MGD_SAFE = ":/?#[]@!$&'()*+,;=-_.~%"
_MGD_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
           '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
_MGD_DIR = _mg_os.path.join(_mg_temp.gettempdir(), 'xmb_mgd')
_MGD_MAP = _mg_os.path.join(_mg_temp.gettempdir(), 'xmb_mgd_eps.json')

try:
    _mgd_ctx = _mg_ssl.create_default_context()
    _mgd_ctx.check_hostname = False
    _mgd_ctx.verify_mode = _mg_ssl.CERT_NONE
    _mgd_op = _mg_ur.build_opener(_mg_ur.HTTPSHandler(context=_mgd_ctx))
except Exception:
    _mgd_op = _mg_ur.build_opener()


def _mgd_sign(p):
    parts = [(k, v) for k, v in p.items() if k != 'signature' and str(v).strip()]
    parts.sort(key=lambda kv: kv[0])
    src = '&'.join('%s=%s' % (_mg_up.quote(str(k), safe=_MGD_SAFE),
                              _mg_up.quote(str(v), safe=_MGD_SAFE)) for k, v in parts)
    return _mg_hash.md5((_MGD_SALT + src + _MGD_SALT).encode()).hexdigest()


def _mgd_get(u, t=12, ref='https://www.mgtv.com/'):
    req = _mg_ur.Request(u, headers={'User-Agent': _MGD_UA, 'Referer': ref})
    return _mgd_op.open(req, timeout=t).read()


def _mgd_j(u, t=12, ref='https://www.mgtv.com/'):
    return _mg_json.loads(_mgd_get(u, t, ref).decode('utf-8', 'replace'))


def _mgd_norm(s):
    s = str(s or '')
    s = _mg_re.sub(r'[\s\u3000]+', '', s)
    s = _mg_re.sub(r'[（(【\[].*?[）)】\]]', '', s)
    for x in ('全集', '全剧', '电视剧', '国语版', '国语', '高清版', '高清', '4K', '更新至', '第季',
              'DVD版', 'DVD', '蓝光版', '蓝光', 'TV版', '网络版', '未删减', '完整版', '抢先版', '年番', '新番'):
        s = s.replace(x, '')
    return s.strip().lower()


def _mgd_search(name):
    """剧名 → (cid, vid)。原名搜不到就自动去 DVD版/蓝光/TV版/年番 等后缀重搜。"""
    raw = str(name or '').strip()
    if not raw:
        return ('', '')
    vars_ = []

    def _add(x):
        x = _mg_re.sub(r'[\s\u3000]+', '', str(x or ''))
        if x and x not in vars_:
            vars_.append(x)

    _add(raw)
    _add(_mg_re.sub(r'(DVD版|DVD|蓝光版|蓝光|TV版|网络版|未删减|完整版|抢先版|高清版|国语版|国语|4K|年番|新番|全集|全剧)$', '', raw))
    _add(_mg_re.sub(r'[（(【\[].*?[）)】\]]', '', raw))
    _add(_mg_re.sub(r'(电影版|舞台纯享版|竖屏直拍版|成长日记|日常篇)$', '', vars_[-1]))
    for v in vars_[:3]:
        try:
            got = _mgd_search_once(v)
        except Exception:
            got = ('', '')
        if got and got[1]:
            return got
    return ('', '')


def _mgd_search_once(name):
    """单次搜索：剧名 → (cid, vid)。"""
    try:
        tm = _mg_time.gmtime()
        p = {'allowedRC': '1', 'src': 'mgtv', 'did': '3000000000',
             'timestamp': _mg_time.strftime('%Y-%m-%dT%H:%M:%SZ', tm),
             'signVersion': '1', 'signNonce': '%032x' % _mg_rand.getrandbits(128),
             'q': name, 'pn': '1', 'pc': '20', 'uid': '', 'corr': '1',
             '_support': '10000000'}
        p['signature'] = _mgd_sign(p)
        url = ('https://mobileso.bz.mgtv.com/pc/search/v2?'
               + '&'.join('%s=%s' % (k, _mg_up.quote(str(v), safe='')) for k, v in p.items()))
        d = _mgd_j(url, 10)
    except Exception:
        return ('', '')
    cands = []
    stack = [((d.get('data') or {}).get('contents') or [])]
    seen = 0
    for e in ((d.get('data') or {}).get('contents') or []):
        b = e.get('data') or {}
        title = str(b.get('title') or '')
        for src in ((b.get('sourceList') or []) + (b.get('yearList') or [])):
            for s2 in ([src] if isinstance(src, dict) else [src]):
                u = str((s2 or {}).get('url') or '')
                m = _mg_re.search(r'/b/(\d+)/(\d+)\.html', u)
                if m:
                    cands.append((title, m.group(1), m.group(2)))
        if seen == 0 and b.get('url'):
            m = _mg_re.search(r'/b/(\d+)/(\d+)\.html', str(b.get('url')))
            if m:
                cands.append((title, m.group(1), m.group(2)))
        seen += 1
    if not cands:
        # 兜底：原文里任何 /b/{cid}/{vid}.html
        raw = _mg_json.dumps(d, ensure_ascii=False)
        for m in _mg_re.finditer(r'/b/(\d{3,})/(\d{5,})\.html', raw):
            cands.append(('', m.group(1), m.group(2)))
    if not cands:
        return ('', '')
    n = _mgd_norm(name)
    for t, c, v in cands:
        if _mgd_norm(t) == n:
            return (c, v)
    return (cands[0][1], cands[0][2])


def _mgd_epsvid(cid, vid, ep):
    """剧集 → 第 ep 集 video_id。"""
    key = _mgd_norm('%s|%s' % (cid, vid))
    cache = {}
    try:
        if _mg_os.path.isfile(_MGD_MAP):
            cache = _mg_json.loads(open(_MGD_MAP, 'r').read() or '{}')
    except Exception:
        cache = {}
    row = cache.get(key) or []
    if len(row) >= ep and row[ep - 1]:
        return str(row[ep - 1])
    got = []
    page = 1
    while page <= 6 and len(got) < max(ep, 1):
        try:
            j = _mgd_j('https://pcweb.api.mgtv.com/episode/list?video_id=%s&page=%d&pc=30'
                       % (vid, page))
        except Exception:
            break
        lst = (j.get('data') or {}).get('list') or []
        if not lst:
            break
        for it in lst:
            m = _mg_re.search(r'/b/\d+/(\d+)\.html', str(it.get('url') or ''))
            if m:
                got.append(m.group(1))
        tp = int((j.get('data') or {}).get('total_page') or 1)
        if page >= tp:
            break
        page += 1
    if not got:
        # 兜底：单集就是 vid 本身
        got = [vid]
    try:
        cache[key] = got
        open(_MGD_MAP, 'w').write(_mg_json.dumps(cache, ensure_ascii=False)[:80000])
    except Exception:
        pass
    if len(got) >= ep and got[ep - 1]:
        return str(got[ep - 1])
    return str(got[0])


def _mgd_ctl(vid, cid):
    """从 getctlbarrage 取 cdn_version（弹幕静态文件目录）。"""
    j = _mgd_j('https://galaxy.bz.mgtv.com/getctlbarrage?vid=%s&cid=%s&time=0' % (vid, cid),
               12, 'https://www.mgtv.com/b/%s/%s.html' % (cid, vid))
    d = j.get('data') or {}
    return (str(d.get('cdn_version') or ''), str(d.get('barrage_count') or ''))


def _mgd_shard(cv, n, host='https://bullet-ali.hitv.com/'):
    try:
        j = _mgd_j('%s%s/%d.json' % (host, cv, n), 10)
        return (j.get('data') or {}).get('items') or []
    except Exception:
        return None


def _mgd_items(cv, cap=120):
    items = []
    n = 0
    while n < cap:
        rng = list(range(n, min(n + 8, cap)))
        stop = False
        with _mg_cf.ThreadPoolExecutor(max_workers=8) as ex:
            for idx, part in enumerate(ex.map(lambda k: _mgd_shard(cv, k), rng)):
                if part is None:
                    stop = True
                    break
                if part:
                    items.extend(part)
        if stop:
            break
        n += 8
    return items


def _mgd_xml(name, ep, budget=14.0):
    """芒果TV 官方弹幕 → bilibili 兼容 XML。全程国内直连。"""
    name = str(name or '').strip()
    ep = max(1, int(ep or 1))
    if not name:
        return b''
    safe = _mg_re.sub(r'[^\w\u4e00-\u9fa5\-]+', '_', name)[:40]
    p = _mg_os.path.join(_MGD_DIR, 'mg_%s_%d.xml' % (safe, ep))
    try:
        if _mg_os.path.isfile(p) and _mg_time.time() - _mg_os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 400:
                return d
    except Exception:
        pass
    _t0 = _mg_time.time()
    cid, vid = _mgd_search(name)
    if not vid:
        return b''
    ev = _mgd_epsvid(cid, vid, ep)
    cv, cnt = _mgd_ctl(ev, cid)
    if not cv:
        return b''
    rows = _mgd_items(cv)
    out = []
    for it in rows:
        try:
            t = int(it.get('time') or 0) / 1000.0
            c = str(it.get('content') or '').strip()
            if c:
                out.append((t, c))
        except Exception:
            continue
    if _mg_time.time() - _t0 > budget and len(out) < 20:
        return b''
    out.sort()
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com</chatserver>'
            '<chatid>mg%s</chatid><mission>0</mission><maxlimit>99999</maxlimit>' % ev)
    body = ''.join('<d p="%.2f,1,25,16777215,0,0,0,0">%s</d>'
                   % (t, c.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
                   for t, c in out)
    data = (head + body + '</i>').encode('utf-8')
    if out:
        try:
            if not _mg_os.path.isdir(_MGD_DIR):
                _mg_os.makedirs(_MGD_DIR, exist_ok=True)
            open(p, 'wb').write(data)
        except Exception:
            pass
    return data
# ---------------- 芒果TV 官方弹幕 结束 ----------------

# ---------------------------------------------------------------- 对外接口
def dm_url(name, ep, tag=''):
    return _dm_url(name, ep, tag)


def dm_warm(name):
    try:
        _dm_warm(name)
    except Exception:
        pass
