#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Pomo · 4K原盘（pomo.mom）夸克网盘免登录播放源

import base64
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, unquote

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

    def _file_download(self, pwd_id, stoken, fid, fid_token):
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
        return {"url": dl, "size": int(arr[0].get("size") or 0),
                "name": arr[0].get("file_name", ""),
                "headers": {"User-Agent": GUEST_UA, "Accept-Encoding": "identity",
                            "Referer": "https://pan.quark.cn"}}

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


# ---------------------------------------------------------------- 站点

CARD_SPLIT = 'class="bg-cardbg'


def parse_cards(html):
    out = []
    parts = html.split(CARD_SPLIT)
    for p in parts[1:]:
        blk = p[:3000]
        m = re.search(r'<a href="https?://[^/"]+/(\d{2,7})"', blk)
        if not m:
            continue
        vid = m.group(1)
        img = re.search(r'<img[^>]+src="([^"]+)"[^>]*alt="([^"]*)"', blk)
        pic = _fix_pic(img.group(1)) if img else ''
        alt = _strip(img.group(2)) if img else ''
        h3 = re.search(r'<h3[^>]*>(.*?)</h3>', blk, re.S)
        name = _strip(re.sub(r'<[^>]+>', '', h3.group(1))) if h3 else alt
        if not name:
            name = alt
        year = ''
        ym = re.search(r'\((\d{4})\)', alt)
        if ym:
            year = ym.group(1)
            name = re.sub(r'\s*\(%s\)\s*' % year, '', name)
        tags = re.findall(r'<div class="tag">([^<]*)(?:<span[^>]*>([^<]*)</span>)?', blk)
        remark = ''
        for t in tags:
            if t[0].strip() and t[1].strip() and t[1].strip() not in ('N/A',):
                remark = t[1].strip()
                break
        out.append({"vod_id": vid, "vod_name": _strip(name), "vod_pic": pic,
                    "vod_remarks": remark, "vod_year": year})
    # 去重
    seen = set()
    res = []
    for v in out:
        if v['vod_id'] in seen or not v['vod_name']:
            continue
        seen.add(v['vod_id'])
        res.append(v)
    return res


def parse_pagecount(html, path):
    if path in ('', '/'):
        pat = r'https?://[^/"]+/page/(\d+)'
    else:
        pat = re.escape(path.rstrip('/')) + r'/page/(\d+)'
    nums = [int(x) for x in re.findall(pat, html)]
    return max(nums) if nums else 0


class Spider(Spider):
    def __init__(self):
        self.host = HOSTS[0]
        self.quark = None
        self._host_checked = 0
        self._lock = threading.Lock()

    def getName(self):
        return "Pomo·4K"

    def init(self, extend=""):
        self.quark = self.quark or QuarkDrive()

    # ---------------- 基础请求
    def _sess(self):
        s = requests.Session()
        s.headers.update({"User-Agent": WEB_UA,
                          "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                          "Accept-Language": "zh-CN,zh;q=0.9"})
        return s

    def _pick_host(self, timeout=6):
        if time.time() - self._host_checked < 300:
            return self.host
        for h in HOSTS:
            try:
                r = requests.get(h + '/dianshiju', headers={"User-Agent": WEB_UA},
                                 timeout=timeout, verify=False)
                if r.status_code == 200 and 'emlog' in r.text.lower():
                    self.host = h
                    self._host_checked = time.time()
                    return h
            except Exception:
                continue
        self._host_checked = time.time()
        return self.host

    def _get(self, url, timeout=12):
        try:
            r = requests.get(url, headers={"User-Agent": WEB_UA,
                                           "Referer": self.host + '/'},
                             timeout=timeout, verify=False)
            r.encoding = 'utf-8'
            if r.status_code == 200:
                return r.text
        except Exception:
            pass
        return ''

    # ---------------- 分类
    def homeContent(self, filter):
        classes = [{"type_id": str(i), "type_name": n} for i, (n, p) in enumerate(CATS)]
        return {"class": classes}

    def homeVideoContent(self):
        html = self._get(self._pick_host() + '/')
        return {"list": parse_cards(html) if html else []}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        try:
            idx = int(tid)
        except Exception:
            idx = 0
        if idx < 0 or idx >= len(CATS):
            idx = 0
        name, path = CATS[idx]
        base = self._pick_host()
        url = base + path
        if pg > 1:
            url = base + path.rstrip('/') + '/page/%d' % pg
        html = self._get(url)
        vods = parse_cards(html) if html else []
        pc = parse_pagecount(html, path) if html else 0
        if pc <= 0:
            pc = pg + 1 if vods else pg
        return {"list": vods, "page": pg, "pagecount": pc, "limit": 20, "total": pc * 20}

    def searchContent(self, key, quick, pg="1"):
        pg = int(pg or 1)
        base = self._pick_host()
        url = base + '/?keyword=' + quote(key or '')
        if pg > 1:
            url += '&page=%d' % pg
        html = self._get(url)
        return {"list": parse_cards(html) if html else []}

    # ---------------- 详情
    def detailContent(self, array):
        if not array:
            return {"list": []}
        vid = str(array[0]).strip()
        m = re.search(r'(\d{2,7})', vid)
        vid = m.group(1) if m else vid
        base = self._pick_host()
        html = self._get(base + '/' + vid, timeout=15)
        if not html:
            return {"list": []}

        title = ''
        tm = re.search(r'<title>(.*?)</title>', html, re.S)
        if tm:
            title = _strip(tm.group(1))
            title = re.sub(r'\s*-\s*4K原盘免费下载\s*$', '', title)
        if not title:
            h1 = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
            if h1:
                title = _strip(re.sub(r'<[^>]+>', '', h1.group(1)))

        pic = ''
        pm = re.search(r'<img[^>]+src="(https://p3-luna[^"]+)"[^>]*alt="([^"]*\(\d{4}\)[^"]*)"', html)
        if pm:
            pic = _fix_pic(pm.group(1))
        else:
            pm2 = re.search(r'<img[^>]+src="(https://p3-luna[^"]+)"[^>]*alt="([^"]*)"', html)
            if pm2:
                pic = _fix_pic(pm2.group(1))

        year = ''
        ym = re.search(r'时间：\s*</span>?\s*(\d{4})', html) or re.search(r'时间：\s*(\d{4})', html)
        if ym:
            year = ym.group(1)
        if not year:
            ym2 = re.search(r'\((\d{4})\)', title)
            if ym2:
                year = ym2.group(1)

        info = {}
        for k in ('类型', '国家', '地区', '导演', '主演', '语言', '时间', '片长', '别名', '评分'):
            km = re.search(k + r'：\s*(?:<[^>]+>\s*)*([^<\n]{1,60})', html)
            if km:
                info[k] = _strip(km.group(1))
        area = info.get('国家') or info.get('地区') or ''
        typ = info.get('类型') or ''

        content = ''
        cm = re.search(r'剧情简介[\s\S]{0,80}?<p[^>]*>(.*?)</p>', html, re.S)
        if not cm:
            cm = re.search(r'剧情简介[\s\S]{0,80}?>([^<]{10,400})<', html)
        if cm:
            content = _strip(re.sub(r'<[^>]+>', '', cm.group(1)))
        if not content:
            om = re.search(r'<meta name="description" content="([^"]*)"', html)
            if om:
                content = _strip(om.group(1))

        shares = []
        for s in re.findall(r'pan\.quark\.cn/s/([0-9a-zA-Z]+)', html):
            if s not in shares:
                shares.append(s)
            if len(shares) >= 6:
                break

        lines = []           # [(from, [(ep name, url)])]
        budget = time.time() + 20
        if shares:
            if len(shares) == 1:
                results = [(shares[0], self.quark.list_videos(shares[0], budget=budget))]
            else:
                with ThreadPoolExecutor(max_workers=min(4, len(shares))) as ex:
                    results = list(ex.map(lambda s: (s, self.quark.list_videos(s, budget=budget)), shares))
            for share_id, files in results:
                if not files:
                    continue
                built = self._build_lines(share_id, files, title)
                lines.extend(built)
        if not lines:
            # 兜底：站点自营采集线（m3u8）
            fb = self._site_fallback(title, html)
            lines.extend(fb)

        if not lines:
            lines = [("提示", [("暂无可用线路", "none")])]

        froms = "$$$".join(f for f, _ in lines)
        urls = "$$$".join("#".join("%s$%s" % (n, u) for n, u in eps) for _, eps in lines)

        remarks = ''
        good = [e for f, e in lines if e and e[0][1] != 'none']
        if good:
            max_eps = max(len(e) for e in good)
            remarks = "%d集" % max_eps if max_eps > 1 else "单片"
            if len(good) > 1:
                remarks += " · %d线" % len(good)

        vod = {
            "vod_id": vid,
            "vod_name": title or ("Pomo " + vid),
            "vod_pic": pic,
            "vod_year": year,
            "vod_area": area,
            "vod_type": typ,
            "vod_remarks": remarks,
            "vod_content": content or (title or ''),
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

        # 多集：按真实集号
        if len(eps_map) >= 2:
            # 同一集存在多画质版本 → 按画质分线（画质可能写在目录名里）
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

        # 单集/多版本：每个文件一条线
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
            if len(ep) <= 42:
                pass
            else:
                ep = ep[:40] + '…'
            rows = [((ep or '播放') + ((' · ' + size) if size else ''), url_of(f))]
            out.append((label, rows))
        return out

    def _site_fallback(self, title, html):
        """站点自营采集线：auto_search → auto_detail，取 m3u8"""
        wd = re.sub(r'[（(].*?[)）]', '', title or '').strip()
        wd = re.sub(r'\[.*?\]', '', wd).strip()
        if not wd:
            return []
        base = self._pick_host()
        api = base + '/content/plugins/plyr_player/api.php'
        try:
            r = requests.get(api, params={'type': 'auto_search', 'wd': wd},
                             headers={'User-Agent': WEB_UA, 'Referer': base + '/'},
                             timeout=15, verify=False)
            data = (r.json() or {}).get('data') or {}
        except Exception:
            return []
        if not isinstance(data, dict) or not data:
            return []
        cands = []
        for site, items in data.items():
            for it in (items or [])[:4]:
                nm = _strip(it.get('name'))
                if not nm:
                    continue
                score = 0
                if nm == wd:
                    score = 3
                elif wd and wd in nm:
                    score = 2
                elif nm and nm in wd:
                    score = 1
                if score:
                    cands.append((score, site, it))
        cands.sort(key=lambda x: -x[0])
        out = []
        for score, site, it in cands[:3]:
            try:
                r = requests.get(api, params={'type': 'auto_detail', 'site': site, 'id': it.get('id')},
                                 headers={'User-Agent': WEB_UA, 'Referer': base + '/'},
                                 timeout=15, verify=False)
                routes = ((r.json() or {}).get('data') or {}).get('routes') or []
            except Exception:
                continue
            for ri, route in enumerate(routes[:2]):
                eps = route.get('episodes') or []
                rows = []
                for e in eps:
                    u = e.get('url') or ''
                    if '.m3u8' not in u:
                        continue
                    rows.append((e.get('name') or ('第%d集' % (len(rows) + 1)), u))
                if rows:
                    out.append(("勤播·%s%s" % (site, '' if ri == 0 else str(ri + 1)), rows))
        return out

    # ---------------- 播放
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
            info = {}
            hit = self._find_file(self._play_files(share_id), folder, name)
            if hit:
                try:
                    info = self.quark.download_info(share_id, hit.get('fid', ''), hit.get('token', ''))
                except Exception:
                    info = {}
            if not info.get('url'):
                # 同一 stoken 会话内重走一次，拿新的 fid/token（fid 只在同一 stoken 下稳定）
                try:
                    st = self.quark.share_token(share_id)
                    fresh = []
                    if st:
                        self.quark._walk(share_id, st, '0', fresh, 0)
                        _cache_put('qk_' + share_id, fresh)
                    hit2 = self._find_file(fresh, folder, name) or hit
                    if hit2:
                        info = self.quark.download_info(share_id, hit2.get('fid', ''), hit2.get('token', ''))
                except Exception:
                    info = info or {}
            if not info.get('url'):
                try:
                    fresh = self.quark.list_videos(share_id, refresh=True)
                    hit3 = self._find_file(fresh, folder, name) or hit
                    if hit3:
                        info = self.quark.download_info(share_id, hit3.get('fid', ''), hit3.get('token', ''), refresh=True)
                except Exception:
                    info = info or {}
            url = info.get('url') or ''
            if url:
                return {"parse": 0, "url": url,
                        "header": info.get('headers') or {"User-Agent": GUEST_UA},
                        "playUrl": "", "jx": 0}
            return {"parse": 0, "url": "", "header": headers, "playUrl": "", "jx": 0}
        if pid.startswith('http'):
            h = {"User-Agent": WEB_UA, "Referer": self.host + '/'}
            return {"parse": 0, "url": pid, "header": h, "playUrl": "", "jx": 0}
        return {"parse": 0, "url": pid, "header": headers, "playUrl": "", "jx": 0}
