# -*- coding: utf-8 -*-
"""
四大平台合体源（tx / iq / yk / mg 一文件）
- 编码：腾讯 wx / 爱奇艺 iq / 优酷 yk / 芒果 mg；搜索结果自动四平台合并
- 详情 id 形如 tx|<原 id> / iq|… / yk|… / mg|…，播放按前缀原路派回
- 每个平台原脚本完整内嵌（zlib+base64），运行时各自独立命名空间，互不干扰
- 生成脚本: build_four.py；源: wmz-five-src/src/{tencent,iqiyi,youku,mgtv}.py
"""
import base64
import urllib.request
import re
import zlib

_TAGS = ('tx', 'iq', 'yk', 'mg')
_NAMES = {'tx': '腾讯', 'iq': '爱奇艺', 'yk': '优酷', 'mg': '芒果'}
_B64 = {}
_NS = {}
_OBJ = {}


_SRC_FILES = {'tx': 'tencent', 'iq': 'iqiyi', 'yk': 'youku', 'mg': 'mgtv'}
_SRC_Q = 'v=1384&k=dm5'
_POOL = {}
_SRC_BASE = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
             'gaijinxiang/wmz-five-src/main/src/',
             'https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/')


def _src(tag):
    """运行时按需下载子脚本，文件里不再内嵌 base64（那串会被盒子当数据渲染成乱码）"""
    if tag in _POOL:
        return _POOL[tag] or ''
    _POOL[tag] = None
    name = _SRC_FILES.get(tag)
    if not name:
        return ''
    for base in _SRC_BASE:
        try:
            u = '%s%s.py?%s' % (base, name, _SRC_Q)
            req = urllib.request.Request(u, headers={'User-Agent': 'okhttp/4.12.0'})
            txt = urllib.request.urlopen(req, timeout=25).read().decode('utf-8', 'replace')
            if len(txt) > 1000 and 'def ' in txt:
                _POOL[tag] = txt
                return txt
        except Exception:
            continue
    return ''


def _obj(tag):
    """按平台懒加载：各自独立命名空间，互不污染"""
    if tag in _OBJ:
        return _OBJ[tag]
    _OBJ[tag] = None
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
            it['vod_remarks'] = _NAMES.get(t, t)
            out.append(it)
            if len(out) >= 30:
                break
        if not first_page:
            out = []
        return {'list': out, 'page': int(pg) if str(pg).isdigit() else 1,
                'pagecount': 1, 'limit': 30, 'total': len(out)}

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        tag, rest = _split(raw)
        if not tag:
            # 首页推荐等场景可能给的是裸 id：默认按第一个平台解析
            tag, rest = self._tags[0], str(raw)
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
                it['vod_play_url'] = _tag_play_urls(tag, it.get('vod_play_url'))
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
        return r if isinstance(r, dict) else {'parse': 0, 'url': '', 'header': {}}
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
            parts = id.split('|')
            for _i, _v in enumerate(parts):
                if _v in ('XMF', 'MGTV4K') and len(parts) > _i + 2:
                    nm, ep = parts[_i + 1], parts[_i + 2]
                    break
            if nm and ep:
                dm = []
                try:
                    _f = (_NS.get('tx') or {}).get('_dm_by_name')
                    if _f:
                        dm = _f(_obj('tx'), nm, ep) or []
                except Exception:
                    dm = []
                if not dm:
                    dm = _dmx_danmaku(nm, ep)
                if dm:
                    res['danmaku'] = dm
                    res['danmaku_url'] = dm[0].get('url') or ''
                    _dmp_push(res['danmaku_url'])
    except Exception:
        pass
    return res


Spider.playerContent = _pc_with_danmaku
