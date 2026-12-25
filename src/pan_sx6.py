# coding = utf-8
# 双星 · 剧透社（1.star2.cn）v2
# 列表/搜索/详情：抓 1.star2.cn 自己的 HTML（分类 dj/ju/zy/mv/rh/ym/wj/dm）
# 播放：详情页「影片地址」的 夸克网盘 / UC网盘 → 免登录直取（rich_text 预览 → video 预览 → file/download）
#       取到的直链先做 Range 探测，死了自动换下一路，不返回占位解析
import sys
import re
import json
import time
import base64
import html as _html_mod
from urllib.parse import quote, unquote

import requests

sys.path.append('..')
try:
    from base.spider import Spider
except Exception:
    class Spider(object):
        def init(self, extend=""):
            pass

BASE = 'https://1.star2.cn'
UA_PAGE = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
           '(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36')
GUEST_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
COOKIE = ''   # 可选：填自己的夸克 cookie（__pus=...; __puus=...），留空=纯免登录
PC_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
         'uc-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 '
         'Safari/537.36 Channel/pckk_other_ch')
UC_PC_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
            'uc-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 '
            'Safari/537.36 Channel/pckk_other_ch')

CATS = [('dj', '短剧'), ('ju', '国剧'), ('zy', '综艺'), ('mv', '电影'),
        ('rh', '韩日'), ('ym', '英美'), ('wj', '外剧'), ('dm', '动漫')]

PAN_MARKS = (('pan.quark.cn', '夸克网盘'), ('quark', '夸克网盘'),
             ('uc.cn', 'UC网盘'), ('pan.baidu.com', '百度网盘'),
             ('aliyundrive', '阿里云盘'), ('alipan', '阿里云盘'))
VIDEO_EXT = ('.mp4', '.mkv', '.m3u8', '.ts', '.iso', '.rmvb', '.avi', '.mov',
             '.mpeg', '.mpg', '.wmv', '.3gp', '.asf', '.m4v', '.flv', '.webm')


def _sess():
    s = requests.Session()
    s.headers.update({'User-Agent': UA_PAGE,
                      'Referer': BASE + '/',
                      'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
                      'Accept-Language': 'zh-CN,zh;q=0.9'})
    return s


def _get(s, url, timeout=12):
    for _ in range(2):
        try:
            r = s.get(url, timeout=timeout, allow_redirects=True)
            r.encoding = 'utf-8'
            if r.status_code == 200 and r.text:
                return r.text
        except Exception:
            time.sleep(0.4)
    return ''


def _txt(x):
    x = re.sub(r'<[^>]+>', '', x or '')
    x = _html_mod.unescape(x)
    return re.sub(r'\s+', ' ', x).strip()


# ---------------- 列表 / 搜索解析 ----------------
_RE_ITEM = re.compile(r'<li[^>]+class="[^"]*item[^"]*"[^>]*>(.*?)</li>', re.S)
_RE_A = re.compile(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_RE_IMG = re.compile(r'<img[^>]+(?:data-src|src)="([^"]+)"', re.I)
_RE_TIME = re.compile(r'<span[^>]+class="[^"]*(?:time|erx-num-font)[^"]*"[^>]*>(.*?)</span>', re.S)
_RE_SLUG = re.compile(r'/([a-z]{2})/(\d+)', re.I)


def _b64(u):
    return base64.urlsafe_b64encode(str(u).encode('utf-8')).decode('ascii').rstrip('=')


def _unb64(t):
    t = str(t) + '=' * (-len(str(t)) % 4)
    try:
        return base64.urlsafe_b64decode(t.encode('ascii')).decode('utf-8')
    except Exception:
        return ''


def _mk_id(url):
    """详情页 URL 直接用 base64 装进 vod_id，避免猜站点路由"""
    return 'b' + _b64(url or '')


def _id_url(vid):
    vid = str(vid or '')
    if vid.startswith('b') and len(vid) > 8:
        u = _unb64(vid[1:])
        if u.startswith('http'):
            return u
    m = re.match(r'^([a-z]{2})_(\d+)$', vid)
    if m:
        return '%s/%s/%s.html' % (BASE, m.group(1), m.group(2))
    if vid.startswith('http'):
        return vid
    return '%s/%s' % (BASE, vid.lstrip('/'))


def _parse_items(html, base=BASE):
    out = []
    for m in _RE_ITEM.finditer(html or ''):
        blk = m.group(1)
        a = _RE_A.search(blk)
        if not a:
            continue
        href = a.group(1)
        name = _txt(a.group(2))
        if not name or not href:
            continue
        if href.startswith('/'):
            href = base + href
        pic = ''
        im = _RE_IMG.search(blk)
        if im:
            pic = im.group(1)
            if pic.startswith('//'):
                pic = 'https:' + pic
            elif pic.startswith('/'):
                pic = base + pic
        rem = ''
        tm = _RE_TIME.search(blk)
        if tm:
            rem = _txt(tm.group(1))
        if rem and rem in name:
            name = name.replace(rem, '').strip()
        name = re.sub(r'^\d{4}-\d{2}-\d{2}\s*', '', name).strip()
        if not name:
            continue
        out.append({'vod_id': _mk_id(href), 'vod_name': name, 'vod_pic': pic,
                    'vod_remarks': rem, 'vod_play_from': '剧透社',
                    'vod_play_url': '', '_url': href})
    if not out:
        for a in _RE_A.finditer(html or ''):
            href, name = a.group(1), _txt(a.group(2))
            if not name or len(name) < 2 or len(name) > 40:
                continue
            if _RE_SLUG.search(href) and 'search' not in href:
                out.append({'vod_id': _mk_id(href), 'vod_name': name, 'vod_pic': '',
                            'vod_remarks': '', 'vod_play_from': '剧透社',
                            'vod_play_url': '', '_url': href})
    return out


def _parse_pages(html):
    pg = 1
    for m in re.finditer(r'page/(\d+)', html or ''):
        try:
            pg = max(pg, int(m.group(1)))
        except Exception:
            pass
    return pg


# ---------------- 夸克 / UC 免登录直取 ----------------
# ===== 花卷免登录夸克（原样搬入，不做改动）=====
class QuarkDrive:
    PC_API = "https://drive-pc.quark.cn/1/clouddrive"
    RICH_PREVIEW_URL = "https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview"
    VIDEO_ATTEMPTS = [
        ("https://drive.quark.cn/1/clouddrive", "h5", "https://vt.quark.cn"),
        ("https://drive.quark.cn/1/clouddrive", "pc", "https://pan.quark.cn"),
        ("https://drive-h.quark.cn/1/clouddrive", "h5", "https://pan.quark.cn"),
    ]
    SHARE_RE = re.compile(r"https?://pan\.quark\.cn/s/([0-9a-zA-Z]+)")
    DL_PR = "pc"

    def __init__(self, cookie=""):
        self.cookie = cookie
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": PC_UA if cookie else GUEST_UA,
            "Referer": "https://pan.quark.cn/",
            "Accept": "application/json, text/plain, */*",
        })
        self._stoken_cache = {}

    @staticmethod
    def _parse_share(share_url, passcode=""):
        s = (share_url or "").strip()
        m = QuarkDrive.SHARE_RE.search(s)
        if not m:
            return "", ""
        pwd_id = m.group(1)
        url_pwd = ""
        if "pwd=" in s:
            url_pwd = s.split("pwd=", 1)[1].split("&", 1)[0].split("#", 1)[0]
        return pwd_id, (passcode or url_pwd or "")

    def _headers(self):
        h = {
            "Referer": "https://pan.quark.cn/",
            "User-Agent": PC_UA if self.cookie else GUEST_UA,
            "Accept": "application/json, text/plain, */*",
        }
        if self.cookie:
            h["Cookie"] = self.cookie
        return h

    def _cdn_clean_headers(self):
        return {"User-Agent": GUEST_UA, "Accept": "*/*", "Accept-Encoding": "identity"}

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
        if self.cookie:
            parts.append(self.cookie)
        return "; ".join(parts)

    def _post_json(self, url, body, headers=None, timeout=20):
        hdrs = {"User-Agent": PC_UA if self.cookie else GUEST_UA,
                "Content-Type": "application/json; charset=utf-8"}
        if headers:
            hdrs.update(headers)
        resp = self.session.post(url, json=body, headers=hdrs, timeout=timeout)
        resp.encoding = "utf-8"
        return resp.text

    def share_token(self, pwd_id, passcode=""):
        url = f"{self.PC_API}/share/sharepage/token?__t={int(time.time() * 1000)}"
        body = {"pwd_id": pwd_id, "passcode": passcode or ""}
        try:
            text = self._post_json(url, body, self._headers())
            data = json.loads(text)
        except Exception:
            return {}, ""
        if data.get("code") != 0:
            return data, ""
        stoken = (data.get("data") or {}).get("stoken", "")
        if stoken:
            self._stoken_cache[pwd_id] = stoken
        return data, stoken

    def _get_stoken(self, pwd_id, passcode=""):
        if pwd_id in self._stoken_cache:
            return self._stoken_cache[pwd_id]
        _, stoken = self.share_token(pwd_id, passcode)
        return stoken

    def list_videos(self, share_url, passcode="", limit=0):
        pwd_id, pc = self._parse_share(share_url, passcode)
        if not pwd_id:
            return []
        try:
            stoken = self._get_stoken(pwd_id, pc)
        except Exception:
            return []
        if not stoken:
            return []
        out = []
        self._walk(pwd_id, stoken, "0", out, depth=0, limit=limit, pdir_token="")
        return out

    def _walk(self, pwd_id, stoken, pdir_fid, out, depth, limit=0, pdir_token=""):
        if depth > 12 or (limit and len(out) >= limit):
            return
        page = 1
        while True:
            params = {
                "pr": "ucpro", "fr": "pc",
                "pwd_id": pwd_id, "stoken": stoken,
                "pdir_fid": pdir_fid, "force": 0,
                "_fetch_banner": 0, "_fetch_share": 0, "_fetch_total": 1,
                "_sort": "file_type:asc,file_name:asc",
                "share_fid_token": pdir_token,
                "_page": page, "_size": 50,
            }
            try:
                r = self.session.get(f"{self.PC_API}/share/sharepage/detail",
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
                is_dir = bool(it.get("dir")) or it.get("file_type") == 0
                if is_dir:
                    self._walk(pwd_id, stoken, it.get("fid", "0"), out, depth + 1,
                               limit, pdir_token=it.get("share_fid_token", "") or "")
                else:
                    fname = it.get("file_name", "未命名")
                    is_video = (it.get("category") in (1, 2)
                                or fname.lower().endswith(VIDEO_EXT))
                    if (it.get("file") or it.get("file_type") == 1) and is_video:
                        out.append({"fid": it.get("fid", ""),
                                    "file_name": fname,
                                    "size": it.get("size", 0) or 0,
                                    "share_fid_token": it.get("share_fid_token", "") or "",
                                    "pwd_id": pwd_id, "stoken": stoken})
                if limit and len(out) >= limit:
                    return
            meta = data.get("metadata") or {}
            size = meta.get("_size", 50)
            count = meta.get("_count", len(items))
            total = meta.get("_total", len(items))
            if count < size or page * size >= total:
                break
            page += 1

    @staticmethod
    def _iter_video_urls(data):
        if isinstance(data, dict):
            for v in data.values():
                yield from QuarkDrive._iter_video_urls(v)
        elif isinstance(data, list):
            for v in data:
                yield from QuarkDrive._iter_video_urls(v)
        elif isinstance(data, str) and data.startswith("http"):
            yield data

    def _rich_preview(self, pwd_id, stoken, fid, fid_token):
        headers = {
            "User-Agent": GUEST_UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://vt.quark.cn/",
            "Origin": "https://vt.quark.cn",
            "x-clouddrive-st": "null",
        }
        params = {
            "fid": fid, "fid_token": fid_token,
            "fr": "h5", "pr": "ucpro",
            "pwd_id": pwd_id, "stoken": stoken,
        }
        try:
            r = self.session.get(self.RICH_PREVIEW_URL, params=params,
                                 headers=headers, timeout=15)
            if "text/html" in r.headers.get("Content-Type", "").lower():
                return ""
            d = r.json()
            if d.get("code") != 0:
                return ""
            return (d.get("data") or {}).get("download_url") or ""
        except Exception:
            return ""

    def _video_preview(self, pwd_id, stoken, fid, fid_token):
        fallback_m3u8 = ""
        for base, fr, site in self.VIDEO_ATTEMPTS:
            headers = {
                "User-Agent": GUEST_UA,
                "Accept": "application/json, text/plain, */*",
                "Referer": site + "/",
                "Origin": site,
                "x-clouddrive-st": "null",
            }
            params = {
                "fid": fid, "fid_token": fid_token,
                "fr": fr, "pr": "ucpro",
                "pwd_id": pwd_id, "stoken": stoken,
                "resolution": "low,normal,high,super,2k,4k",
                "supports": "fmp4,m3u8,dolby_vision",
            }
            try:
                r = self.session.get(base + "/share/sharepage/video/preview",
                                     params=params, headers=headers, timeout=15)
                if "text/html" in r.headers.get("Content-Type", "").lower():
                    continue
                d = r.json()
                if d.get("code") != 0:
                    continue
                data = d.get("data") or {}
                for v in self._iter_video_urls(data):
                    if "drive.quark.cn" in v or "dl-c-" in v:
                        if ".m3u8" not in v.lower():
                            return v
                        if not fallback_m3u8:
                            fallback_m3u8 = v
            except Exception:
                continue
        return fallback_m3u8

    def _warm_session(self, pwd_id, stoken):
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
            self._walk(pwd_id, stoken, "0", [], depth=0, limit=1)
        except Exception:
            pass

    def _file_download(self, pwd_id, stoken, fid, fid_token):
        self._warm_session(pwd_id, stoken)
        body = {"fids": [fid], "fids_token": [fid_token], "pwd_id": pwd_id, "stoken": stoken}
        url = f"{self.PC_API}/file/download?pr={self.DL_PR}&fr=pc"
        try:
            text = self._post_json(url, body, self._headers())
            data = json.loads(text)
        except Exception:
            return {}
        arr = data.get("data") or []
        if not arr:
            return {}
        it = arr[0]
        dl = it.get("download_url", "") or ""
        if not dl:
            return {}
        h = {"User-Agent": PC_UA, "Accept-Encoding": "identity", "Referer": "https://pan.quark.cn"}
        ck = self.cookie_header()
        if ck:
            h["Cookie"] = ck
        return {"url": dl, "size": int(it.get("size") or 0),
                "name": it.get("file_name", ""), "headers": h}

    def download_info(self, pwd_id, fid, fid_token):
        try:
            stoken = self._get_stoken(pwd_id) or ""
        except Exception:
            stoken = ""
        if not stoken:
            return {}
        if self.cookie:
            res = self._file_download(pwd_id, stoken, fid, fid_token)
            if res.get("url"):
                return res
        dl = self._rich_preview(pwd_id, stoken, fid, fid_token)
        if not dl:
            dl = self._video_preview(pwd_id, stoken, fid, fid_token)
        if dl:
            return {"url": dl, "size": 0, "name": "", "headers": self._cdn_clean_headers()}
        if not self.cookie:
            return self._file_download(pwd_id, stoken, fid, fid_token)
        return {}

    def download_url_anon(self, pwd_id, fid, fid_token):
        return self.download_info(pwd_id, fid, fid_token).get("url", "") or ""

    def play_anonymous(self, pwd_id, fid, fid_token):
        info = self.download_info(pwd_id, fid, fid_token)
        dl = info.get("url", "") or ""
        if not dl:
            return {"parse": 0, "url": "", "header": self._headers()}
        return {"parse": 0, "url": dl, "header": info.get("headers") or self._cdn_clean_headers()}

    def stream_alive(self, dl, timeout=6, headers=None):
        if not dl:
            return False
        h = dict(headers or self._cdn_clean_headers())
        h["Range"] = "bytes=0-0"
        try:
            try:
                r = requests.get(dl, headers=h, stream=True, timeout=timeout)
            except TypeError:
                r = requests.get(dl, headers=h, timeout=timeout)
            ok = r.status_code in (200, 206)
            try:
                r.close()
            except Exception:
                pass
            return ok
        except Exception:
            return False



class _Pan(object):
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
            'cdnh': {'User-Agent': UC_PC_UA, 'Accept': '*/*', 'Accept-Encoding': 'identity'},
        },
    }

    def __init__(self, kind, cookie=''):
        self.cookie = cookie or ''
        self.kind = kind if kind in self.CFG else 'quark'
        self.cfg = self.CFG[self.kind]
        self.api = self.cfg['api']
        self.ref = self.cfg['ref']
        self.s = requests.Session()
        self.s.headers.update({'User-Agent': GUEST_UA,
                               'Referer': self.ref + '/',
                               'Accept': 'application/json, text/plain, */*'})
        self._st = {}

    # ---- 分享链接解析 ----
    @staticmethod
    def pwd_id(url):
        m = re.search(r'/(?:s|list/share)/([0-9A-Za-z_-]+)', url or '')
        if m:
            return m.group(1)
        m = re.search(r'[?&]pwd_id=([0-9A-Za-z_-]+)', url or '')
        return m.group(1) if m else ''

    @staticmethod
    def passcode(url):
        m = re.search(r'(?:pwd|passcode|code)=([0-9A-Za-z]{4})', url or '')
        return m.group(1) if m else ''

    # ---- 基础请求 ----
    def _post_json(self, url, body, timeout=15, extra=None):
        h = {'User-Agent': GUEST_UA, 'Content-Type': 'application/json; charset=utf-8',
             'Referer': self.ref + '/', 'Accept': 'application/json, text/plain, */*'}
        if extra:
            h.update(extra)
        try:
            r = self.s.post(url, data=json.dumps(body), headers=h, timeout=timeout)
            r.encoding = 'utf-8'
            return json.loads(r.text or '{}')
        except Exception:
            return {}

    def _get_json(self, url, params=None, timeout=15, extra=None):
        h = {'User-Agent': GUEST_UA, 'Accept': 'application/json, text/plain, */*',
             'Referer': self.ref + '/'}
        if extra:
            h.update(extra)
        try:
            r = self.s.get(url, params=params, headers=h, timeout=timeout)
            if 'text/html' in (r.headers.get('Content-Type') or '').lower():
                return {}
            r.encoding = 'utf-8'
            return json.loads(r.text or '{}')
        except Exception:
            return {}

    def token(self, pid, pc=''):
        if pid in self._st:
            return self._st[pid]
        j = self._post_json('%s/share/sharepage/token?__t=%d' % (self.api, int(time.time() * 1000)),
                            {'pwd_id': pid, 'passcode': pc or ''})
        st = ((j.get('data') or {}).get('stoken') or '') if j.get('code') == 0 else ''
        if st:
            self._st[pid] = st
        return st

    # ---- 目录遍历 ----
    def _detail(self, pid, st, pdir='0', page=1, pdir_token=''):
        params = {
            'pr': 'ucpro', 'fr': 'pc', 'pwd_id': pid, 'stoken': st,
            'pdir_fid': pdir, 'force': 0, '_fetch_banner': 0, '_fetch_share': 0,
            '_fetch_total': 1, '_sort': 'file_type:asc,file_name:asc',
            'share_fid_token': pdir_token or '', '_page': page, '_size': 50,
        }
        return self._get_json(self.api + '/share/sharepage/detail', params=params)

    def walk(self, pid, st, pdir='0', depth=0, out=None, pdir_token=''):
        if out is None:
            out = []
        if depth > 8:
            return out
        page = 1
        while True:
            j = self._detail(pid, st, pdir, page, pdir_token)
            if j.get('code') != 0:
                break
            items = (j.get('data') or {}).get('list') or []
            if not items:
                break
            for it in items:
                name = it.get('file_name') or ''
                if it.get('dir') or it.get('file_type') == 0:
                    self.walk(pid, st, str(it.get('fid')), depth + 1, out,
                              it.get('share_fid_token') or '')
                elif name.lower().endswith(VIDEO_EXT):
                    out.append({'name': name, 'fid': str(it.get('fid') or ''),
                                'token': it.get('share_fid_token') or it.get('fid_token') or '',
                                'size': it.get('size') or 0})
            meta = j.get('metadata') or {}
            size = int(meta.get('_size') or 50)
            total = int(meta.get('_total') or len(items))
            if len(items) < size or page * size >= total:
                break
            page += 1
        return out

    # ---- 取流：rich → video preview → file/download → 分享下载 → 转存取 ----
    @staticmethod
    def _iter_urls(data):
        if isinstance(data, dict):
            for v in data.values():
                for x in _Pan._iter_urls(v):
                    yield x
        elif isinstance(data, list):
            for v in data:
                for x in _Pan._iter_urls(v):
                    yield x
        elif isinstance(data, str) and data.startswith('http'):
            yield data

    def _ck(self):
        return self.cookie or COOKIE

    def _hdr(self, extra=None):
        h = {'User-Agent': GUEST_UA, 'Accept': 'application/json, text/plain, */*',
             'Referer': self.ref + '/'}
        ck = self._ck()
        if ck:
            h['Cookie'] = ck
        if extra:
            h.update(extra)
        return h

    @staticmethod
    def _say(j):
        if not isinstance(j, dict):
            return 'resp异常'
        if j.get('code') == 0:
            return 'code0无url'
        return '%s/%s' % (j.get('code'), str(j.get('message') or j.get('msg') or '')[:16])

    def rich(self, pid, st, fid, ftok):
        last = ''
        for _ in range(2):
            for fr in ('h5', 'pc', 'web'):
                params = {'fid': fid, 'fr': fr, 'pr': 'ucpro', 'pwd_id': pid, 'stoken': st,
                          'resolution': 'low,normal,high,super,2k,4k',
                          'supports': 'fmp4,m3u8,dolby_vision'}
                if ftok:
                    params['fid_token'] = ftok
                j = self._get_json(self.cfg['rich'], params=params,
                                   extra=self._hdr({'Origin': self.ref,
                                                    'x-clouddrive-st': 'null'}))
                if isinstance(j, dict) and j.get('code') == 0:
                    u = (j.get('data') or {}).get('download_url') or ''
                    if u:
                        return u, 'ok'
                last = self._say(j)
            time.sleep(0.3)
        return '', last

    def item_urls(self, pid, st, fid):
        """有些分享在 detail 的 item 里直接带 play/download 地址"""
        for pdir, ptok, page in self._detail_pages(pid, st):
            for it in page:
                if str(it.get('fid')) != str(fid):
                    continue
                for u in self._iter_urls(it):
                    if 'drive.quark.cn' in u or 'dl-c-' in u or '.m3u8' in u.lower():
                        return u, 'ok(item)'
        return '', 'item无地址'

    def _detail_pages(self, pid, st):
        page = 1
        while True:
            j = self._detail(pid, st, '0', page)
            if not isinstance(j, dict) or j.get('code') != 0:
                break
            items = (j.get('data') or {}).get('list') or []
            if not items:
                break
            yield '0', '', items
            meta = j.get('metadata') or {}
            size = int(meta.get('_size') or 50)
            total = int(meta.get('_total') or len(items))
            if len(items) < size or page * size >= total:
                break
            page += 1

    def preview(self, pid, st, fid, ftok):
        fb, infos = '', []
        for base, fr, site in self.cfg['preview']:
            params = {'fr': fr, 'pr': 'ucpro', 'pwd_id': pid, 'stoken': st,
                      'resolution': 'low,normal,high,super,2k,4k',
                      'supports': 'fmp4,m3u8,dolby_vision', 'fid': fid}
            if ftok:
                params['fid_token'] = ftok
            j = self._get_json(base + '/share/sharepage/video/preview', params=params,
                               extra=self._hdr({'Origin': site, 'x-clouddrive-st': 'null'}))
            if not (isinstance(j, dict) and j.get('code') == 0):
                infos.append(self._say(j))
                continue
            got = False
            for u in self._iter_urls(j.get('data') or {}):
                got = True
                if '.m3u8' in u.lower():
                    if not fb:
                        fb = u
                else:
                    return u, 'ok'
            infos.append('无url' if not got else 'm3u8')
        if fb:
            return fb, 'ok(m3u8)'
        return '', ','.join(infos) or '空'

    def download(self, pid, st, fid, ftok):
        try:
            self._detail(pid, st)   # 摸一次目录，服务端会下发 __pugs
        except Exception:
            pass
        last = ''
        for pr, fr in (('ucpro', 'pc'), ('ucpro', 'web'), ('pr', 'pc')):
            j = self._post_json('%s/file/download?pr=%s&fr=%s' % (self.api, pr, fr),
                                {'fids': [fid], 'fids_token': [ftok],
                                 'pwd_id': pid, 'stoken': st}, extra=self._hdr())
            if isinstance(j, dict) and j.get('code') == 0:
                arr = j.get('data') or []
                if arr and arr[0].get('download_url'):
                    return arr[0]['download_url'], 'ok'
            last = self._say(j)
        return '', last

    def share_dl(self, pid, st, fid, ftok):
        j = self._post_json('%s/share/sharepage/download?pr=ucpro&fr=pc' % self.api,
                            {'fids': [fid], 'fids_token': [ftok],
                             'pwd_id': pid, 'stoken': st}, extra=self._hdr())
        if isinstance(j, dict) and j.get('code') == 0:
            d = j.get('data')
            if isinstance(d, list) and d:
                return (d[0].get('download_url') or ''), ('ok' if d[0].get('download_url') else 'code0无url')
            if isinstance(d, dict):
                return (d.get('download_url') or ''), ('ok' if d.get('download_url') else 'code0无url')
            return '', 'code0无url'
        return '', self._say(j)

    def save_dl(self, pid, st, fid, ftok):
        """带 cookie：把分享文件转存到自己网盘再取直链"""
        if not self._ck():
            return '', '无cookie跳过'
        j = self._post_json('%s/share/sharepage/save?pr=ucpro&fr=pc' % self.api,
                            {'fid_list': [fid], 'fid_token_list': [ftok],
                             'to_pdir_fid': '0', 'pwd_id': pid, 'stoken': st,
                             'pdir_fid': '0', 'scene': 'link'}, extra=self._hdr())
        if not (isinstance(j, dict) and j.get('code') == 0):
            return '', 'save:' + self._say(j)
        tid = (j.get('data') or {}).get('task_id')
        if not tid:
            return '', 'save无task'
        nfid = ''
        for _ in range(20):
            t = self._get_json(self.api + '/task',
                               params={'task_id': tid, 'retry_index': 0,
                                       'pr': 'ucpro', 'fr': 'pc'}, extra=self._hdr())
            d = (t.get('data') or {}) if isinstance(t, dict) else {}
            stt = d.get('status')
            if stt == 2:
                top = ((d.get('save_as') or {}).get('save_as_top_fids') or [])
                if top:
                    nfid = top[0]
                break
            if stt == 3:
                return '', 'save任务失败'
            time.sleep(0.6)
        if not nfid:
            return '', 'save无fid'
        j = self._post_json('%s/file/download?pr=ucpro&fr=pc' % self.api,
                            {'fids': [nfid]}, extra=self._hdr())
        arr = (j.get('data') or []) if isinstance(j, dict) else []
        if arr and arr[0].get('download_url'):
            return arr[0]['download_url'], 'ok(save)'
        return '', 'save后download失败'

    def alive(self, url, timeout=8):
        if not url:
            return False
        h = dict(self.cfg['cdnh'])
        h['Range'] = 'bytes=0-0'
        try:
            r = self.s.get(url, headers=h, timeout=timeout, stream=True,
                           allow_redirects=True)
            ok = r.status_code in (200, 206)
            try:
                r.close()
            except Exception:
                pass
            return ok
        except Exception:
            return False

    def resolve(self, pid, pc='', fid='', ftok='', verify=True):
        """返回 (直链, 请求头, 说明)；说明里带每一路的返回码"""
        st = self.token(pid, pc)
        if not st:
            return '', {}, '分享token失败(pwd_id=%s 提取码=%s)' % (pid, pc or '无')
        cands, diag = [], []
        for name, fn in (('rich', self.rich), ('item', self.item_urls),
                         ('vprev', self.preview),
                         ('dl', self.download), ('shdl', self.share_dl)):
            try:
                u, info = fn(pid, st, fid, ftok)
            except Exception as e:
                u, info = '', 'err' + repr(e)[:20]
            diag.append('%s=%s' % (name, info))
            if u:
                cands.append((u, name))
        if self._ck():
            u, info = self.save_dl(pid, st, fid, ftok)
            diag.append('save=%s' % info)
            if u:
                cands.append((u, 'save'))
        if not cands:
            return '', {}, ' | '.join(diag)[:220]
        for u, how in cands:
            if not verify or self.alive(u):
                return u, dict(self.cfg['cdnh']), how
        return cands[0][0], dict(self.cfg['cdnh']), cands[0][1] + '(未探活)'


def _ep_sort(files):
    def key(f):
        m = re.search(r'(\d+)', f['name'])
        return (int(m.group(1)) if m else 9999, f['name'])
    return sorted(files, key=key)


def _ep_name(name, i):
    n = re.sub(r'[#$@]', '', str(name or ''))
    n = re.sub(r'\.(mp4|mkv|m3u8|ts|avi|rmvb|mov|flv|wmv|m4v|webm)$', '', n, flags=re.I)
    n = n.strip()
    return n or ('第%d集' % i)


def _pan_kind(url):
    u = (url or '').lower()
    if 'quark' in u:
        return 'quark', '夸克网盘'
    if 'uc.cn' in u:
        return 'uc', 'UC网盘'
    if 'baidu' in u:
        return 'baidu', '百度网盘'
    return '', ''


class Spider(Spider):

    def __init__(self):
        self.s = _sess()

    def getName(self):
        return '双星剧透社'

    def init(self, extend=''):
        try:
            super().init(extend)
        except Exception:
            pass

    def homeContent(self, filter=False):
        return {'class': [{'type_id': k, 'type_name': v} for k, v in CATS]}

    def homeVideoContent(self):
        return {'list': _parse_items(_get(self.s, BASE + '/'))}

    def categoryContent(self, tid, pg, filter=None, extend=None):
        tid = str(tid or 'dj')
        try:
            pg = int(str(pg))
        except Exception:
            pg = 1
        url = '%s/%s/' % (BASE, tid) if pg <= 1 else '%s/%s/page/%d/' % (BASE, tid, pg)
        html = _get(self.s, url)
        items = _parse_items(html, BASE)
        pages = _parse_pages(html)
        return {'page': pg, 'pagecount': max(pages, pg), 'limit': 20,
                'total': max(pages, pg) * 20, 'list': items}

    def searchContent(self, key, quick=False, pg='1'):
        kw = quote(str(key or '').strip())
        html = _get(self.s, '%s/search/?keyword=%s' % (BASE, kw))
        return {'list': _parse_items(html, BASE)}

    def detailContent(self, array):
        vid = array[0] if isinstance(array, (list, tuple)) and array else array
        vid = str(vid or '')
        url = _id_url(vid)
        html = _get(self.s, url)
        if not html:
            return {'list': [{'vod_id': vid, 'vod_name': vid, 'vod_play_from': '剧透社',
                              'vod_play_url': '暂无线路$'}]}
        name = ''
        m = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
        if m:
            name = _txt(m.group(1))
        if not name:
            m = re.search(r'<title>(.*?)</title>', html, re.S)
            name = _txt(m.group(1)).split('-')[0] if m else vid
        pic = ''
        mi = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', html, re.I)
        if mi:
            pic = mi.group(1)
        content = ''
        mc = re.search(r'(?:剧情简介|简介)[：:]\s*</?[^>]*>?\s*(.*?)<', html, re.S)
        if mc:
            content = _txt(mc.group(1))

        pans = []
        for m in re.finditer(r'<a[^>]*>', html):
            tag = m.group(0)
            h = re.search(r'href="([^"]+)"', tag)
            if not h:
                continue
            href = h.group(1)
            if href.startswith('//'):
                href = 'https:' + href
            kind, label = _pan_kind(href)
            if kind and href.startswith('http'):
                if all(href != p[1] for p in pans):
                    pans.append((label, href))
        if not pans:
            for m in re.finditer(r'https?://[^\s"\'<>]+', html):
                href = m.group(0)
                kind, label = _pan_kind(href)
                if kind and all(href != p[1] for p in pans):
                    pans.append((label, href))

        pc_page = ''
        mp = re.search(r'(?:提取码|访问码|密码)\s*[:：]?\s*([0-9a-zA-Z]{4})', _txt(html or ''))
        if mp:
            pc_page = mp.group(1)

        froms, urls = [], []
        for label, href in pans[:4]:
            kind, _ = _pan_kind(href)
            eps = []
            if kind == 'quark':
                try:
                    q = QuarkDrive(COOKIE)
                    pc0 = (QuarkDrive._parse_share(href, pc_page)[1] or pc_page)
                    vid_list = q.list_videos(href, pc0)
                    for i, f in enumerate(vid_list, 1):
                        eps.append('%s$quark@@%s@@%s@@%s@@%s' % (
                            _ep_name(f.get('file_name'), i), f.get('pwd_id', ''),
                            pc0, f.get('fid', ''), f.get('share_fid_token', '')))
                except Exception:
                    eps = []
            elif kind == 'uc':
                try:
                    p = _Pan('uc')
                    pid = p.pwd_id(href)
                    pc = p.passcode(href) or pc_page
                    if pid:
                        st = p.token(pid, pc)
                        if st:
                            files = _ep_sort(p.walk(pid, st))
                            for i, f in enumerate(files, 1):
                                eps.append('%s$%s@@%s@@%s@@%s@@%s' % (
                                    _ep_name(f['name'], i), kind, pid, pc, f['fid'], f['token']))
                except Exception:
                    eps = []
            if not eps:
                eps = ['%s$%s@@%s@@@@@@' % (label, kind or 'pan', href)]
            froms.append(label)
            urls.append('#'.join(eps))

        if not froms:
            froms = ['剧透社']
            urls = ['暂无线路$']

        vod = {'vod_id': vid, 'vod_name': name, 'vod_pic': pic, 'vod_content': content,
               'vod_remarks': '', 'vod_year': '',
               'vod_play_from': '$$$'.join(froms), 'vod_play_url': '$$$'.join(urls)}
        return {'list': [vod]}

    def _cookie(self):
        if COOKIE:
            return COOKIE
        e = self.extend
        if isinstance(e, str) and e.strip().startswith('{'):
            try:
                d = json.loads(e)
                return d.get('quark_cookie') or d.get('cookie') or ''
            except Exception:
                return ''
        return ''

    def playerContent(self, flag, pid, vipFlags=None):
        pid = unquote(str(pid or ''))
        parts = pid.split('@@')
        kind = parts[0] if parts else ''
        if kind == 'quark' and len(parts) >= 5:
            pid2, pc, fid, ftok = parts[1], parts[2], parts[3], parts[4]
            q = QuarkDrive(self._cookie() or COOKIE)
            try:
                if pc:
                    q._get_stoken(pid2, pc)
            except Exception:
                pass
            info = {}
            try:
                info = q.download_info(pid2, fid, ftok) or {}
            except Exception:
                info = {}
            url = info.get('url') or ''
            hdr = info.get('headers') or q._cdn_clean_headers()
            if url and not q.stream_alive(url, headers=hdr):
                try:
                    info2 = q.download_info(pid2, fid, ftok) or {}
                except Exception:
                    info2 = {}
                if info2.get('url'):
                    url, hdr = info2['url'], (info2.get('headers') or hdr)
            if url:
                return {'parse': 0, 'url': url, 'playUrl': '',
                        'header': json.dumps(hdr)}
            return {'parse': 0, 'url': '', 'playUrl': '', 'header': '',
                    'msg': '免登录取流失败（QuarkDrive 三路皆空）'}
        if kind == 'uc' and len(parts) >= 5:
            pid2, pc, fid, ftok = parts[1], parts[2], parts[3], parts[4]
            try:
                p = _Pan(kind, self._cookie())
                url, hdr, how = p.resolve(pid2, pc, fid, ftok)
            except Exception:
                url, hdr, how = '', {}, '异常'
            if url:
                return {'parse': 0, 'url': url, 'playUrl': '',
                        'header': json.dumps(hdr)}
            return {'parse': 0, 'url': '', 'playUrl': '', 'header': '',
                    'msg': '网盘直链获取失败：' + str(how)}
        if kind == 'baidu':
            return {'parse': 0, 'url': '', 'playUrl': '', 'header': '',
                    'msg': '百度网盘需登录转存，暂不支持直取'}
        return {'parse': 0, 'url': '', 'playUrl': '', 'header': '', 'msg': '暂无可播放地址'}
