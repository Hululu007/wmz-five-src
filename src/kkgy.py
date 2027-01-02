#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Pomo · 4K原盘（pomo.mom）夸克网盘免登录播放源

import base64
import http.client as _lsp_http
import json
import os
import re
import ssl as _lsp_ssl
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, unquote
from urllib.parse import urlsplit as _lsp_urlsplit

import requests
import urllib3

urllib3.disable_warnings()

sys.path.append('..')
try:
    from base.spider import Spider
except ImportError:
    class Spider(object):
        def init(self, extend=""):
            pass

PC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
         "uc-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 "
         "Safari/537.36 Channel/pckk_other_ch")
GUEST_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
WEB_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

VIDEO_EXT = ('.mp4', '.mkv', '.ts', '.iso', '.rmvb', '.avi', '.mov', '.mpeg', '.mpg',
             '.wmv', '.3gp', '.asf', '.m4v', '.flv', '.vob', '.strm', '.tp', '.f4v',
             '.webm', '.m2ts', '.ogv')

# 站点域名池：第一个可用即用
HOSTS = ["https://pomo.mom", "https://www.pomo.mom", "http://pomo.mom"]

CATS = [
    ("最新", "/"),
    ("剧集", "/dianshiju"),
    ("华语热门", "/huayurm"),
    ("家庭影院", "/jiating"),
    ("动画大电影", "/donghuadadiany"),
    ("冷门佳片", "/lengmenjiapian"),
    ("TOP250", "/paihangbang"),
    ("蓝光原盘", "/sort/12"),
]

JUNK_RE = re.compile(r'片头|片尾|预告|花絮|特辑|片花|彩蛋|幕后|专访|先导|番外|探班|发布会|杀青|开机|定档|混剪|解说|花絮|主题曲|MV', re.I)
CACHE_DIR = os.path.join('/tmp', 'pomo_cache')


def _cache_get(key, ttl=600):
    try:
        p = os.path.join(CACHE_DIR, key + '.json')
        if not os.path.exists(p):
            return None
        if time.time() - os.path.getmtime(p) > ttl:
            return None
        with open(p, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def _cache_put(key, val):
    try:
        if not os.path.isdir(CACHE_DIR):
            os.makedirs(CACHE_DIR)
        p = os.path.join(CACHE_DIR, key + '.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(val, f, ensure_ascii=False)
    except Exception:
        pass


def _fix_pic(url):
    """抖音 CDN 的 avif/heic 部分壳不识别，统一换 webp 模板"""
    u = str(url or '').strip()
    if not u:
        return ''
    u = re.sub(r'(-image)\.(avif|heic)(\?.*)?$', r'\1.webp' + '', u)
    return u


def _strip(name):
    s = str(name or '')
    return re.sub(r'\s+', ' ', s).strip()


def _epnum(name):
    s = re.sub(r'\.[A-Za-z0-9]{2,4}$', '', str(name or ''))
    m = re.match(r'\s*0*(\d{1,4})\s*[~\-_\.\) \[]', s) or re.match(r'\s*0*(\d{1,4})\s*$', s)
    if m:
        return int(m.group(1))
    m = re.search(r'第\s*(\d{1,4})\s*[集话期]', s)
    if m:
        return int(m.group(1))
    m = re.search(r'[Ss]\d{1,2}[Ee](\d{1,3})', s)
    if m:
        return int(m.group(1))
    m = re.search(r'[Ee][Pp]?\.?\s*0*(\d{1,4})\b', s)
    if m:
        return int(m.group(1))
    m = re.search(r'(\d{1,4})\s*$', s)
    if m and len(s.strip()) <= 8:
        return int(m.group(1))
    return 0


def _epname(name, ep):
    s = re.sub(r'\.[A-Za-z0-9]{2,4}$', '', str(name or ''))
    s = re.sub(r'^\s*\d{1,4}\s*[~\-_\.]\s*', '', s)
    s = re.sub(r'(?i)(2160p|1080p|720p|4k|uhd|hdr10\+?|hdr|sdr|dolby\s*vision|dv|bluray|blu-ray|remux|web-?dl|'
               r'x26[45]|h26[45]|hevc|avc|aac|dts|ddp?5\.1|高码率|原盘|蓝光)', '', s)
    s = re.sub(r'[（(]([^)）]{0,12})[)）]', r'(\1)', s)
    s = re.sub(r'[\[\]【】]+', ' ', s)
    s = re.sub(r'(?i)\b\d{1,4}\s*fps\b', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip(' -_.·')
    if re.fullmatch(r'[\d\s\.\-_·]*', s or ''):
        s = ''
    if ep:
        return ('第%02d集' % ep) + ((' ' + s) if s else '')
    return s or str(name or '')


QDIR_RE = re.compile(r'(?i)4k|2160|1080|720|hdr|sdr|dv|杜比|原盘|高码率|蓝光|remux|bluray')


def _folder_ok(folder):
    return bool(QDIR_RE.search(str(folder or '')))


def _qtag(name, folder=''):
    u = (str(folder or '') + ' ' + str(name or '')).upper()
    base = ''
    if '2160' in u or re.search(r'(^|[^0-9A-Z])4K([^0-9A-Z]|$)', u) or 'UHD' in u:
        base = '4K'
    elif '1080' in u:
        base = '1080P'
    elif '720' in u:
        base = '720P'
    elif '480' in u:
        base = '480P'
    extra = []
    if '杜比' in u or re.search(r'(^|[^A-Z])(DOLBY|DV)([^A-Z]|$)', u):
        extra.append('DV')
    elif 'HDR' in u:
        extra.append('HDR')
    elif 'SDR' in u:
        extra.append('SDR')
    parts = [p for p in ([base] + extra) if p]
    return ' '.join(parts)


def _size_str(n):
    try:
        n = float(n or 0)
    except Exception:
        return ''
    if n <= 0:
        return ''
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024:
            return ('%.2f%s' % (n, unit)) if unit in ('GB', 'TB') else ('%.0f%s' % (n, unit))
        n /= 1024.0
    return '%.1fPB' % n


# ---------------------------------------------------------------- 夸克免登录

class QuarkDrive:
    PC_API = "https://drive-pc.quark.cn/1/clouddrive"
    RICH_PREVIEW_URL = "https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview"
    VIDEO_ATTEMPTS = [
        ("https://drive.quark.cn/1/clouddrive", "h5", "https://vt.quark.cn"),
        ("https://drive.quark.cn/1/clouddrive", "pc", "https://pan.quark.cn"),
        ("https://drive-h.quark.cn/1/clouddrive", "h5", "https://pan.quark.cn"),
    ]
    SHARE_RE = re.compile(r"https?://pan\.quark\.cn/s/([0-9a-zA-Z]+)")

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": GUEST_UA,
            "Referer": "https://pan.quark.cn/",
            "Accept": "application/json, text/plain, */*",
        })
        self._stoken_cache = {}

    def _headers(self):
        return {"Referer": "https://pan.quark.cn/", "User-Agent": GUEST_UA,
                "Accept": "application/json, text/plain, */*"}

    def _cdn_clean_headers(self):
        return {"User-Agent": GUEST_UA, "Accept": "*/*", "Accept-Encoding": "identity"}

    def _post_json(self, url, body, headers=None, timeout=20):
        hdrs = {"User-Agent": GUEST_UA, "Content-Type": "application/json; charset=utf-8"}
        if headers:
            hdrs.update(headers)
        resp = self.session.post(url, json=body, headers=hdrs, timeout=timeout)
        resp.encoding = "utf-8"
        return resp.text

    def share_token(self, pwd_id, passcode="", refresh=False):
        if pwd_id in self._stoken_cache and not refresh:
            return self._stoken_cache[pwd_id]
        url = "%s/share/sharepage/token?__t=%d" % (self.PC_API, int(time.time() * 1000))
        body = {"pwd_id": pwd_id, "passcode": passcode or ""}
        try:
            data = json.loads(self._post_json(url, body, self._headers()))
        except Exception:
            return ""
        if data.get("code") != 0:
            return ""
        stoken = (data.get("data") or {}).get("stoken", "")
        if stoken:
            self._stoken_cache[pwd_id] = stoken
        return stoken

    def _walk(self, pwd_id, stoken, pdir_fid, out, depth, pdir_token="", folder="", budget=None):
        if depth > 8 or (budget and time.time() > budget):
            return
        page = 1
        while page <= 6:
            params = {
                "pr": "ucpro", "fr": "pc",
                "pwd_id": pwd_id, "stoken": stoken,
                "pdir_fid": pdir_fid, "force": 0,
                "_fetch_banner": 0, "_fetch_share": 0, "_fetch_total": 1,
                "_sort": "file_type:asc,file_name:asc",
                "share_fid_token": pdir_token,
                "_page": page, "_size": 100,
            }
            try:
                r = self.session.get("%s/share/sharepage/detail" % self.PC_API,
                                     params=params, headers=self._headers(), timeout=15)
                r.encoding = "utf-8"
                data = r.json()
            except Exception:
                break
            if data.get("code") != 0:
                break
            items = (data.get("data") or {}).get("list") or []
            if not items:
                break
            for it in items:
                is_dir = it.get("dir") is True
                if is_dir:
                    self._walk(pwd_id, stoken, it.get("fid", "0"), out, depth + 1,
                               pdir_token=it.get("share_fid_token", "") or "",
                               folder=it.get("file_name", "") or folder, budget=budget)
                else:
                    fname = it.get("file_name", "")
                    low = fname.lower()
                    if low.endswith(VIDEO_EXT) or it.get("category") in (1, 2):
                        if not low.endswith(VIDEO_EXT):
                            continue
                        out.append({"name": fname, "fid": it.get("fid", ""),
                                    "size": it.get("size", 0) or 0,
                                    "token": it.get("share_fid_token", "") or "",
                                    "folder": folder})
            meta = data.get("metadata") or {}
            size = meta.get("_size", 100) or 100
            total = meta.get("_total", len(items))
            if len(items) < size or page * size >= total:
                break
            page += 1

    def list_videos(self, share_id, budget=None, refresh=False):
        key = 'qk_' + share_id
        if not refresh:
            cached = _cache_get(key, 600)
            if cached is not None:
                return cached
        stoken = self.share_token(share_id, refresh=refresh)
        if not stoken:
            _cache_put(key, [])
            return []
        out = []
        self._walk(share_id, stoken, "0", out, 0, budget=budget)
        out.sort(key=lambda x: x.get('name', ''))
        _cache_put(key, out)
        return out

    @staticmethod
    def _iter_urls(data):
        if isinstance(data, dict):
            for v in data.values():
                for u in QuarkDrive._iter_urls(v):
                    yield u
        elif isinstance(data, list):
            for v in data:
                for u in QuarkDrive._iter_urls(v):
                    yield u
        elif isinstance(data, str) and data.startswith("http"):
            yield data

    def _rich_preview(self, pwd_id, stoken, fid, fid_token):
        headers = {"User-Agent": GUEST_UA, "Accept": "application/json, text/plain, */*",
                   "Referer": "https://vt.quark.cn/", "Origin": "https://vt.quark.cn",
                   "x-clouddrive-st": "null"}
        params = {"fid": fid, "fid_token": fid_token, "fr": "h5", "pr": "ucpro",
                  "pwd_id": pwd_id, "stoken": stoken}
        try:
            r = self.session.get(self.RICH_PREVIEW_URL, params=params, headers=headers, timeout=15)
            if "text/html" in r.headers.get("Content-Type", "").lower():
                return ""
            d = r.json()
            if d.get("code") != 0:
                return ""
            return (d.get("data") or {}).get("download_url") or ""
        except Exception:
            return ""

    def _video_preview(self, pwd_id, stoken, fid, fid_token):
        fallback = ""
        for base, fr, site in self.VIDEO_ATTEMPTS:
            headers = {"User-Agent": GUEST_UA, "Accept": "application/json, text/plain, */*",
                       "Referer": site + "/", "Origin": site, "x-clouddrive-st": "null"}
            params = {"fid": fid, "fid_token": fid_token, "fr": fr, "pr": "ucpro",
                      "pwd_id": pwd_id, "stoken": stoken,
                      "resolution": "low,normal,high,super,2k,4k",
                      "supports": "fmp4,m3u8,dolby_vision"}
            try:
                r = self.session.get(base + "/share/sharepage/video/preview",
                                     params=params, headers=headers, timeout=15)
                if "text/html" in r.headers.get("Content-Type", "").lower():
                    continue
                d = r.json()
                if d.get("code") != 0:
                    continue
                for u in self._iter_urls(d.get("data") or {}):
                    if "drive.quark.cn" in u or "dl-c-" in u:
                        if ".m3u8" not in u.lower():
                            return u
                        if not fallback:
                            fallback = u
            except Exception:
                continue
        return fallback

    def cookie_header(self):
        parts = []
        ck = getattr(self.session, "cookies", None)
        try:
            if isinstance(ck, dict):
                parts += ["%s=%s" % (k, v) for k, v in ck.items()]
            else:
                for c in ck:
                    parts.append("%s=%s" % (c.name, c.value))
        except Exception:
            pass
        return "; ".join(parts)

    def _warm_session(self, pwd_id, stoken):
        """免登录取直链前先预热，拿到 __pugs 等 cookie"""
        names = set()
        ck = getattr(self.session, "cookies", None)
        try:
            if isinstance(ck, dict):
                names = set(ck.keys())
            else:
                names = {c.name for c in ck}
        except Exception:
            pass
        if "__pugs" in names:
            return
        try:
            self._walk(pwd_id, stoken, "0", [], 0)
        except Exception:
            pass

    def _file_download(self, pwd_id, stoken, fid, fid_token):
        self._warm_session(pwd_id, stoken)
        body = {"fids": [fid], "fids_token": [fid_token], "pwd_id": pwd_id, "stoken": stoken}
        url = "%s/file/download?pr=pc&fr=pc" % self.PC_API
        try:
            data = json.loads(self._post_json(url, body, self._headers()))
        except Exception:
            return {}
        arr = data.get("data") or []
        if not arr:
            return {}
        dl = arr[0].get("download_url", "") or ""
        if not dl:
            return {}
        h = {"User-Agent": PC_UA, "Accept-Encoding": "identity", "Referer": "https://pan.quark.cn"}
        ck = self.cookie_header()
        if ck:
            h["Cookie"] = ck
        return {"url": dl, "size": int(arr[0].get("size") or 0),
                "name": arr[0].get("file_name", ""), "headers": h}

    def download_info(self, pwd_id, fid, fid_token, refresh=False):
        stoken = self.share_token(pwd_id, refresh=refresh)
        if not stoken:
            return {}
        dl = self._rich_preview(pwd_id, stoken, fid, fid_token)
        if not dl:
            dl = self._video_preview(pwd_id, stoken, fid, fid_token)
        if dl:
            return {"url": dl, "size": 0, "headers": self._cdn_clean_headers()}
        return self._file_download(pwd_id, stoken, fid, fid_token)


_LSP_TL = threading.local()

class LocalStreamProxy:
    _inst = None
    _tls_ctx = None
    _tls_lock = threading.Lock()

    @classmethod
    def instance(cls):
        if cls._inst is None:
            cls._inst = cls()
        return cls._inst

    def __init__(self):
        self._srv = None
        self._port = 0
        self._items = {}
        self._seq = 0
        self._lock = threading.Lock()
        self.thread = 128
        self.block = 256 << 10
        self.preload = 4 << 20
        self.cache_max = 24 << 20
        self._pool = ThreadPoolExecutor(max_workers=192)
        self._warm_pool = ThreadPoolExecutor(max_workers=16)

    def _ensure_server(self):
        if self._srv is not None:
            return True
        try:
            import http.server as _hs
            import socketserver as _ss
            outer = self

            class _Handler(_hs.BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"
                timeout = 30

                def log_message(self, *a):
                    pass

                def do_HEAD(self):
                    self.do_GET()

                def do_GET(self):
                    outer._handle(self)

            class _Server(_ss.ThreadingMixIn, _hs.HTTPServer):
                daemon_threads = True
                allow_reuse_address = True

                def handle_error(self, request, client_address):
                    pass

            self._srv = _Server(("127.0.0.1", 0), _Handler)
            self._port = self._srv.server_address[1]
            threading.Thread(target=self._srv.serve_forever,
                             kwargs={"poll_interval": 0.3}, daemon=True).start()
            return True
        except Exception:
            self._srv = None
            return False

    def base_url(self):
        return "http://127.0.0.1:%d" % self._port

    def register(self, url, headers=None, size=0, refresh=None):
        if not url or not self._ensure_server():
            return ""
        it = {"url": url, "headers": dict(headers or {}), "size": int(size or 0),
              "refresh": refresh, "cache": {}, "corder": [], "csize": 0, "busy": {}}
        with self._lock:
            self._seq += 1
            sid = "%08x" % ((self._seq * 2654435761) & 0xFFFFFFFF)
            self._items[sid] = it
            if len(self._items) > 96:
                for k in list(self._items.keys())[:48]:
                    self._items.pop(k, None)
        self._start_warm(it)
        return sid

    @staticmethod
    def _tls():
        if LocalStreamProxy._tls_ctx is None:
            with LocalStreamProxy._tls_lock:
                if LocalStreamProxy._tls_ctx is None:
                    try:
                        LocalStreamProxy._tls_ctx = _lsp_ssl._create_unverified_context()
                    except Exception:
                        ctx = _lsp_ssl.create_default_context()
                        ctx.check_hostname = False
                        ctx.verify_mode = _lsp_ssl.CERT_NONE
                        LocalStreamProxy._tls_ctx = ctx
        return LocalStreamProxy._tls_ctx

    @staticmethod
    def _split(url):
        u = _lsp_urlsplit(url)
        scheme = (u.scheme or "https").lower()
        host = u.hostname or ""
        port = u.port or (443 if scheme == "https" else 80)
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        return scheme, host, port, path

    def _conn(self, url):
        scheme, host, port, _p = self._split(url)
        key = (scheme, host, port)
        c = getattr(_LSP_TL, "c", None)
        if c is not None and getattr(_LSP_TL, "k", None) == key:
            return c
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
        if scheme == "https":
            c = _lsp_http.HTTPSConnection(host, port, timeout=30, context=self._tls())
        else:
            c = _lsp_http.HTTPConnection(host, port, timeout=30)
        _LSP_TL.c = c
        _LSP_TL.k = key
        return c

    @staticmethod
    def _drop():
        c = getattr(_LSP_TL, "c", None)
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
        _LSP_TL.c = None
        _LSP_TL.k = None

    def _maybe_refresh(self, it):
        if not it.get("refresh"):
            return False
        lock = it.setdefault("_rlock", threading.Lock())
        with lock:
            if time.time() - it.get("_refreshed_at", 0) < 15:
                return bool(it.get("url"))
            it["_refreshed_at"] = time.time()
            try:
                url, headers = it["refresh"]() or ("", {})
                if url:
                    it["url"] = url
                    it["headers"] = dict(headers or {})
                    return True
            except Exception:
                pass
            return False

    def _fetch_block(self, it, start, end):
        sh = int(it.get("shift") or 0)
        want = end - start + 1
        if want <= 0:
            return b""
        for attempt in range(3):
            url = it.get("url") or ""
            if not url:
                return b""
            h = dict(it.get("headers") or {})
            h["Range"] = "bytes=%d-%d" % (start + sh, end + sh)
            h["Accept-Encoding"] = "identity"
            h.setdefault("User-Agent", "Mozilla/5.0")
            try:
                _scheme, _host, _port, path = self._split(url)
                c = self._conn(url)
                c.request("GET", path, headers=h)
                r = c.getresponse()
                if r.status not in (200, 206):
                    try:
                        r.read(8192)
                    except Exception:
                        pass
                    self._drop()
                    if self._maybe_refresh(it):
                        continue
                    return b""
                buf, got = [], 0
                while got < want:
                    d = r.read(min(131072, want - got))
                    if not d:
                        break
                    buf.append(d)
                    got += len(d)
                if got >= want:
                    return b"".join(buf)[:want]
                self._drop()
            except Exception:
                self._drop()
                if attempt < 2 and self._maybe_refresh(it):
                    continue
        return b""

    def _total_size(self, it):
        if it.get("size"):
            return it["size"]
        lock = it.setdefault("_slock", threading.Lock())
        with lock:
            if it.get("size"):
                return it["size"]
            sh = int(it.get("shift") or 0)
            url = it.get("url") or ""
            try:
                h = dict(it.get("headers") or {})
                h["Range"] = "bytes=%d-%d" % (sh, sh)
                h["Accept-Encoding"] = "identity"
                h.setdefault("User-Agent", "Mozilla/5.0")
                _scheme, _host, _port, path = self._split(url)
                c = self._conn(url)
                c.request("GET", path, headers=h)
                r = c.getresponse()
                m = re.search(r"/(\d+)\s*$", r.getheader("Content-Range") or "")
                if m:
                    it["size"] = int(m.group(1))
                ct = r.getheader("Content-Type")
                if ct:
                    it["ctype"] = ct
                try:
                    r.read(4096)
                except Exception:
                    pass
                self._drop()
            except Exception:
                self._drop()
        return it.get("size") or 0

    @staticmethod
    def _parse_range(hdr, total):
        start, end = 0, (total - 1 if total else 0)
        if hdr:
            m = re.search(r"bytes=(\d*)-(\d*)", hdr)
            if m:
                s, e = m.group(1), m.group(2)
                if s == "" and e:
                    n = int(e)
                    start = max(0, total - n)
                    end = total - 1
                else:
                    start = int(s or 0)
                    end = int(e) if e else (total - 1 if total else start)
        if total and end >= total:
            end = total - 1
        if end < start:
            end = start
        return start, end

    def _sniff(self, it):
        lock = it.setdefault("_slock", threading.Lock())
        with lock:
            if "_sniffed" in it:
                return
            it["_sniffed"] = True
            head = b""
            try:
                head = self._fetch_range(it, 0, 511) or b""
            except Exception:
                pass
            it["shift"], it["ctype"] = self._sniff_head(head, it.get("url") or "")

    @staticmethod
    def _sniff_head(head, url):
        shift, ctype = 0, ""
        if head:
            i = head.find(b"\x1a\x45\xdf\xa3", 0, 48)
            j = head.find(b"ftyp", 0, 48)
            if j >= 4 and not (8 <= int.from_bytes(head[j - 4:j], "big") <= 64):
                j = -1
            if i >= 0 and (j < 4 or i <= j - 4):
                shift, ctype = i, "video/x-matroska"
            elif j >= 4:
                shift = j - 4
                ctype = "video/quicktime" if head[j + 4:j + 6] == b"qt" else "video/mp4"
            elif head[:3] == b"FLV":
                ctype = "video/x-flv"
            elif len(head) >= 377 and head[0] == 0x47 and head[188] == 0x47 and head[376] == 0x47:
                ctype = "video/mp2t"
            elif head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
                ctype = "audio/mpeg"
        if not ctype:
            ctype = LocalStreamProxy._ext_mime(url)
        return shift, ctype

    @staticmethod
    def _ext_mime(url):
        ext = os.path.splitext((url or "").split("?")[0].lower())[1]
        return {".mp4": "video/mp4", ".mkv": "video/x-matroska", ".flv": "video/x-flv",
                ".ts": "video/mp2t", ".m3u8": "application/vnd.apple.mpegurl",
                ".avi": "video/x-msvideo", ".mov": "video/quicktime"}.get(ext, "video/mp4")

    def _fetch_range(self, it, start, end):
        return self._fetch_block(it, start, end)

    def _chunk(self, off):
        if off < (16 << 20):
            return 64 << 10
        if off < (64 << 20):
            return 128 << 10
        return max(65536, int(self.block or (256 << 10)))

    def _cache_put(self, it, p, d):
        cache = it.get("cache")
        if cache is None or p in cache:
            return
        cache[p] = d
        it["csize"] = it.get("csize", 0) + len(d)
        order = it.setdefault("corder", [])
        order.append(p)
        cap = max(4 << 20, int(self.cache_max or (24 << 20)))
        while it["csize"] > cap and order:
            k = order.pop(0)
            old = cache.pop(k, None)
            if old is not None:
                it["csize"] -= len(old)

    def _queue_block(self, it, p, b, pool=None):
        hit = it.get("cache", {}).get(p)
        if hit is not None and len(hit) == b - p + 1:
            return None
        busy = it.setdefault("busy", {})
        cur = busy.get(p)
        if cur is not None and cur[0] == b:
            return cur[1]
        f = (pool or self._pool).submit(self._fetch_block, it, p, b)
        busy[p] = (b, f)

        def _done(ff, p=p, b=b):
            try:
                d = ff.result()
            except Exception:
                d = b""
            if d and len(d) == b - p + 1:
                self._cache_put(it, p, d)
            cur2 = busy.get(p)
            if cur2 is not None and cur2[1] is ff:
                busy.pop(p, None)

        f.add_done_callback(_done)
        return f

    def _start_warm(self, it):
        if it.get("warm") or self.preload <= 0:
            return
        it["warm"] = True

        def run():
            try:
                self._sniff(it)
                total = self._total_size(it) - int(it.get("shift") or 0)
                if total <= 0:
                    return
                top = min(total, self.preload)
                jobs, p = [], 0
                while p < top:
                    b = min(top - 1, p + self._chunk(p) - 1)
                    jobs.append((p, b))
                    p = b + 1
                for a, b in jobs:
                    self._queue_block(it, a, b, pool=self._warm_pool)
            except Exception:
                pass

        try:
            threading.Thread(target=run, daemon=True).start()
        except Exception:
            pass

    def _pump(self, it, handler, start, end):
        total = end - start + 1
        if total <= 0:
            return True
        wfile = handler.wfile
        bounds, pos = [], start
        while pos <= end:
            b = min(end, pos + self._chunk(pos - start) - 1)
            bounds.append((pos, b))
            pos = b + 1
        n = len(bounds)
        W = max(1, int(self.thread or 128))
        look = min(n, W * 2)
        cache = it.setdefault("cache", {})
        pending = {}
        idx = 0

        def push(i):
            p, b = bounds[i]
            hit = cache.get(p)
            if hit is not None and len(hit) == b - p + 1:
                pending[p] = hit
                return
            pending[p] = self._queue_block(it, p, b)

        while idx < look:
            push(idx)
            idx += 1

        ok = True
        for k in range(n):
            p, b = bounds[k]
            v = pending.pop(p, None)
            if v is None:
                hit = cache.get(p)
                if hit is not None and len(hit) == b - p + 1:
                    v = hit
                else:
                    v = self._queue_block(it, p, b) or self._pool.submit(self._fetch_block, it, p, b)
            if isinstance(v, bytes):
                d = v
            else:
                try:
                    d = v.result(timeout=90)
                except Exception:
                    d = b""
            if not d:
                ok = False
                break
            try:
                wfile.write(d)
                wfile.flush()
            except Exception:
                ok = False
                break
            while idx < n and len(pending) < look:
                push(idx)
                idx += 1
        return ok

    @staticmethod
    def _empty(handler, code):
        try:
            handler.send_response(code)
            handler.send_header("Content-Length", "0")
            handler.end_headers()
        except Exception:
            pass

    def _handle(self, handler):
        try:
            path = handler.path.split("?")[0].strip("/")
            parts = path.split("/")
            if len(parts) != 2 or parts[0] not in ("s", "probe"):
                self._empty(handler, 404)
                return
            mode, sid = parts
            with self._lock:
                it = self._items.get(sid)
            if not it:
                self._empty(handler, 404)
                return
            if mode == "probe":
                body = self._fetch_range(it, 0, 255)
                handler.send_response(200 if body else 502)
                handler.send_header("Content-Type", "application/octet-stream")
                handler.send_header("Content-Length", str(len(body)))
                handler.end_headers()
                if body:
                    handler.wfile.write(body)
                return
            self._sniff(it)
            total = self._total_size(it) - int(it.get("shift") or 0)
            if total <= 0:
                self._empty(handler, 502)
                return
            raw = handler.headers.get("Range") or ""
            first = re.search(r"bytes=(\d+)", raw)
            if first and total and int(first.group(1)) >= total:
                handler.send_response(416)
                handler.send_header("Content-Range", "bytes */%d" % total)
                handler.send_header("Content-Length", "0")
                handler.end_headers()
                return
            start, end = self._parse_range(raw, total)
            length = end - start + 1
            has_range = bool(handler.headers.get("Range"))
            handler.send_response(206 if has_range else 200)
            handler.send_header("Content-Type", it.get("ctype") or self._ext_mime(it.get("url") or ""))
            handler.send_header("Accept-Ranges", "bytes")
            handler.send_header("Content-Length", str(length))
            if has_range:
                handler.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
            handler.end_headers()
            if handler.command == "HEAD":
                return
            if not self._pump(it, handler, start, end):
                handler.close_connection = True
        except Exception:
            try:
                handler.send_response(500)
                handler.send_header("Content-Length", "0")
                handler.end_headers()
            except Exception:
                pass

# -*- coding: utf-8 -*-
# ---------------------------------------------------------------- 数据层：剧透社（1.star2.cn）
# 站点 nexus：HTTP/1.1 一律 503（envoy 上游超时），只有 HTTP/1.0 放行；
# 且不能带 Cookie —— 带旧会话 cookie 会被 WAF 锁 403，裸请求反而直接 200。


import hashlib
import http.client as _kk_http
import socket
import ssl as _kk_ssl

KK_HOST = 'https://kkgy.cc'
KK_IMG = 'https://img.1234cdn.com/img/%s/%s/384.webp'
KK_UA = ('Mozilla/5.0 (Linux; Android 13; SM-S9180) AppleWebKit/537.36 '
         '(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36')
KK_CATS = [("电影", "mv"), ("剧集", "tv"), ("动漫", "ac")]
KK_CARD_RE = re.compile(r'<a class="card" href="/father/([a-z]{2})/([A-Za-z0-9]+)"[^>]*aria-label="([^"]*)"(.*?)</a>', re.S)
KK_ROW_RE = re.compile(r'<article class="rrow" data-dir="([a-z]{2})" data-id="([A-Za-z0-9]+)"(.*?)</article>', re.S)
KK_YEAR_RE = re.compile(r'card__meta">\s*(\d{4})')
KK_CNT_RE = re.compile(r'<i>(\d+)</i>')
KK_PAGE_RE = re.compile(r'pager__info">\s*(\d+)\s*/\s*(\d+)\s*<')
KK_QUARK_RE = re.compile(r'pan\.quark\.cn/s/([0-9a-zA-Z]+)')

_KK_ST = {'s': None}
_KK_JAR = {}
_KK_ERR = {'sk': '', 'hc': '', 'rq': ''}
_KK_IPS = ('106.14.206.45',)   # DNS 挂掉时按 IP 直连（Host/SNI 仍用域名）
_KK_L06 = ''
# 该站 WAF 按 UA 拦：requests/okhttp 这类直接 403 或断连，必须披浏览器皮；
# 再多备两套 UA，被拦时轮换重试。
_KK_UAS = ('Mozilla/5.0 (Linux; Android 13; SM-S9180) AppleWebKit/537.36 '
           '(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
           'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 '
           '(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1',
           'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
           '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')


def _kk_sess():
    s = _KK_ST.get('s')
    if s is None:
        s = requests.Session()
        try:
            s.trust_env = False
        except Exception:
            pass
        s.headers.update({'User-Agent': KK_UA,
                          'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                          'Accept-Language': 'zh-CN,zh;q=0.9',
                          'Referer': KK_HOST + '/'})
        _KK_ST['s'] = s
    return s


def _kk_ctx(mode='default'):
    ctx = _kk_ssl.SSLContext(_kk_ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = _kk_ssl.CERT_NONE
    try:
        if mode == 'tls12':
            ctx.minimum_version = _kk_ssl.TLSVersion.TLSv1_2
            ctx.maximum_version = _kk_ssl.TLSVersion.TLSv1_2
    except Exception:
        pass
    try:
        ctx.set_ciphers('ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:'
                        'ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:'
                        'ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384')
    except Exception:
        pass
    try:
        ctx.set_alpn_protocols(['http/1.1'])
    except Exception:
        pass
    return ctx


def _kk_headers(host):
    # 注意：该站 envoy 对 HTTP/1.0 直接断连（0 字节），必须 1.1
    h = ('GET %s HTTP/1.1\r\n'
         'Host: %s\r\n'
         'User-Agent: %s\r\n'
         'Accept: text/html,application/xhtml+xml,*/*;q=0.8\r\n'
         'Accept-Language: zh-CN,zh;q=0.9\r\n'
         'Accept-Encoding: identity\r\n'
         'Connection: close\r\n')
    return h


def _kk_dechunk(b):
    out = []
    i = 0
    n = len(b)
    while i < n:
        j = b.find(b'\r\n', i)
        if j < 0:
            break
        try:
            sz = int(b[i:j].split(b';')[0].strip() or b'0', 16)
        except Exception:
            break
        if sz == 0:
            break
        seg = b[j + 2:j + 2 + sz]
        out.append(seg)
        i = j + 2 + sz + 2
    return b''.join(out)


def _kk_socket_get(url, timeout=12, ua=None, mode='default', min_len=200):
    """纯 socket 手写 HTTP/1.0，不依赖 requests / http.client，壳里最不容易被劫持"""
    u = _lsp_urlsplit(url)
    host = u.hostname or ''
    sec = (u.scheme or 'https') == 'https'
    port = u.port or (443 if sec else 80)
    path = (u.path or '/') + (('?' + u.query) if u.query else '')
    addrs = []
    try:
        for r in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
            if r[4] not in addrs:
                addrs.append(r[4])
    except Exception:
        _KK_ERR['sk'] = 'DNS失败'
    for ip in _KK_IPS:
        a = (ip, port)
        if a not in addrs:
            addrs.append(a)
    last = ''
    for ad in addrs:
        sk = None
        try:
            sk = socket.create_connection(ad, timeout)
            if sec:
                sk = _kk_ctx(mode).wrap_socket(sk, server_hostname=host)
            req = (_kk_headers(host) % (path, host, (ua or KK_UA))
                   + (('Cookie: ' + '; '.join('%s=%s' % (k, v) for k, v in _KK_JAR.items()) + '\r\n') if _KK_JAR else '')
                   + '\r\n')
            sk.sendall(req.encode('utf-8'))
            buf = b''
            while True:
                ch = sk.recv(65536)
                if not ch:
                    break
                buf += ch
                if len(buf) > 4000000:
                    break
        except Exception as e:
            last = type(e).__name__
            try:
                if sk:
                    sk.close()
            except Exception:
                pass
            sk = None
            continue
        try:
            sk.close()
        except Exception:
            pass
        head, _, body = buf.partition(b'\r\n\r\n')
        hl = head.lower()
        if b'chunked' in hl:
            body = _kk_dechunk(body)
        if b'content-encoding: gzip' in hl:
            try:
                import zlib as _z
                body = _z.decompress(body, 16 + _z.MAX_WBITS)
            except Exception:
                pass
        try:
            code = int(head.split(b'\r\n')[0].split(b' ')[1])
        except Exception:
            code = 0
        for line in head.split(b'\r\n'):
            if line.lower().startswith(b'set-cookie:'):
                kv = line[11:].strip().split(b';')[0]
                if b'=' in kv:
                    k, v = kv.split(b'=', 1)
                    _KK_JAR[k.decode('utf-8', 'ignore')] = v.decode('utf-8', 'ignore')
        txt = body.decode('utf-8', 'ignore')
        if code == 200 and len(txt) >= min_len:
            return txt
        if len(txt) > len(_KK_L06):
            globals()['_KK_L06'] = txt
        _KK_ERR['sk'] = 'code%d' % code
    if last:
        _KK_ERR['sk'] = last[:14]
    return ''


def _kk_hc_get(url, timeout=12, min_len=200):
    u = _lsp_urlsplit(url)
    host = u.hostname or ''
    sec = (u.scheme or 'https') == 'https'
    port = u.port or (443 if sec else 80)
    path = (u.path or '/') + (('?' + u.query) if u.query else '')
    try:
        if sec:
            c = _kk_http.HTTPSConnection(host, port, context=_kk_ssl._create_unverified_context(), timeout=timeout)
        else:
            c = _kk_http.HTTPConnection(host, port, timeout=timeout)
        h = {'Host': host, 'User-Agent': KK_UA,
             'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
             'Accept-Language': 'zh-CN,zh;q=0.9', 'Accept-Encoding': 'identity',
             'Referer': KK_HOST + '/', 'Connection': 'close'}
        if _KK_JAR:
            h['Cookie'] = '; '.join('%s=%s' % (k, v) for k, v in _KK_JAR.items())
        c.request('GET', path, headers=h)
        r = c.getresponse()
        code = r.status
        body = r.read()
        for x in (r.msg.get_all('Set-Cookie') or []):
            kv = x.split(';')[0].strip()
            if '=' in kv:
                k, v = kv.split('=', 1)
                _KK_JAR[k] = v
        c.close()
        txt = body.decode('utf-8', 'ignore')
        if code == 200 and len(txt) >= min_len:
            return txt
        _KK_ERR['hc'] = 'code%d/len%d' % (code, len(txt))
        if len(txt) > len(_KK_L06):
            globals()['_KK_L06'] = txt
        return ''
    except Exception as e:
        _KK_ERR['hc'] = type(e).__name__[:14]
        return ''


def _kk_rq_get(url, timeout=8, min_len=200):
    try:
        s = _kk_sess()
        t = s.get(url, timeout=timeout, verify=False).text or ''
        if len(t) >= min_len:
            return t
        _KK_ERR['rq'] = 'code/len%d' % len(t)
        return ''
    except Exception as e:
        _KK_ERR['rq'] = type(e).__name__[:14]
        return ''


def _kk_try_locked(url, timeout=10, min_len=200):
    # requests 优先：壳里已验证可用（Session 自动管 kzzy_gate cookie），socket 只作兜底
    try:
        t = _kk_rq_get(url, timeout, min_len)
    except Exception as e:
        _KK_ERR['rq'] = type(e).__name__[:14]
        t = ''
    if t:
        return t
    for mode in ('default', 'tls12'):
        for ua in _KK_UAS:
            try:
                t = _kk_socket_get(url, timeout, ua, mode, min_len)
            except Exception as e:
                _KK_ERR['sk'] = type(e).__name__[:14]
                t = ''
            if t:
                return t
    try:
        t = _kk_hc_get(url, timeout, min_len)
    except Exception as e:
        _KK_ERR['hc'] = type(e).__name__[:14]
        t = ''
    if t:
        return t
    return _KK_L06


_KK_LOCK = threading.Lock()
_KK_GATED = [0.0]


def _kk_gate_once(timeout=12):
    """站方按 IP 记闸门：没过闸时直接撞内页会被 TLS 层断开（表现为 SSLEOF/0字节）。
    所以每次会话先走首页拿 TOKEN、算 nonce、verify 一次，之后内页才放行。"""
    now = time.time()
    if _KK_GATED[0] and now - _KK_GATED[0] < 900:
        return
    txt = _kk_try_locked(KK_HOST + '/', timeout)
    m = re.search(r'var TOKEN = "([^"]+)"', txt or '')
    if not m:
        if txt:
            _KK_GATED[0] = now
        return
    try:
        diff = int(re.search(r'DIFF = (\d+)', txt).group(1))
    except Exception:
        diff = 3
    tok = m.group(1)
    n = 0
    lim = 1 << 23
    while n < lim:
        if hashlib.sha256((tok + ':' + str(n)).encode('utf-8')).hexdigest()[:diff] == '0' * diff:
            break
        n += 1
    _kk_try_locked(KK_HOST + '/__gate/verify?c=%s&n=%s' % (quote(tok), n), timeout, 1)
    _KK_GATED[0] = time.time()


def _kk_try(url, timeout=10, min_len=200):
    # 壳里首页 + 多个分类会并发进来，并发撞闸门会被 WAF 直接断连，必须串行
    with _KK_LOCK:
        return _kk_try_locked(url, timeout, min_len)


def kk_get(path, timeout=12):
    """PoW 闸门自动过：解析 TOKEN，算 sha256 前 N 位为 0 的 nonce，提交后重取"""
    with _KK_LOCK:
        return _kk_get_locked(path, timeout)


def _kk_get_locked(path, timeout=12):
    url = path if path.startswith('http') else KK_HOST + path
    _kk_gate_once(timeout)
    txt = ''
    tok = ''
    for attempt in range(4):
        txt = _kk_try_locked(url, timeout)
        m = re.search(r'var TOKEN = "([^"]+)"', txt or '')
        if m:
            tok = m.group(1)
            break
        if re.search(r'location\.href|__gate|captcha|challenge|verify', txt or '', re.I) and attempt < 3:
            continue
        break
    if not txt or len(txt) < 600:
        # 闸门过期/未过闸被断连：重过闸再来一次
        _KK_GATED[0] = 0.0
        _kk_gate_once(timeout)
        txt = _kk_try_locked(url, timeout)
        m2 = re.search(r'var TOKEN = "([^"]+)"', txt or '')
        if m2:
            tok = m2.group(1)
            try:
                diff = int(re.search(r'DIFF = (\d+)', txt).group(1))
            except Exception:
                diff = 3
            n = 0
            while n < (1 << 23):
                if hashlib.sha256((tok + ':' + str(n)).encode('utf-8')).hexdigest()[:diff] == '0' * diff:
                    break
                n += 1
            _kk_try_locked(KK_HOST + '/__gate/verify?c=%s&n=%s' % (quote(tok), n), timeout, 1)
            _KK_GATED[0] = time.time()
            txt = _kk_try_locked(url, timeout)
    if not tok:
        return txt
    try:
        diff = int(re.search(r'DIFF = (\d+)', txt).group(1))
    except Exception:
        diff = 3
    zero = '0' * diff
    n = 0
    lim = 1 << 23
    while n < lim:
        if hashlib.sha256((tok + ':' + str(n)).encode('utf-8')).hexdigest()[:diff] == zero:
            break
        n += 1
    _kk_try_locked(KK_HOST + '/__gate/verify?c=%s&n=%s' % (quote(tok), n), timeout)
    return _kk_try_locked(url, timeout)


def kk_json(path, timeout=20):
    try:
        txt = kk_get(path, timeout=timeout)
        return json.loads(txt) if txt else None
    except Exception:
        return None


def kk_parse_cards(html):
    out = []
    seen = set()
    for dr, idd, name, rest in KK_CARD_RE.findall(html or ''):
        vid = '%s/%s' % (dr, idd)
        nm = _strip(re.sub(r'<[^>]+>', '', name))
        if not nm or vid in seen:
            continue
        seen.add(vid)
        y = KK_YEAR_RE.search(rest)
        c = KK_CNT_RE.search(rest)
        out.append({"vod_id": vid, "vod_name": nm,
                    "vod_pic": KK_IMG % (dr, idd),
                    "vod_year": y.group(1) if y else "",
                    "vod_remarks": ("%s盘" % c.group(1)) if c else ""})
    return out


def kk_parse_rows(html):
    out = []
    seen = set()
    for dr, idd, rest in KK_ROW_RE.findall(html or ''):
        vid = '%s/%s' % (dr, idd)
        if vid in seen:
            continue
        seen.add(vid)
        m = re.search(r'rrow__title">([^<]+)', rest)
        nm = _strip(re.sub(r'<[^>]+>', '', m.group(1))) if m else ''
        if not nm:
            continue
        y = re.search(r'rrow__year">\((\d{4})\)', rest)
        tg = re.search(r'rrow__tag">([^<]*)', rest)
        remark = ''
        if tg:
            first = (tg.group(1) or '').split('/')[0].strip()
            remark = first
        out.append({"vod_id": vid, "vod_name": nm,
                    "vod_pic": KK_IMG % (dr, idd),
                    "vod_year": y.group(1) if y else "",
                    "vod_remarks": remark})
    return out


def _kk_diag(html, m=None):
    """列表为空时给出诊断条目（正常不会出现）"""
    out = []
    _all = (_KK_ERR.get('sk') or '') + (_KK_ERR.get('hc') or '') + (_KK_ERR.get('rq') or '')
    if not html and ('SSL' in _all or 'EOF' in _all or 'reset' in _all.lower() or 'discon' in _all.lower()):
        return [{"vod_id": "diag/net", "vod_name": "[网络被拦] 本站需开代理",
                 "vod_pic": "", "vod_year": "",
                 "vod_remarks": "把 Koreplay 加进 VPN 再进"},]
    if html and m:
        out.append("[诊断] 解析异常")
    elif html:
        out.append("[诊断] 页面异常%dx" % len(html))
    for k, tag in (('sk', 'S'), ('hc', 'H'), ('rq', 'R')):
        e = (_KK_ERR.get(k) or '').strip()
        if e:
            out.append("[诊断%s] %s" % (tag, e))
    if not out:
        out.append("[诊断] 空响应")
    vods = []
    for i, tip in enumerate(out):
        vods.append({"vod_id": "diag/%d" % i, "vod_name": tip, "vod_pic": "",
                     "vod_year": "", "vod_remarks": "点开看说明"})
    return vods


def kk_pick(pans, limit=4):
    """夸克分享按 4K/全集/纯净 打分去重，取前几条"""
    seen = {}
    items = []
    for x in (pans or []):
        url = (x.get('url') or '').strip()
        m = KK_QUARK_RE.search(url)
        if not m:
            continue
        sid = m.group(1)
        if sid in seen:
            continue
        seen[sid] = 1
        t = (x.get('title') or '')
        up = t.upper()
        sc = 0
        if '4K' in up or '2160' in up:
            sc += 50
        if 'HDR' in up:
            sc += 8
        if re.search(r'全\s*\d+\s*集', t):
            sc += 30
        elif re.search(r'更\s*\d+\s*集', t):
            sc += 10
        if '纯净' in t:
            sc += 5
        if '字幕' in t or '中字' in t:
            sc += 3
        sc -= min(len(t) // 40, 5)
        items.append((sc, sid, t))
    items.sort(key=lambda x: -x[0])
    return items[:limit]


class Spider(Spider):
    def __init__(self):
        self.host = KK_HOST
        self.quark = None
        self.proxy = None
        self.accel_on = True
        self._proxy_ok_at = 0
        self._lock = threading.Lock()

    def getName(self):
        return "库库光影·夸克"

    def init(self, extend=""):
        self.quark = self.quark or QuarkDrive()
        self.proxy = LocalStreamProxy.instance()
        ext = {}
        try:
            if isinstance(extend, str) and extend.strip().startswith('{'):
                ext = json.loads(extend)
            elif isinstance(extend, dict):
                ext = extend
        except Exception:
            ext = {}
        self.accel_on = str(ext.get('accel', '1')).strip().lower() not in ('0', 'false', 'no', 'off')
        try:
            self.proxy.thread = max(1, min(128, int(ext.get('accel_thread', '96') or 96)))
        except Exception:
            self.proxy.thread = 96

    # ---------------- 请求（带本地缓存）
    def _get(self, path, timeout=15, ttl=900):
        ckey = 'kk_' + hashlib.md5(path.encode('utf-8')).hexdigest()
        if ttl:
            hit = _cache_get(ckey, ttl)
            if isinstance(hit, str) and len(hit) > 200:
                return hit
        html = kk_get(path, timeout=timeout)
        if html and len(html) > 200:
            _cache_put(ckey, html)
            return html
        old = _cache_get(ckey, 86400 * 3)
        return old if isinstance(old, str) and len(old) > 200 else ''

    # ---------------- 分类 / 列表
    def homeContent(self, filter):
        classes = []
        for i, (nm, _d) in enumerate(KK_CATS):
            classes.append({"type_id": str(i), "type_name": nm, "type": str(i), "name": nm})
        return {"class": classes}

    def homeVideoContent(self):
        html = self._get('/father/list?dir=tv', ttl=900)
        vods = kk_parse_cards(html)[:30]
        if not vods:
            vods = _kk_diag(html, True if html else None)
        return {"list": vods}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        try:
            idx = int(tid)
        except Exception:
            idx = 1
        if idx < 0 or idx >= len(KK_CATS):
            idx = 1
        d = KK_CATS[idx][1]
        path = '/father/list?dir=%s' % d if pg <= 1 else '/father/list?dir=%s&page=%d' % (d, pg)
        html = self._get(path, ttl=900)
        vods = kk_parse_cards(html)
        m = KK_PAGE_RE.search(html or '')
        pc = int(m.group(2)) if m else (pg + 1 if html else pg)
        if not vods:
            vods = _kk_diag(html, m)
        return {"list": vods, "page": pg, "pagecount": pc, "limit": 48, "total": pc * 48}

    def searchContent(self, key, quick, pg="1"):
        kw = re.sub(r'\s+', ' ', str(key or '')).strip()
        if not kw:
            return {"list": []}
        html = self._get('/father/search?q=%s' % quote(kw), ttl=600)
        vods = kk_parse_rows(html)

        def score(v):
            nm = v.get('vod_name') or ''
            if nm == kw:
                return 3
            if nm.startswith(kw):
                return 2
            if kw in nm:
                return 1
            return 0

        vods.sort(key=score, reverse=True)
        return {"list": vods}

    # ---------------- 详情
    def detailContent(self, array):
        if not array:
            return {"list": []}
        vid = str(array[0]).strip()
        m = re.match(r'([a-z]{2})/([A-Za-z0-9]+)', vid)
        if not m:
            return {"list": []}
        dr, idd = m.group(1), m.group(2)
        html = self._get('/father/%s/%s' % (dr, idd), timeout=15, ttl=3600)
        name, year, intro = '', '', ''
        if html:
            t = re.search(r'<title>\s*(.*?)\s*</title>', html, re.S)
            raw = _strip(re.sub(r'<[^>]+>', '', t.group(1))) if t else ''
            raw = re.sub(r'\s*-\s*库库光影\s*$', '', raw).strip()
            mm = re.match(r'^(.*?)\s*\((\d{4})\)', raw)
            if mm:
                name, year = _strip(mm.group(1)), mm.group(2)
            else:
                name = raw
            sm = re.search(r'data-summary[^>]*>(.*?)</p>', html, re.S)
            if sm:
                intro = _strip(re.sub(r'<[^>]+>', '', sm.group(1)))
            if not year:
                ym = re.search(r'class="fchip[^"]*">\s*(\d{4})\s*<', html)
                year = ym.group(1) if ym else ''
        if not name:
            name = '未命名'

        data = kk_json('/api/father/resources?dir=%s&id=%s' % (dr, idd), timeout=20)
        pans = ((data or {}).get('data') or {}).get('pan') or []
        cands = kk_pick(pans, 2)

        lines = []
        used = set()

        def _load(c):
            sid = c[1]
            try:
                return sid, self.quark.list_videos(sid, budget=time.time() + 15)
            except Exception:
                return sid, []

        _tol = time.time() + 20
        files_map = {}
        if cands:
            with ThreadPoolExecutor(max_workers=min(4, len(cands))) as ex:
                futs = [ex.submit(_load, c) for c in cands]
                for f in futs:
                    try:
                        sid, fs = f.result(timeout=max(1, _tol - time.time()))
                        files_map[sid] = fs
                    except Exception:
                        pass
        for si, (sc, sid, st) in enumerate(cands):
            files = files_map.get(sid) or []
            bl = self._build_lines(sid, files, name) if files else []
            for label, eps in bl:
                lab = label
                k = 2
                while lab in used:
                    lab = "%s·%d" % (label, k)
                    k += 1
                used.add(lab)
                lines.append((lab, eps))
            if len(lines) >= 4:
                break
        if not lines:
            kinds = set((x.get('pan') or '') for x in pans)
            if pans and '夸克' not in kinds:
                tip = '该资源只有%s，暂不支持免登录播放' % '、'.join([k for k in kinds if k][:3])
            elif pans:
                tip = '夸克分享已失效或转存受限'
            else:
                tip = '该资源暂无网盘链接'
            lines = [("提示", [(tip, "none")])]

        froms = "$$$".join(f for f, _ in lines)
        urls = "$$$".join("#".join("%s$%s" % (n, u) for n, u in eps) for _, eps in lines)

        good = [e for _, e in lines if e and e[0][1] != 'none']
        bits = []
        if good:
            mx = max(len(e) for e in good)
            bits.append(("%d集" % mx) if mx > 1 else "单片")
            if len(good) > 1:
                bits.append("%d线" % len(good))
            bits.append("%d盘源" % len(cands))
        else:
            bits.append("无可用线路")
        remarks = ' · '.join(bits)

        content = '剧名：%s' % name
        if year:
            content += '\n年份：%s' % year
        if intro:
            content += '\n简介：%s' % intro[:300]
        content += '\n来源：库库光影 · 夸克网盘免登录直链播放'

        vod = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": KK_IMG % (dr, idd),
            "vod_pic_slide": KK_IMG % (dr, idd),
            "vod_year": str(year or ''),
            "vod_area": "",
            "vod_type": "",
            "vod_remarks": remarks,
            "vod_content": content,
            "vod_play_from": froms,
            "vod_play_url": urls,
        }
        return {"list": [vod]}

    def _build_lines(self, share_id, files, title):
        """夸克文件 → [(线路名, [(集名, 播放地址)])]"""
        vids = []
        for f in files:
            nm = f.get('name', '')
            if nm.lower().endswith(VIDEO_EXT) and not JUNK_RE.search(nm):
                vids.append(f)
        if not vids:
            return []
        vids.sort(key=lambda x: (_epnum(x.get('name', '')), x.get('name', '')))

        eps_map = {}
        for f in vids:
            e = _epnum(f.get('name', ''))
            if e:
                eps_map.setdefault(e, []).append(f)

        def url_of(f):
            raw = ((f.get('folder') or '') + '\x00' + (f.get('name') or '')).encode('utf-8')
            enc = base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')
            return "qk://%s/%s" % (share_id, enc)

        if len(eps_map) >= 2:
            qgroups = {}
            for e in sorted(eps_map):
                for f in eps_map[e]:
                    fd = f.get('folder', '') if _folder_ok(f.get('folder', '')) else ''
                    q = _qtag(f.get('name', ''), fd) or '原画'
                    qgroups.setdefault(q, []).append((e, f))
            out = []
            for q in sorted(qgroups, key=lambda x: (-len(qgroups[x]), x)):
                rows = []
                seen_e = {}
                for e, f in sorted(qgroups[q], key=lambda x: (x[0], -(x[1].get('size') or 0))):
                    if e in seen_e:
                        continue
                    seen_e[e] = 1
                    rows.append((_epname(f.get('name', ''), e), url_of(f)))
                label = "夸克·%s" % q if q != '原画' else "夸克网盘"
                out.append((label, rows))
            return out[:4]

        out = []
        used = {}
        for f in vids[:6]:
            nm = _strip(re.sub(r'\.[A-Za-z0-9]{2,4}$', '', f.get('name', '')))
            size = _size_str(f.get('size'))
            folder = _strip(f.get('folder', '')) if _folder_ok(f.get('folder', '')) else ''
            q = _qtag(nm, folder) or '原盘'
            label = "夸克·" + (q if not folder else (folder[:16] if 'DV' in q or 'HDR' in q else q))
            used[label] = used.get(label, 0) + 1
            if used[label] > 1:
                label = "%s%d" % (label, used[label])
            ep = (folder + ' ' + nm).strip() if folder else nm
            if len(ep) > 42:
                ep = ep[:40] + '…'
            rows = [((ep or '播放') + ((' · ' + size) if size else ''), url_of(f))]
            out.append((label, rows))
        return out

    def _play_files(self, share_id):
        try:
            return self.quark.list_videos(share_id)
        except Exception:
            return []

    @staticmethod
    def _find_file(files, folder, name):
        if not files or not name:
            return None
        for f in files:
            if f.get('name') == name and (f.get('folder') or '') == folder:
                return f
        for f in files:
            if f.get('name') == name:
                return f
        return None

    def _walk_fresh(self, share_id, refresh=False):
        """同一 stoken 下重走一次文件列表（fid 只在同一 stoken 会话内稳定）"""
        try:
            st = self.quark.share_token(share_id, refresh=refresh)
            if not st:
                return []
            out = []
            self.quark._walk(share_id, st, '0', out, 0)
            if out:
                _cache_put('qk_' + share_id, out)
            return out
        except Exception:
            return []

    def _quark_link(self, pwd_id, fid, fid_token, folder='', name=''):
        info = {}
        if fid and fid_token:
            try:
                info = self.quark.download_info(pwd_id, fid, fid_token)
            except Exception:
                info = {}
        if not (info or {}).get('url'):
            for refresh in (False, True):
                files = self._walk_fresh(pwd_id, refresh=refresh)
                hit = self._find_file(files, folder, name)
                if not hit:
                    continue
                try:
                    info = self.quark.download_info(pwd_id, hit.get('fid', ''), hit.get('token', ''))
                except Exception:
                    info = {}
                if (info or {}).get('url'):
                    break
        dl = (info or {}).get('url') or ''
        h = (info or {}).get('headers') or self.quark._cdn_clean_headers()
        return dl, h, int((info or {}).get('size') or 0)

    def _proxy_alive(self, sid, timeout=5):
        if time.time() - getattr(self, '_proxy_ok_at', 0) < 300:
            return True
        try:
            sess = requests.Session()
            sess.trust_env = False
            r = sess.get('%s/probe/%s' % (self.proxy.base_url(), sid), timeout=timeout, stream=True)
            ok = r.status_code == 200
            try:
                r.close()
            except Exception:
                pass
            if ok:
                self._proxy_ok_at = time.time()
            return ok
        except Exception:
            return False

    def _quark_play(self, pwd_id, fid, fid_token, size=0, folder='', name=''):
        """夸克免登录取直链；非 m3u8 大文件走本地代理（带 Range 预取，解决壳直连卡/断）"""
        dl, headers, sz = self._quark_link(pwd_id, fid, fid_token, folder, name)
        if not dl:
            return {}
        direct = {"parse": 0, "url": dl, "header": headers, "playUrl": "", "jx": 0}
        if not self.accel_on or '.m3u8' in dl.lower():
            return direct
        try:
            refresh = lambda: self._quark_link(pwd_id, '', '', folder, name)[:2]
            sid = self.proxy.register(dl, headers, size or sz, refresh=refresh)
            if not sid:
                return direct
            if not self._proxy_alive(sid):
                return direct
            return {"parse": 0, "url": "%s/s/%s" % (self.proxy.base_url(), sid),
                    "header": {"User-Agent": headers.get("User-Agent", GUEST_UA)},
                    "playUrl": "", "jx": 0}
        except Exception:
            return direct

    def playerContent(self, flag, play_id, vipFlags):
        pid = str(play_id or '').strip()
        headers = {"User-Agent": WEB_UA, "Referer": self.host + '/'}
        if pid.startswith('qk://'):
            body = pid[5:]
            share_id, _, enc = body.partition('/')
            folder, name = '', ''
            try:
                pad = '=' * (-len(enc) % 4)
                raw = base64.urlsafe_b64decode(enc + pad).decode('utf-8', 'ignore')
                folder, _, name = raw.partition('\x00')
            except Exception:
                folder, name = '', ''
            hit = self._find_file(self._play_files(share_id), folder, name)
            if hit:
                rst = self._quark_play(share_id, hit.get('fid', ''), hit.get('token', ''),
                                       hit.get('size', 0), folder, name)
                if rst.get('url'):
                    return rst
            # 缓存里的 fid/token 可能已过期：同一 stoken 下重走一次拿新的
            hit = self._find_file(self._walk_fresh(share_id), folder, name)
            if hit:
                rst = self._quark_play(share_id, hit.get('fid', ''), hit.get('token', ''),
                                       hit.get('size', 0), folder, name)
                if rst.get('url'):
                    return rst
            hit = self._find_file(self._walk_fresh(share_id, refresh=True), folder, name)
            if hit:
                rst = self._quark_play(share_id, hit.get('fid', ''), hit.get('token', ''),
                                       hit.get('size', 0), folder, name)
                if rst.get('url'):
                    return rst
            return {"parse": 0, "url": "", "header": headers, "playUrl": "", "jx": 0,
                    "msg": "夸克直链获取失败，请重试"}
        if pid.startswith('http'):
            h = {"User-Agent": WEB_UA, "Referer": self.host + '/'}
            return {"parse": 0, "url": pid, "header": h, "playUrl": "", "jx": 0}
        return {"parse": 0, "url": pid, "header": headers, "playUrl": "", "jx": 0}
