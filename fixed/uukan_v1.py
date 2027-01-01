# coding=utf-8
# !/usr/bin/python
# UU看书（阅读源） —— 静态 HTML 书源 https://www.uukan.org
# 线路类型：novel:// 正文直传，供阅读壳直接阅读

import sys
import re
import json
import time
import html as htmlmod
import requests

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
        return "UU看书"

    def init(self, extend=""):
        self.host = "https://www.uukan.org"
        self.cache = {}
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        # 17 个分类：type_id 就是站内分类页的哈希
        self.cats = [
            ("仙侠", "1VFsPoIVRJXnEcEGknQVQ2"), ("都市", "2bD14zoJ5n5YWC79VN8jh8"),
            ("历史", "7eiUerXvqeoCdxVif52um"), ("科幻", "7Xby7wh876h3OAhmgyKZ5l"),
            ("军事", "5jQFwniy0ePOv6DBahKY6P"), ("言情", "P8uKOtwN1c01SfLxrs6Ll"),
            ("轻小说", "1hYULp6SulAZsZTocTgoTS"), ("悬疑", "4ZIqhbFqr32QQNJNDSpO5x"),
            ("奇幻", "1H7unJWOM0QO1o42hTlCyh"), ("游戏", "4tOTEk1VrhzatBAv1uNyyi"),
            ("诸天无限", "3L3Pimr4tThRWMyxdRoQlP"), ("武侠", "61Zip3gWvdKW6DruzfMmgM"),
            ("重生", "1AkF9vmX7E5lpf2FUyxDzJ"), ("体育", "1PmWSRSMnPZv63sO8Lp3xR"),
            ("现实", "2F4irggUl2IuJ75CIdnyEa"), ("穿越", "1ymCyAWjczVtChji5DJwhv"),
            ("未删减", "3RJ1QnczDOsEL8sfB3M6GQ"),
        ]

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        pass

    # ================= 基础 =================
    def _html(self, path, timeout=12):
        if path.startswith('http'):
            url = path
        else:
            url = self.host + path
        try:
            r = requests.get(url, headers=self.headers, timeout=timeout, verify=False)
            if r.status_code != 200 or not r.content:
                return ""
            return r.content.decode('utf-8', 'ignore')
        except Exception:
            return ""

    @staticmethod
    def _txt(s):
        if not s:
            return ""
        s = re.sub(r'<br\s*/?>', '\n', str(s), flags=re.I)
        s = re.sub(r'<[^>]+>', '', s)
        s = htmlmod.unescape(s)
        s = s.replace('\u3000', ' ').replace('\xa0', ' ')
        return s.strip()

    # ================= 列表解析 =================
    def _parse_list(self, h):
        out = []
        if not h:
            return out
        pat = re.compile(r'<h2 class="bookname">\s*<a href="/book/([A-Za-z0-9]+)\.html"[^>]*>(.*?)</a>(.*?)(?=<h2 class="bookname">|</div>\s*</div>\s*</div>)', re.S)
        for m in pat.finditer(h):
            bid, name, rest = m.group(1), self._txt(m.group(2)), m.group(3)
            if not name:
                continue
            author = ""
            ma = re.search(r'作者：\s*([^<]*)', rest)
            if ma:
                author = self._txt(ma.group(1))
            words = ""
            mw = re.search(r'字数：\s*([^<]*)', rest)
            if mw:
                words = self._txt(mw.group(1))
            last = ""
            ml = re.search(r'更新到：</span>\s*<a[^>]*>(.*?)</a>', rest, re.S)
            if ml:
                last = self._txt(ml.group(1))
            rem = author or ""
            if words:
                rem = (rem + "·" + words) if rem else words
            out.append({
                "vod_id": bid,
                "vod_name": name,
                "vod_pic": "",
                "vod_remarks": rem,
                "vod_tag": last,
            })
        # 去重（同书可能重复出现）
        seen, res = set(), []
        for it in out:
            if it["vod_id"] in seen:
                continue
            seen.add(it["vod_id"])
            res.append(it)
        return res

    # ================= 首页 =================
    def homeContent(self, filter):
        return {'class': [{"type_name": n, "type_id": i} for n, i in self.cats], 'filters': {}}

    def _parse_home(self, h):
        out = []
        for blk in re.split(r'<div class="item">', h)[1:]:
            m = re.search(r'<a href="/book/([A-Za-z0-9]+)\.html">\s*<img src="([^"]+)" alt="([^"]*)"', blk, re.S)
            if not m:
                continue
            bid, pic, name = m.group(1), m.group(2), self._txt(m.group(3))
            if not name:
                continue
            au = re.search(r'aria-label="搜索作者:([^"]*)"', blk)
            intro = ""
            md = re.search(r'<dd>(.*?)</dd>', blk, re.S)
            if md:
                intro = self._txt(md.group(1))[:120]
            out.append({
                "vod_id": bid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": self._txt(au.group(1)).replace('的作品', '') if au else "",
                "vod_content": intro,
            })
        return out

    def homeVideoContent(self):
        h = self._html("/")
        lst = self._parse_home(h)
        if not lst:
            lst = self._parse_list(h)
        return {'list': lst[:40]}

    # ================= 分类 =================
    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        if pg <= 1:
            path = "/library/%s.html" % tid
        else:
            path = "/library/%s/%d.html" % (tid, pg)
        h = self._html(path)
        lst = self._parse_list(h)
        nxt = ("/library/%s/%d.html" % (tid, pg + 1)) in h
        return {'list': lst, 'page': pg, 'pagecount': pg + 1 if nxt else pg,
                'limit': len(lst), 'total': len(lst)}

    # ================= 详情 =================
    def detailContent(self, ids):
        bid = str(ids[0])
        vod = {"vod_id": bid, "vod_name": "加载中", "vod_play_from": "UU看书",
               "vod_play_url": "", "vod_pic": "", "vod_content": ""}
        h = self._html("/book/%s.html" % bid)
        if not h:
            vod["vod_content"] = "书籍页打开失败，请重试。"
            return {"list": [vod]}

        m = re.search(r'<h1 class="booktitle">(.*?)</h1>', h, re.S)
        if m:
            vod["vod_name"] = self._txt(m.group(1))
        m = re.search(r'<div class="bookcover[^"]*">\s*<img[^>]+src="([^"]+)"', h, re.S)
        if m:
            vod["vod_pic"] = m.group(1)
        tags = re.search(r'<p class="booktag">(.*?)</p>', h, re.S)
        if tags:
            seg = tags.group(1)
            spans = [self._txt(x) for x in re.findall(r'<span[^>]*>(.*?)</span>', seg, re.S)]
            al = [self._txt(x) for x in re.findall(r'<a[^>]*>(.*?)</a>', seg, re.S)]
            if al:
                vod["vod_actor"] = al[0]
            if len(al) > 1:
                vod["type_name"] = al[1]
            state = ""
            for s in spans:
                if s and ('连载' in s or '完结' in s):
                    state = s
            rem = state
            if spans:
                w = [s for s in spans if s.endswith('字')]
                if w:
                    rem = (state + '·' + w[0]) if state else w[0]
            if rem:
                vod["vod_remarks"] = rem
        intro = re.search(r'<p class="bookintro">(.*?)</p>', h, re.S)
        if intro:
            vod["vod_content"] = self._txt(intro.group(1))[:800] or "暂无简介"
        else:
            vod["vod_content"] = "暂无简介"
        mt = re.search(r'更新时间：\s*([\d\-: ]+)', h)
        if mt:
            vod["vod_year"] = mt.group(1).strip()[:4]

        # ---------- 目录（第一页解析总页数，其余并发） ----------
        cpat = re.compile(r'href="/chapter/%s/([A-Za-z0-9]+)\.html"[^>]*>\s*([^<]{1,80})\s*<'
                          % re.escape(bid))

        def pick(dh):
            got = []
            for cid, cname in cpat.findall(dh or ''):
                if cid.isdigit():      # 排除分页链接 /chapter/<bid>/2.html
                    continue
                nm = self._txt(cname)
                if nm and nm not in ('上一页', '下一页', '首页', '末页'):
                    got.append((cid, nm))
            return got

        dh1 = self._html("/chapter/%s.html" % bid)
        pages = {1: pick(dh1)}
        maxp = 1
        for n in re.findall(r'/chapter/%s/(\d+)\.html' % re.escape(bid), dh1 or ''):
            try:
                maxp = max(maxp, int(n))
            except Exception:
                pass
        maxp = min(maxp, 40)
        if maxp > 1:
            from concurrent.futures import ThreadPoolExecutor
            def grab(n):
                return n, pick(self._html("/chapter/%s/%d.html" % (bid, n)))
            with ThreadPoolExecutor(max_workers=4) as ex:
                for n, got in ex.map(grab, range(2, maxp + 1)):
                    pages[n] = got
        chapters = []
        for n in sorted(pages):
            chapters.extend(pages[n])

        # 去重（目录分页交界处会重复）
        seen, eps = set(), []
        for cid, nm in chapters:
            if cid in seen:
                continue
            seen.add(cid)
            safe = nm.replace('$', '＄').replace('#', '＃').replace('@@', '-')
            eps.append("%s$%s@@%s@@%s" % (safe, bid, cid, safe))
        vod["vod_play_url"] = "#".join(eps)
        return {"list": [vod]}

    # ================= 搜索 =================
    def searchContent(self, key, quick, pg="1"):
        import urllib.parse
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        q = urllib.parse.quote(str(key))
        if pg <= 1:
            path = "/search/%s.html" % q
        else:
            path = "/search/%s/%d.html" % (q, pg)
        h = self._html(path)
        lst = self._parse_list(h)
        nxt = ("/search/%s/%d.html" % (q, pg + 1)) in h
        return {'list': lst, 'page': pg, 'pagecount': pg + 1 if nxt else pg}

    # ================= 正文 =================
    def _clean_body(self, raw):
        paras = re.findall(r'<p[^>]*>(.*?)</p>', raw, re.S)
        if not paras:
            paras = [raw]
        lines = []
        for p in paras:
            t = self._txt(p)
            if not t:
                continue
            low = t.lower()
            if ('uukan' in low or 'uu看书' in low or '请收藏' in low) and len(t) < 80:
                continue
            lines.append(t)
        return "\n".join(lines).strip()

    def playerContent(self, flag, id, vipFlags):
        try:
            parts = str(id).split("@@")
            bid, cid = parts[0], parts[1]
            title = parts[2] if len(parts) > 2 else ""
            key = "CH:%s:%s" % (bid, cid)
            payload = self.cache.get(key)
            if not payload:
                h = self._html("/chapter/%s/%s.html" % (bid, cid), timeout=15)
                body = ""
                m = re.search(r'id="content"[^>]*>(.*?)</div>', h, re.S)
                if m:
                    body = self._clean_body(m.group(1))
                if not body:
                    # 兜底：整页找最长的连续 <p> 段
                    body = self._clean_body(h)
                if body:
                    tn = title
                    if not tn:
                        mt = re.search(r'<h1[^>]*>(.*?)</h1>', h, re.S)
                        tn = self._txt(mt.group(1)) if mt else "章节正文"
                    payload = {'title': tn, 'content': body}
                    self.cache[key] = payload
            if payload:
                return {"parse": 0, "playUrl": "",
                        "url": "novel://" + json.dumps(payload, ensure_ascii=False), "header": ""}
            payload = {'title': title or "章节正文",
                       'content': "本章正文没取到，退出去重新进目录再试一次。"}
            return {"parse": 0, "playUrl": "",
                    "url": "novel://" + json.dumps(payload, ensure_ascii=False), "header": ""}
        except Exception as e:
            payload = {'title': "错误", 'content': "加载异常：%s" % str(e)}
            return {"parse": 0, "playUrl": "",
                    "url": "novel://" + json.dumps(payload, ensure_ascii=False), "header": ""}

    def localProxy(self, params):
        pass
