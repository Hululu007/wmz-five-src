# coding=utf-8
# !/usr/bin/python
# 番茄小说（阅读源） —— 数据来自 https://www.bqdo.cc 书库接口
# 线路类型：novel:// 正文直传，供「阅读」壳内阅读

import sys
import re
import json
import time
import hashlib
import base64
import urllib.parse
import requests

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except Exception:
    try:
        from base.spider import BaseSpider
    except Exception:
        class BaseSpider:
            pass


class Spider(BaseSpider):
    def getName(self):
        return "番茄小说"

    def init(self, extend=""):
        # 同一套书库的多入口域名，主域名异常时自动轮换
        self.hosts = ["https://apibi.cc", "https://m.bqg727.cc", "https://www.bqg825.cc"]
        self.cache = {}
        self._last_err = ""
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36",
            "Referer": "https://m.bqg727.cc/",
            "Origin": "https://m.bqg727.cc",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
        }
        pass

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        pass

    # ================= 加密参数 =================
    def _token(self, obj):
        code = hashlib.md5(b'book@token.html').hexdigest()
        iv, key = code[:16].encode(), code[16:].encode()
        data = json.dumps(obj, separators=(',', ':'), ensure_ascii=False).encode()
        ct = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(data, 16))
        return urllib.parse.quote(base64.b64encode(ct).decode(), safe='')

    def _get(self, path, obj=None, params=None, timeout=12, tries=1, need=None):
        tail = ""
        if obj is not None:
            tail = "?token=" + self._token(obj)
        elif params:
            tail = "?" + urllib.parse.urlencode(params)
        self._last_err = ""
        for host in self.hosts:
            for _ in range(tries):
                try:
                    r = requests.get(host + "/api/" + path + tail, headers=self.headers,
                                     timeout=timeout, verify=False)
                    if r.status_code == 200 and r.content:
                        try:
                            jj = json.loads(r.content.decode('utf-8', 'ignore'))
                            if need and not (jj.get(need) or '').strip():
                                self._last_err = "empty-%s" % need
                                continue
                            return jj
                        except Exception:
                            self._last_err = "json-parse"
                    else:
                        self._last_err = "http-%d" % r.status_code
                except Exception as e:
                    self._last_err = type(e).__name__
                time.sleep(0.2)
        return None

    # ================= 工具 =================
    @staticmethod
    def _clean_intro(s, limit=220):
        if not s:
            return ""
        s = re.sub(r'<[^>]+>', '', str(s))
        s = re.sub(r'\s+', ' ', s).strip()
        return s[:limit]

    @staticmethod
    def _clean_text(t):
        """正文清洗：去掉盗版站广告行与分隔符"""
        if not t:
            return ""
        t = t.replace('\r\n', '\n').replace('\r', '\n')
        ads = ('请收藏', '笔趣阁', 'bqg', 'bqdo', 'apibi', '手机版', '最新网址', '发布页',
               '免费阅读', '本站', '广告', '关注公众号', '加入书签', 'www.', 'http')
        lines = []
        for ln in t.split('\n'):
            s = ln.strip()
            if not s:
                lines.append('')
                continue
            low = s.lower()
            if len(s) <= 60 and any(k.lower() in low for k in ads):
                continue
            s = re.sub(r'https?://\S+', '', s)
            lines.append(s)
        out = '\n'.join(lines)
        out = re.sub(r'\n{3,}', '\n\n', out)
        return out.strip()

    def _pic(self, bid):
        """封面：bqdo 站图书封面，路径规则 /bookimg/{id//1000}/{id}.jpg"""
        try:
            n = int(bid)
        except Exception:
            return ""
        if n <= 0:
            return ""
        return "https://www.bqdo.cc/bookimg/%d/%d.jpg" % (n // 1000, n)

    def _item(self, b):
        bid = b.get('id')
        name = b.get('title') or ''
        author = str(b.get('author') or '').strip()
        last = str(b.get('lastchapter') or '')
        last = re.sub(r'\s+', ' ', last).strip()
        full = str(b.get('full') or '').strip()
        # 列表备注只用作者（分类接口的 lastchapter 字段脏），详情页再用连载/最新章节
        rem = author or full
        return {
            "vod_id": str(bid),
            "vod_name": name,
            "vod_pic": self._pic(bid),
            "vod_remarks": rem,
        }

    # ================= 首页 =================
    def homeContent(self, filter):
        cats = [
            ("玄幻", "xuanhuan"), ("武侠", "wuxia"), ("都市", "dushi"),
            ("历史", "lishi"), ("网游", "wangyou"), ("科幻", "kehuan"),
            ("女生", "mm"), ("排行榜", "top"),
        ]
        return {'class': [{"type_name": n, "type_id": i} for n, i in cats], 'filters': {}}

    def homeVideoContent(self):
        j = self._get("index", params={"sort": "hotlist"}) or {}
        seen, out = set(), []
        for key in ("hotlist", "toplist", "sort1", "sort2", "sort3", "sort4", "sort5", "sort6",
                    "uplist", "addlist"):
            for b in (j.get(key) or []):
                bid = str(b.get('id') or '')
                if not bid or bid in seen:
                    continue
                seen.add(bid)
                it = self._item(b)
                if key == "uplist" and b.get('uptime'):
                    it["vod_remarks"] = "更新·" + str(b['uptime'])
                out.append(it)
        return {'list': out[:40]}

    # ================= 分类 =================
    def categoryContent(self, tid, pg, filter, extend):
        j = self._get("sort", params={"sort": tid}) or {}
        arr = j.get('data') or []
        vlist = [self._item(b) for b in arr]
        return {'list': vlist, 'page': 1, 'pagecount': 1, 'limit': len(vlist), 'total': len(vlist)}

    # ================= 详情 =================
    def detailContent(self, ids):
        bid = str(ids[0])
        vod = {"vod_id": bid, "vod_name": "加载中", "vod_play_from": "番茄小说",
               "vod_play_url": "", "vod_content": ""}
        info = self._get("book", {"id": int(bid) if bid.isdigit() else bid}) or {}
        jl = self._get("booklist", {"id": int(bid) if bid.isdigit() else bid}) or {}
        chapters = jl.get('list') or []

        name = info.get('title') or ''
        if not name and chapters:
            name = chapters[0]
        vod["vod_name"] = name or ("书籍" + bid)
        vod["vod_pic"] = self._pic(bid)
        vod["vod_actor"] = info.get('author') or ''
        vod["type_name"] = info.get('sortname') or ''
        vod["vod_content"] = self._clean_intro(info.get('intro')) or "暂无简介"
        full = info.get('full') or ''
        last = info.get('lastchapter') or ''
        vod["vod_remarks"] = (full + ('·' + last if last else '')) if full else (last or '')
        if info.get('lastupdate'):
            vod["vod_year"] = str(info['lastupdate'])[:4]

        eps = []
        for i, cn in enumerate(chapters, start=1):
            title = str(cn).strip() or ("第%d章" % i)
            title = title.replace('$', '＄').replace('#', '＃').replace('@@', '-')
            eps.append("%s$%s@@%d@@%s" % (title, bid, i, title))
        vod["vod_play_url"] = "#".join(eps)
        return {"list": [vod]}

    # ================= 搜索 =================
    def searchContent(self, key, quick, pg="1"):
        j = self._get("search", params={"q": key}) or {}
        arr = j.get('data') or []
        return {'list': [self._item(b) for b in arr], 'page': 1}

    # ================= 播放（正文） =================
    def playerContent(self, flag, id, vipFlags):
        try:
            parts = str(id).split("@@")
            bid = int(parts[0]) if str(parts[0]).isdigit() else parts[0]
            cid = int(parts[1])
            title = parts[2] if len(parts) > 2 else ""
            key = "CH:%s:%s" % (bid, cid)
            payload = self.cache.get(key)
            if not payload:
                j = self._get("chapter", {"id": bid, "chapterid": cid}, timeout=20, tries=1, need="txt") or {}
                txt = self._clean_text(j.get('txt') or j.get('content') or '')
                if txt:
                    tn = str(j.get('chaptername') or '').strip() or str(title or '').strip() or ("第%d章" % cid)
                    payload = {'title': tn, 'content': txt}
                    self.cache[key] = payload
            if payload:
                return {"parse": 0, "playUrl": "",
                        "url": "novel://" + json.dumps(payload, ensure_ascii=False), "header": ""}
            if not title:
                title = "第%d章" % cid
            txt = "正文接口返回空（%s），请退出去重进目录再试。" % (self._last_err or "无响应")
            payload = {'title': title, 'content': txt}
            return {"parse": 0, "playUrl": "", "url": "novel://" + json.dumps(payload, ensure_ascii=False),
                    "header": ""}
        except Exception as e:
            payload = {'title': "错误", 'content': "加载异常：%s" % str(e)}
            return {"parse": 0, "playUrl": "", "url": "novel://" + json.dumps(payload, ensure_ascii=False),
                    "header": ""}

    def localProxy(self, params):
        pass
