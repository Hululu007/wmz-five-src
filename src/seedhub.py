# -*- coding: utf-8 -*-
"""SeedHub（seedhub.cc）小蜜蜂 / TVBox Python 源
=====================================================================
由「海阔视界」规则 SeedHub（author: AJ）移植：首页 / 分类 / 搜索 / 详情 / 磁力 / 网盘链接。

站点是 Cloudflare 全站防护（Just a moment）。Python 直连时两种结果：
  1) 200 正常页面        —— 直接可用
  2) 403 + Just a moment —— 需要 cf_clearance
同目录放 seedhub_cookie.txt（一行 `cf_clearance=xxx; ...` 或整条 Cookie）即可带上；
没 cookie 时首页会挂一张「需要过盾」的提示卡，不会静默空白。

线路说明（先看清楚再判断「失效」）：
  · 磁力线 —— 点开是把 magnet 交给播放器/下载器，能不能播取决于壳是否支持磁力。
  · 百度线 —— 真播：拿到分享地址后走「转存到临时目录 → 取 dlink 直链」，
              直链 8 分钟内复用，转存文件留 15 分钟；同目录放 baidu_cookie.txt
              （BDUSS=...）可换成自己的账号，没有就用内置账号。
  · 其它网盘（UC/阿里/迅雷）—— 只给分享页，能不能播取决于壳是否支持该网盘。
"""

import base64
import html as _html
import json
import os
import re
import threading
import time

import requests
from urllib.parse import unquote


# ---------------------------------------------------------------- 百度网盘
BD_COOKIE = 'BDUSS=hTd0sxblBmY3hZZjd1MTVtN0dVenJVb1llZ2N6NEhzUlpSOURtdG5uQnhoeUpwSVFBQUFBJCQAAAAAAAAAAAEAAAAcq2wzZ2FvMjMzNDUAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAHH6-mhx-vpoTm;STOKEN=f39e38007dc616d08439a9700fa4bb1e165d7e1eba9bee5f6cc759874e3453e3'
BD_TRANSFER_FID = {}
BD_TRANSFER_CACHE = {}
_BD_BDS_TOKEN = {'v': ''}


def _bd_cookie():
    """同目录 / 手机常见目录放 baidu_cookie.txt（BDUSS=...）可覆盖内置账号"""
    paths = ['/sdcard/py/baidu_cookie.txt', '/storage/emulated/0/py/baidu_cookie.txt',
             '/sdcard/Download/baidu_cookie.txt']
    try:
        paths.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     'baidu_cookie.txt'))
    except Exception:
        pass
    for q in paths:
        try:
            if os.path.exists(q):
                t = open(q, encoding='utf-8', errors='ignore').read().strip()
                if t and 'BDUSS' in t:
                    return re.sub(r'\s+', ' ', t)
        except Exception:
            continue
    return BD_COOKIE


def _dump(v):
    return "" if v is None else str(v)


class BaiduDrive:
    BASE = "https://pan.baidu.com"
    VIDEO_EXT = (".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".ts", ".m2ts",
                 ".rmvb", ".webm", ".m4v", ".iso")

    def __init__(self, cookie=""):
        # 分享页/目录用匿名会话：带失效 Cookie 反而会“提取码验证失败”
        self.pub = requests.Session()
        self.pub.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            "Referer": "https://pan.baidu.com/",
        })
        # 直链接口才用登录 Cookie
        self.s = requests.Session()
        self.s.headers.update(dict(self.pub.headers))
        if cookie:
            self.s.headers["Cookie"] = cookie

    def parse_share(self, share_url):
        """返回 (uk, shareid, surl, pwd)；匿名也能读目录，直链才要 Cookie。"""
        m = re.search(r"/s/([^?]+)", share_url or "")
        if not m:
            return "", "", "", ""
        surl = m.group(1)
        pwd = ""
        pm = re.search(r"[?&]pwd=([\w]+)", share_url or "")
        if pm:
            pwd = pm.group(1)
        try:
            r = self.pub.get(share_url, timeout=15, allow_redirects=True)
        except Exception:
            return "", "", surl, pwd
        html = r.text or ""
        uk = ""
        sid = ""
        mu = re.search(r'"share_uk"\s*:\s*"?([0-9]+)', html) or re.search(r"share_uk\s*:\s*['\"]?([0-9]+)", html)
        ms = re.search(r'"shareid"\s*:\s*"?([0-9]+)', html) or re.search(r"shareid\s*:\s*['\"]?([0-9]+)", html)
        if mu:
            uk = mu.group(1)
        if ms:
            sid = ms.group(1)
        mm = re.search(r"sur[" + "l]=(.+?)(?:&|$)", r.url or "")
        if mm:
            surl = mm.group(1)
        if pwd and surl:
            try:
                self.pub.post(self.BASE + "/share/verify",
                            params={"surl": surl, "t": str(int(time.time() * 1000)),
                                    "channel": "chunlei", "web": "1",
                                    "app_id": "250528", "clienttype": "0"},
                            data={"pwd": pwd, "vcode": "", "vcode_str": ""}, timeout=15)
            except Exception:
                pass
        return uk, sid, surl, pwd

    def _list(self, uk, sid, path="/", root=False):
        params = {"uk": uk, "shareid": sid, "order": "other", "desc": "1",
                  "showempty": "0", "web": "1", "page": "1", "num": "200",
                  "dir": path}
        params["root"] = "1" if root else "0"
        try:
            r = self.pub.get(self.BASE + "/share/list", params=params, timeout=15)
            return r.json() or {}
        except Exception:
            return {}

    def walk(self, share_url, limit=500):
        """递归列出分享里的视频文件，返回 [{file_name,path,size}]。"""
        uk, sid, surl, pwd = self.parse_share(share_url)
        if not uk or not sid:
            return []
        out = []

        def rec(path, depth, root=False):
            if len(out) >= limit or depth > 5:
                return
            data = self._list(uk, sid, path, root=root)
            for it in (data.get("list") or []):
                if len(out) >= limit:
                    break
                name = _dump(it.get("server_filename"))
                p = _dump(it.get("path"))
                isdir = str(it.get("isdir") or "0") in ("1", "true", "True")
                if isdir:
                    if p and p != path:
                        rec(p, depth + 1)
                elif name.lower().endswith(self.VIDEO_EXT):
                    out.append({"file_name": name or "未命名",
                                "path": p,
                                "fs_id": str(it.get("fs_id") or ""),
                                "size": it.get("size", 0)})

        # 根目录必须带 root=1；子目录不能带 root，否则只回根文件夹
        rec("/", 0, root=True)
        return out

    def ensure_dir(self, path="/我的资源/豆瓣临时"):
        try:
            self.s.post(self.BASE + "/api/create",
                        params={"a": "commit", "channel": "chunlei", "web": "1",
                                "app_id": "250528", "clienttype": "0"},
                        data={"path": path, "isdir": "1", "block_list": "[]", "size": "0"},
                        timeout=15)
        except Exception:
            pass

    def transfer(self, share_url, share_path, share_fid=""):
        """把分享里的单个文件转存到自己的临时目录，返回自己的路径。"""
        uk, sid, surl, pwd = self.parse_share(share_url)
        if not uk or not sid:
            return ""
        self.ensure_dir()
        sekey = unquote(self.pub.cookies.get_dict().get("BDCLND", ""))
        try:
            r = self.s.post(self.BASE + "/share/transfer",
                            params={"shareid": sid, "from": uk, "sekey": sekey,
                                    "ondup": "overwrite", "async": "1",
                                    "channel": "chunlei", "web": "1",
                                    "app_id": "250528", "clienttype": "0"},
                            data={"fsidlist": json.dumps([share_fid or share_path], ensure_ascii=False),
                                  "path": "/我的资源/豆瓣临时"}, timeout=30)
            data = r.json() or {}
            if data.get("errno") == 0:
                own = "/我的资源/豆瓣临时/" + os.path.basename(share_path)
                try:
                    extra = (data.get("extra") or {}).get("list") or []
                    if extra:
                        fid = str(extra[0].get("to_fs_id") or "")
                        if fid:
                            BD_TRANSFER_FID[own] = fid
                except Exception:
                    pass
                return own
        except Exception:
            pass
        return ""

    def _bdstoken(self):
        if _BD_BDS_TOKEN.get("v"):
            return _BD_BDS_TOKEN["v"]
        try:
            r = self.s.get(self.BASE + "/api/gettemplatevariable",
                           params={"fields": json.dumps(["bdstoken"], ensure_ascii=False)},
                           timeout=15)
            v = ((r.json() or {}).get("result") or {}).get("bdstoken") or ""
            if v:
                _BD_BDS_TOKEN["v"] = v
            return v
        except Exception:
            return ""

    def delete_file(self, fs_id):
        """只删自己转存的临时文件；本地包也是播完 3 秒后删。"""
        if not fs_id or not BD_COOKIE:
            return False
        token = self._bdstoken()
        try:
            h = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                              "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36",
                 "Accept": "application/json;charset=UTF-8",
                 "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                 "Referer": "https://pan.baidu.com",
                 "Cookie": BD_COOKIE}
            r = self.s.post(self.BASE + "/api/filemanager",
                            params={"async": "2", "onnest": "fail", "opera": "delete",
                                    "bdstoken": token},
                            data={"filelist": json.dumps([str(fs_id)], ensure_ascii=False)},
                            headers=h, timeout=20)
            data = r.json() or {}
            return data.get("errno") == 0
        except Exception:
            return False

    def clean_temp(self, path="/我的资源/豆瓣临时"):
        """清空临时目录里的文件（开了 bd_clean_temp 才调用）。"""
        token = self._bdstoken()
        h = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                              "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36",
             "Accept": "application/json;charset=UTF-8",
             "Cookie": BD_COOKIE,
             "Referer": "https://pan.baidu.com"}
        total = 0
        start = 0
        while start < 10000:
            try:
                r = self.s.get(self.BASE + "/api/list",
                               params={"dir": path, "order": "time", "desc": "1",
                                       "web": "1", "app_id": "250528", "clienttype": "0",
                                       "bdstoken": token, "channel": "chunlei",
                                       "start": str(start), "limit": "1000"},
                               headers=h, timeout=20)
                data = r.json() or {}
                items = data.get("list") or []
            except Exception:
                break
            for it in items:
                if it.get("isdir"):
                    continue
                fid = it.get("fs_id")
                if fid and self.delete_file(fid):
                    total += 1
            if len(items) < 1000:
                break
            start += 1000
        return total

    def find_fid(self, path):
        """按文件路径查 fs_id；找不到返回空。"""
        parent = os.path.dirname(path) or "/"
        name = os.path.basename(path)
        token = self._bdstoken()
        try:
            r = self.s.get(self.BASE + "/api/list",
                           params={"dir": parent, "order": "name", "desc": "0",
                                   "web": "1", "app_id": "250528", "clienttype": "0",
                                   "bdstoken": token, "channel": "chunlei",
                                   "start": "0", "limit": "1000", "key": name},
                           headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                                                  "Chrome/151.0.0.0 Safari/537.36",
                                    "Accept": "application/json;charset=UTF-8",
                                    "Cookie": BD_COOKIE, "Referer": "https://pan.baidu.com"},
                           timeout=20)
            for it in (r.json() or {}).get("list") or []:
                if it.get("server_filename") == name and not it.get("isdir"):
                    return str(it.get("fs_id") or "")
        except Exception:
            pass
        return ""

    def _schedule_delete(self, own):
        def _run():
            fid = BD_TRANSFER_FID.get(own, "") or self.find_fid(own)
            if not fid:
                return
            time.sleep(900.0)       # 留 15 分钟：拖进度/重播都直接复用，不用再转存一遍
            self.delete_file(fid)
        t = threading.Thread(target=_run, daemon=True)
        t.start()

    def play_share(self, share_url, share_path, share_fid=""):
        if not share_url or not share_path:
            return {"parse": 0, "url": "", "msg": "百度线路参数不完整"}
        own = BD_TRANSFER_CACHE.get(share_path, "")
        # 之前已经转存过：先直接取直链，避免重复转存
        if own:
            res = self.play(own)
            if res.get("url"):
                self._schedule_delete(own)
                return res
        own = "/我的资源/豆瓣临时/" + os.path.basename(share_path)
        res = self.play(own)
        if res.get("url"):
            BD_TRANSFER_CACHE[share_path] = own
            self._schedule_delete(own)
            return res
        own = self.transfer(share_url, share_path, share_fid)
        if not own:
            return {"parse": 0, "url": "", "msg": "百度转存失败，请重试或换线路"}
        BD_TRANSFER_CACHE[share_path] = own
        # 刚转存的文件百度索引有延迟，errno 12 时重试几秒
        for _ in range(4):
            res = self.play(own)
            if res.get("url"):
                self._schedule_delete(own)
                return res
            time.sleep(1.0)
        return {"parse": 0, "url": "", "msg": "百度转存后索引超时，请再点一次"}

    def _direct(self, path):
        if not path or not BD_COOKIE:
            return ""
        # 优先用本地包同款 mediainfo（origin=dlna），它的 dlink 不会像 filemetas 那样 503
        try:
            h = {"User-Agent": "netdisk;12.11.9;V2238A;android-android;12;JSbridge4.4.0;jointBridge;1.1.0;", "Cookie": BD_COOKIE}
            r = self.s.get(self.BASE + "/api/mediainfo",
                           params={"type": "M3U8_FLV_264_480", "path": path,
                                   "clienttype": "80", "origin": "dlna"},
                           headers=h, timeout=20)
            data = r.json() or {}
            info = data.get("info") or {}
            u = _dump(info.get("dlink")) if isinstance(info, dict) else ""
            if u:
                return u
        except Exception:
            pass
        # 兜底再走 filemetas
        try:
            r = self.s.get(self.BASE + "/api/filemetas",
                           params={"target": json.dumps([path], ensure_ascii=False),
                                   "dlink": "1", "web": "1", "channel": "chunlei",
                                   "app_id": "250528", "clienttype": "0"}, timeout=20)
            data = r.json() or {}
            info = data.get("info") or []
            if data.get("errno") == 0 and info:
                return _dump(info[0].get("dlink"))
        except Exception:
            pass
        return ""

    def play(self, path):
        if not path or not BD_COOKIE:
            return {"parse": 0, "url": "", "msg": "百度网盘未配置 BDUSS，无法取直链"}
        u = self._direct(path)
        if not u:
            return {"parse": 0, "url": "", "msg": "百度直链获取失败，请重试"}
        # 本地包 bdPlay 的做法：直链 + 播放头，不再套本机代理，少一层转发。
        return {"parse": 0, "url": u,
                "header": {"Referer": "https://pan.baidu.com",
                           "Cookie": BD_COOKIE,
                           "User-Agent": "netdisk;12.11.9;V2238A;android-android;12;JSbridge4.4.0;jointBridge;1.1.0;"}}

_BD_DRIVE_BOX = {}
_BD_PLAY_CACHE = {}
_BD_EP_CACHE = {}


def _bd_drive():
    d = _BD_DRIVE_BOX.get('d')
    if d is None:
        d = BaiduDrive(_bd_cookie())
        _BD_DRIVE_BOX['d'] = d
    return d


def _bd_expand(share, budget=8.0, limit=400):
    """百度分享 → 视频文件列表；超时返回空（调用方退化成懒解析）"""
    box = {}

    def _w():
        try:
            box['f'] = _bd_drive().walk(share, limit=limit)
        except Exception:
            box['f'] = []

    t = threading.Thread(target=_w, daemon=True)
    t.start()
    t.join(max(1.0, budget))
    return box.get('f') or []


def _bd_play(tok):
    """bdpan|分享|路径|fsid → 直链（8 分钟内复用）"""
    parts = _dump(tok).split('|')
    if len(parts) < 4:
        return {'parse': 0, 'url': '', 'msg': '百度线路参数不完整'}
    share, path, fid = parts[1], parts[2], parts[3]
    ck = '%s|%s|%s' % (share, path, fid)
    hit = _BD_PLAY_CACHE.get(ck)
    if hit and hit[0] > time.time():
        return dict(hit[1])
    try:
        res = _bd_drive().play_share(share, path, fid) or {}
    except Exception as e:
        return {'parse': 0, 'url': '', 'msg': '百度播放异常：%s' % e}
    if res.get('url'):
        _BD_PLAY_CACHE[ck] = (time.time() + 480, dict(res))
        while len(_BD_PLAY_CACHE) > 100:
            _BD_PLAY_CACHE.pop(next(iter(_BD_PLAY_CACHE)), None)
    return res


SH_HOST = 'https://seedhub.cc'
SH_UA = ('Mozilla/5.0 (Linux; Android 13; Redmi K80 Ultra) AppleWebKit/537.36 '
         '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')

HOME_TTL = 600
DETAIL_TTL = 900
_CACHE = {}
_LOCK = threading.Lock()
_CF = {'blocked': False, 'ts': 0.0}

PAN_LABEL = (
    ('pan.baidu.com', '百度网盘'),
    ('drive.uc.cn', 'UC网盘'),
    ('pan.xunlei.com', '迅雷云盘'),
    ('aliyundrive', '阿里云盘'),
    ('alipan', '阿里云盘'),
    ('cloud.189.cn', '天翼云盘'),
    ('caiyun', '移动云盘'),
)


# ----------------------------------------------------------------------------
# 基础工具
# ----------------------------------------------------------------------------
def _cache_get(key):
    it = _CACHE.get(key)
    if it and it[0] > time.time():
        return it[1]
    return None


def _cache_put(key, val, ttl):
    with _LOCK:
        _CACHE[key] = (time.time() + ttl, val)
        if len(_CACHE) > 200:
            _CACHE.pop(next(iter(_CACHE)), None)


def _unesc(s):
    return re.sub(r'\s+', ' ', _html.unescape(str(s or ''))).strip()


def _strip(s):
    return _unesc(re.sub(r'<[^>]+>', ' ', str(s or '')))


def _b64e(s):
    return base64.urlsafe_b64encode(str(s).encode('utf-8')).decode('ascii').rstrip('=')


def _b64d(s):
    s = str(s or '')
    s += '=' * (-len(s) % 4)
    return base64.urlsafe_b64decode(s.encode('ascii')).decode('utf-8')


def _cookie():
    paths = ['/sdcard/py/seedhub_cookie.txt', '/storage/emulated/0/py/seedhub_cookie.txt']
    try:
        paths.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     'seedhub_cookie.txt'))
    except Exception:
        pass
    for p in paths:
        try:
            if os.path.exists(p):
                t = open(p, encoding='utf-8', errors='ignore').read().strip()
                if t:
                    return re.sub(r'\s+', ' ', t)
        except Exception:
            continue
    return ''


def _is_cf(text):
    t = text or ''
    return ('Just a moment' in t or 'Attention Required' in t or 'cf-challenge' in t
            or 'Checking your browser' in t or 'challenges.cloudflare.com' in t)


def _http(url, referer=None, timeout=15):
    h = {'User-Agent': SH_UA,
         'Referer': referer or (SH_HOST + '/'),
         'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
         'Accept-Language': 'zh-CN,zh;q=0.9'}
    ck = _cookie()
    if ck:
        h['Cookie'] = ck
    r = requests.get(url, headers=h, timeout=timeout, allow_redirects=False)
    txt = r.text or ''
    if _is_cf(txt):
        _CF['blocked'] = True
        _CF['ts'] = time.time()
    else:
        _CF['blocked'] = False
    return r.status_code, txt, r.headers


def _get_html(url, referer=None, timeout=15):
    code, txt, _ = _http(url, referer=referer, timeout=timeout)
    if code != 200 or _is_cf(txt) or len(txt) < 2000:
        return ''
    return txt


# ----------------------------------------------------------------------------
# 列表页解析（首页 / 分类 / 搜索 同一套 DOM）
# ----------------------------------------------------------------------------
_COVER_SPLIT = '<div class="cover"'


def _parse_covers(page):
    """返回 [{vod_id, vod_name, vod_pic, vod_year, vod_remarks, 类型}]"""
    out = []
    if not page:
        return out
    for blk in page.split(_COVER_SPLIT)[1:]:
        hm = re.search(r'href="(/movies/(\d+)/?)"', blk)
        if not hm:
            continue
        vid = hm.group(2)
        pic = ''
        pm = re.search(r'<img[^>]*src="([^"]+)"', blk)
        if pm:
            pic = pm.group(1)
            if pic.startswith('//'):
                pic = 'https:' + pic
        tm = re.search(r'<h2>.*?</a>\s*([^<]+)</h2>', blk, re.S)
        title = _unesc(tm.group(1)) if tm else ''
        if not title:
            om = re.search(r'alt="([^"]*)"', blk)
            title = _unesc(om.group(1)) if om else ''
        title = re.sub(r'^#\s*', '', title)
        # 第一个 <li> 之后的纯文本行：年代 / 类型 / 地区 / 语言 / 演员
        meta = ''
        mm = re.search(r'<li>([^<]*\d{4}[^<]*)</li>', blk)
        if mm:
            meta = _unesc(mm.group(1))
        year = ''
        ym = re.search(r'(19|20)\d{2}', meta or title)
        if ym:
            year = ym.group(0)
        genres = re.findall(r'<a[^>]*title="([^"]+)"[^>]*href="/categories/\d+/types/', blk)
        score = ''
        sm = re.search(r'豆瓣评分:\s*<a[^>]*>([^<]+)</a>', blk)
        if sm:
            score = _unesc(sm.group(1))
        cat = ''
        if meta:
            parts = [x.strip() for x in meta.split('/')]
            if len(parts) >= 2:
                cat = parts[1]
        remarks = ' · '.join([x for x in (score and ('豆瓣' + score), '/'.join(genres[:2])) if x])
        out.append({'vod_id': vid, 'vod_name': title, 'vod_pic': pic,
                    'vod_year': year, 'vod_remarks': remarks,
                    'vod_area': cat})
    return out


def _home_url(page=1, order='update'):
    if page <= 1:
        return SH_HOST + '/'
    return SH_HOST + '/movies/?page=%d&order=%s' % (page, order)


def _cat_url(tid, page, ext=None):
    ext = ext or {}
    order = ext.get('order') or 'update'
    typ = ext.get('type') or ''
    base = SH_HOST + '/categories/%s' % (tid,)
    if typ:
        base += '/types/%s' % (typ,)
    return base + '/movies/?page=%d&order=%s' % (page, order)


def _parse_orders(page):
    """分类页里的筛选（类型 / 排序）→ TVBox filter"""
    out = {}
    types = re.findall(r'href="/categories/\d+/types/(\d+)/movies/"[^>]*>([^<]+)</a>', page)
    if types:
        out['type'] = [{'n': _unesc(name), 'v': tid} for tid, name in types]
    return out


# ----------------------------------------------------------------------------
# 详情页解析
# ----------------------------------------------------------------------------
def _parse_detail(page, vid):
    det = {'vod_id': vid, 'vod_name': '', 'vod_pic': '', 'vod_content': '',
           'vod_year': '', 'vod_area': '', 'vod_remarks': '',
           'vod_actor': '', 'vod_director': '', 'vod_play_from': '',
           'vod_play_url': '', 'vod_play_note': ''}
    if not page:
        return det
    tm = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
    if tm:
        det['vod_name'] = re.sub(r'^#\s*', '', _strip(tm.group(1)))
    cm = re.search(r'class="cover-container".*?<img[^>]*src="([^"]+)"', page, re.S)
    if cm:
        det['vod_pic'] = cm.group(1)

    # 信息表
    im = re.search(r'class="cover-container".*?<ul>(.*?)</ul>', page, re.S)
    info = {}
    if im:
        for li in im.group(1).split('</li>'):
            txt = _strip(li)
            if not txt:
                continue
            km = re.match(r'^([^:：]{1,8})[:：]\s*(.*)$', txt)
            if km:
                info[km.group(1)] = km.group(2)
    det['vod_year'] = re.search(r'(19|20)\d{2}', info.get('上映时间', '') or info.get('首播时间', '')).group(0) \
        if re.search(r'(19|20)\d{2}', info.get('上映时间', '') or info.get('首播时间', '')) else ''
    det['vod_area'] = info.get('地区', '')
    det['vod_actor'] = info.get('主演', '')
    det['vod_director'] = info.get('导演', '')
    note_bits = []
    if info.get('类型'):
        note_bits.append(info['类型'])
    if info.get('豆瓣评分'):
        note_bits.append('豆瓣' + info['豆瓣评分'])
    det['vod_remarks'] = ' · '.join(note_bits)

    dm = re.search(r'<h2[^>]*id="description"[^>]*>.*?</h2>\s*<p>(.*?)</p>', page, re.S)
    if dm:
        det['vod_content'] = _strip(dm.group(1))

    # 磁力（seeds）
    seeds = []
    sm = re.search(r'<ul class="seeds"[^>]*>(.*?)</ul>', page, re.S)
    if sm:
        for li in sm.group(1).split('<li>')[1:]:
            ah = re.search(r'href="(/link_start/\?seed_id=\d+[^"]*)"', li)
            at = re.search(r'title="([^"]*)"', li)
            sz = re.search(r'<code class="size">([^<]+)</code>', li)
            feats = re.findall(r'<code class="seed-feature">([^<]+)</code>', li)
            if not ah:
                continue
            name = _unesc(at.group(1)) if at else ('磁力' + (sz.group(1) if sz else ''))
            seeds.append({'url': _html.unescape(ah.group(1)),
                          'name': name,
                          'size': _unesc(sz.group(1)) if sz else '',
                          'feats': [_unesc(f) for f in feats]})

    # 网盘（pan-links）
    pans = []
    pm2 = re.search(r'<ul class="pan-links"[^>]*>(.*?)</ul>', page, re.S)
    if pm2:
        for li in pm2.group(1).split('<li>')[1:]:
            ah = re.search(r'href="(/link_start/\?redirect_to=pan_id_\d+[^"]*)"', li)
            at = re.search(r'title="([^"]*)"', li)
            dl = re.search(r'data-link="([^"]*)"', li)
            if not ah:
                continue
            pans.append({'url': _html.unescape(ah.group(1)),
                         'name': _unesc(at.group(1)) if at else '网盘',
                         'host': _unesc(dl.group(1)) if dl else ''})

    # 推荐
    rec = []
    rm = re.search(r'id="recommend".*?<ul class="pictures">(.*?)</ul>', page, re.S)
    if rm:
        for li in rm.group(1).split('<li>')[1:]:
            h = re.search(r'href="(/movies/(\d+)/?)"', li)
            if not h:
                continue
            t = re.search(r'<div>([^<]+)</div>', li)
            p = re.search(r'<img[^>]*src="([^"]+)"', li)
            rec.append({'vod_id': h.group(2), 'vod_name': _unesc(t.group(1)) if t else '',
                        'vod_pic': p.group(1) if p else ''})
    det['_rec'] = rec

    froms, urls = [], []
    if seeds:
        froms.append('🧲磁力')
        items = []
        for i, s in enumerate(seeds, 1):
            lab = s['name']
            if len(lab) > 60:
                lab = lab[:58] + '…'
            tag = '·'.join([x for x in s['feats'][:2] if x])
            label = '磁力%02d' % i
            if tag:
                label += '[' + tag + ']'
            if s['size']:
                label += ' ' + s['size']
            items.append('%s$%s' % (label, 'seed:' + _b64e(s['url'])))
        urls.append('#'.join(items))
    for host in dict.fromkeys([h for h, _l in PAN_LABEL]):
        label = dict(PAN_LABEL)[host]
        got = [p for p in pans if p['host'] and host in p['host']]
        if not got or label in froms:
            continue
        froms.append(label)
        items = []
        for i, p in enumerate(got, 1):
            lab = re.sub(r'\s+', ' ', p['name'])
            if len(lab) > 44:
                lab = lab[:42] + '…'
            items.append('%s$%s' % (lab, 'pan:' + _b64e(p['url'])))
        urls.append('#'.join(items))
    det['vod_play_from'] = '$$$'.join(froms)
    det['vod_play_url'] = '$$$'.join(urls)
    return det


# ----------------------------------------------------------------------------
# Spider
# ----------------------------------------------------------------------------
class Spider(object):
    def init(self, extend=''):
        self.extend = extend or ''

    # 首页 ---------------------------------------------------------------
    def homeContent(self, filter=False):
        page = _get_html(_home_url())
        if not page:
            return {'class': [], 'filters': {}, 'list': [_cf_card()]}
        items = _parse_covers(page)
        cats = [{'type_id': '1', 'type_name': '电影'},
                {'type_id': '2', 'type_name': '动漫'},
                {'type_id': '3', 'type_name': '剧集'}]
        filters = {}
        for cid in ('1', '2', '3'):
            f = _parse_orders(_get_html(_cat_url(cid, 1)) or '')
            if f:
                filters[cid] = [{'key': 'type', 'name': '类型', 'value': f['type']},
                                {'key': 'order', 'name': '排序', 'value': [
                                    {'n': '最近更新', 'v': 'update'},
                                    {'n': '上映时间', 'v': 'date'},
                                    {'n': '豆瓣评分', 'v': 'score'}]}]
        return {'class': cats, 'filters': filters, 'list': items}

    def homeVideoContent(self):
        return {'list': _parse_covers(_get_html(_home_url()))}

    # 分类 ---------------------------------------------------------------
    def categoryContent(self, tid, pg, filter=False, extend=None):
        ext = {}
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(extend, str) and extend.strip() in ('', '{}'):
            ext = {}
        page = _get_html(_cat_url(tid, int(pg), ext))
        lst = _parse_covers(page)
        return {'list': lst, 'page': int(pg), 'pagecount': 9999, 'limit': len(lst),
                'total': 9999 * max(len(lst), 1)}

    # 搜索 ---------------------------------------------------------------
    def searchContent(self, key, quick=False, pg='1'):
        kw = urllib_quote(key)
        for u in (SH_HOST + '/search?q=' + kw, SH_HOST + '/?s=' + kw,
                  SH_HOST + '/search/?keyword=' + kw):
            page = _get_html(u)
            lst = _parse_covers(page)
            if lst:
                return {'list': lst, 'page': 1}
        return {'list': [_empty_card(key)]}

    # 详情 ---------------------------------------------------------------
    def detailContent(self, array):
        key = array[0] if isinstance(array, list) and array else str(array)
        vid = re.search(r'(\d+)', str(key))
        vid = vid.group(1) if vid else ''
        hit = _cache_get('d:' + vid)
        if hit:
            return {'list': [hit]}
        page = _get_html(SH_HOST + '/movies/%s/' % vid)
        det = _parse_detail(page, vid)
        try:
            froms = det['vod_play_from'].split('$$$') if det['vod_play_from'] else []
            urls = det['vod_play_url'].split('$$$') if det['vod_play_url'] else []
            if '百度网盘' in froms:
                k = froms.index('百度网盘')
                got = _baidu_items(urls[k].split('#'))
                if got:
                    urls[k] = '#'.join(got)
                    det['vod_play_url'] = '$$$'.join(urls)
        except Exception:
            pass
        _cache_put('d:' + vid, det, DETAIL_TTL)
        return {'list': [det]}

    # 播放 ---------------------------------------------------------------
    def playerContent(self, flag, pdt, vipFlags=None):
        tok = str(pdt or '')
        if tok.startswith('bdpan|'):
            return _bd_play(tok)
        if tok.startswith('bdlazy:'):
            share = _b64d(tok[7:])
            files = _bd_expand(share, budget=8.0, limit=40)
            if not files:
                return {'parse': 0, 'url': '', 'msg': '百度目录没列出来，再点一次'}
            files.sort(key=lambda x: _dump(x.get('file_name')))
            f = files[0]
            return _bd_play('bdpan|%s|%s|%s' % (share, _dump(f.get('path')),
                                                _dump(f.get('fs_id'))))
        target = ''
        try:
            if tok.startswith('seed:'):
                path = _b64d(tok[5:])
            elif tok.startswith('pan:'):
                path = _b64d(tok[4:])
            else:
                path = tok
            if not path.startswith('http'):
                path = SH_HOST + path
            target = _resolve_link(path)
        except Exception:
            target = ''
        if not target:
            return {'parse': 1, 'playUrl': '', 'url': '', 'header': {}}
        if target.startswith('magnet:'):
            return {'parse': 0, 'playUrl': '', 'url': target, 'header': {}, 'jx': 0}
        return {'parse': 0, 'playUrl': '', 'url': target, 'header': {}, 'jx': 0}


# ----------------------------------------------------------------------------
def urllib_quote(s):
    import urllib.parse
    return urllib.parse.quote(str(s or ''))


def _resolve_link(path):
    """link_start 是跳板：按 302 Location 取 magnet / 网盘分享地址"""
    try:
        r = requests.get(path, headers={'User-Agent': SH_UA, 'Referer': SH_HOST + '/'},
                         timeout=12, allow_redirects=False)
        loc = r.headers.get('Location') or ''
        if loc:
            return _html.unescape(loc)
        txt = r.text or ''
        m = re.search(r'(magnet:\?xt=[^"\'\s<>]+)', txt)
        if m:
            return _html.unescape(m.group(1))
        m = re.search(r'https?://[^"\'\s<>]*(?:pan\.baidu\.com|pan\.quark\.cn|drive\.uc\.cn|'
                      r'pan\.xunlei\.com|aliyundrive|alipan)[^"\'\s<>]*', txt)
        if m:
            return _html.unescape(m.group(0))
        return ''
    except Exception:
        return ''


def _baidu_items(tokens, budget=10.0):
    """百度分享令牌 → 集表：第N集$bdpan|分享|路径|fsid"""
    if not tokens:
        return []
    box = {'v': []}

    def _w():
        items = []
        for tok in tokens:
            try:
                path = _b64d(tok[4:]) if tok.startswith('pan:') else tok
                if not path.startswith('http'):
                    path = SH_HOST + path
                share = _resolve_link(path)
                if not share:
                    continue
                files = _bd_expand(share, budget=max(2.0, budget - 1))
                if not files:
                    items.append('待列目录$bdlazy:' + _b64e(share))
                    continue
                files.sort(key=lambda x: _dump(x.get('file_name')))
                for i, f in enumerate(files, 1):
                    lab = _dump(f.get('file_name')) or ('第%d集' % i)
                    if len(lab) > 40:
                        lab = lab[:38] + '…'
                    items.append('%s$bdpan|%s|%s|%s' % (
                        lab, share, _dump(f.get('path')), _dump(f.get('fs_id'))))
            except Exception:
                continue
        box['v'] = items

    t = threading.Thread(target=_w, daemon=True)
    t.start()
    t.join(max(2.0, budget))
    return box.get('v') or []


def _cf_card():
    return {'vod_id': 'card_cf', 'vod_name': '⚠️ SeedHub 需要过盾（Cloudflare）',
            'vod_pic': '', 'vod_remarks': '点我看怎么过',
            'vod_content': ('这台设备的 Python 请求被 Cloudflare 挡了（Just a moment）。\n'
                            '做法：在壳里用内置浏览器打开一次 https://seedhub.cc/ 过盾，'
                            '然后把 Cookie 里的 cf_clearance 存成 seedhub_cookie.txt，'
                            '放到源码同一目录（比如 /sdcard/py/）。\n'
                            '没有 cookie 时首页/分类/详情都拿不到，这是站点防护，不是源坏了。')}


def _empty_card(key):
    return {'vod_id': 'card_empty', 'vod_name': '没有结果：' + str(key),
            'vod_pic': '', 'vod_remarks': '站内搜索被盾/无此片',
            'vod_content': ('站内搜索页返回盾页或没有命中。可以在「分类」里翻，'
                            '或者换个关键词再试一次。')}
