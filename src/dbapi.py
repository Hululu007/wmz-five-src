# -*- coding: utf-8 -*-
# 豆瓣官方 · TVBox/小蜜蜂 独立源
# 只走豆瓣官方公开接口：subject_suggest 搜索、search_subjects 热门/分类、subject_abstract 详情
import json
import re
import time
import urllib.parse

try:
    import requests
except Exception:
    requests = None

try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
    pass

UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
HDR = {"User-Agent": UA, "Referer": "https://m.douban.com/", "Accept": "application/json, text/plain, */*"}

TAGS = [
    ("movie_hot", "电影·热门", "movie", "热门", "recommend"),
    ("tv_hot", "剧集·热门", "tv", "热门", "recommend"),
    ("movie_new", "电影·最新", "movie", "最新", "recommend"),
    ("movie_score", "电影·高分", "movie", "评分", "recommend"),
    ("tv_usa", "美剧·热门", "tv", "美剧", "recommend"),
    ("tv_kr", "韩剧·热门", "tv", "韩剧", "recommend"),
    ("tv_hk", "港剧·热门", "tv", "港剧", "recommend"),
    ("tv_jp", "日剧·高分", "tv", "日剧", "rank"),
    ("tv_cn", "国产剧·高分", "tv", "国产剧", "rank"),
    ("show_hot", "综艺·热门", "tv", "综艺", "recommend"),
]


def _req(url, timeout=8):
    if requests is None:
        import requests as _r
        globals()['requests'] = _r
    r = requests.get(url, headers=HDR, timeout=timeout, verify=False)
    if r.status_code != 200:
        raise Exception("http %s" % r.status_code)
    return r


def _plain(s):
    s = re.sub(r"<[^>]+>", "", str(s or ""))
    return s.replace("&nbsp;", " ").strip()


class Spider(object):
    def getName(self):
        return "豆瓣官方"

    def init(self, extend=""):
        self._cache = {}

    def destroy(self):
        self._cache = {}

    # ---------------- 首页 ----------------
    def homeContent(self, filter):
        classes = [{"type_id": t[0], "type_name": t[1]} for t in TAGS]
        lst = []
        for t in TAGS[:4]:
            try:
                lst.extend(self._subjects(t[2], t[3], 0, 12, t[4]))
            except Exception:
                pass
        return {"class": classes, "list": lst}

    def homeVideoContent(self):
        try:
            return {"list": self._subjects("tv", "热门", 0, 12)}
        except Exception:
            return {"list": []}

    # ---------------- 分类 ----------------
    def categoryContent(self, tid, pg, filter, extend):
        info = None
        for t in TAGS:
            if t[0] == tid:
                info = t
                break
        if not info:
            info = ("movie_hot", "电影·热门", "movie", "热门", "recommend")
        pg = int(pg or 1)
        lst = self._subjects(info[2], info[3], (pg - 1) * 20, 20, info[4])
        return {"list": lst, "page": pg, "pagecount": 9999, "limit": 20, "total": 9999}

    def _subjects(self, typ, tag, start, limit, sort="recommend"):
        u = ("https://movie.douban.com/j/search_subjects?type=%s&tag=%s&sort=%s&page_limit=%d&page_start=%d"
             % (typ, urllib.parse.quote(tag), sort, limit, start))
        d = _req(u).json()
        out = []
        for it in d.get("subjects") or []:
            out.append({
                "vod_id": str(it.get("id")),
                "vod_name": str(it.get("title")),
                "vod_pic": str(it.get("cover") or ""),
                "vod_remarks": ("%s分 " % it.get("rate")) if it.get("rate") else str(it.get("episodes_info") or ""),
            })
        return out

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg="1"):
        k = str(key or "").strip()
        if not k:
            return {"list": []}
        u = "https://movie.douban.com/j/subject_suggest?q=" + urllib.parse.quote(k)
        try:
            d = _req(u, timeout=6).json()
        except Exception:
            return {"list": []}
        if not isinstance(d, list):
            return {"list": []}
        out = []
        for it in d[:24]:
            out.append({
                "vod_id": str(it.get("id")),
                "vod_name": str(it.get("title")),
                "vod_pic": str(it.get("img") or ""),
                "vod_remarks": ("%s年 %s集" % (it.get("year"), it.get("episode"))) if it.get("year") else "",
            })
        # 补评分（只补前 12 条，线程池 + 短超时，避免拖慢搜索）
        try:
            from concurrent.futures import ThreadPoolExecutor
            def rate(v):
                try:
                    a = self._abstract(v["vod_id"])
                    r = a.get("rate") or ""
                    if r:
                        v["vod_remarks"] = ("%s分 " % r) + (v.get("vod_remarks") or "")
                except Exception:
                    pass
                return v
            with ThreadPoolExecutor(max_workers=8) as ex:
                out[:12] = list(ex.map(rate, out[:12]))
        except Exception:
            pass
        return {"list": out, "page": pg}

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
        vid = vid.split("#")[0].split("|")[0]
        a = self._abstract(vid)
        if not a:
            return {"list": []}
        actors = "、".join(a.get("actors") or [])
        directors = "、".join(a.get("directors") or [])
        types = "、".join(a.get("types") or [])
        content = "\n".join([x for x in [
            "豆瓣评分：%s" % (a.get("rate") or "暂无"),
            "导演：%s" % directors if directors else "",
            "主演：%s" % actors if actors else "",
            "类型：%s" % types if types else "",
            "地区：%s" % (a.get("region") or ""),
            "片长：%s" % (a.get("duration") or ""),
            "年份：%s" % (a.get("release_year") or ""),
            "",
            _plain(a.get("short_comment") or ""),
        ] if x])
        vod = {
            "vod_id": vid,
            "vod_name": str(a.get("title") or "").replace("\u200e", ""),
            "vod_pic": "",
            "vod_year": str(a.get("release_year") or ""),
            "vod_area": str(a.get("region") or ""),
            "vod_actor": actors,
            "vod_director": directors,
            "vod_content": content,
            "vod_remarks": ("%s分" % a.get("rate")) if a.get("rate") else "",
            "vod_play_from": "",
            "vod_play_url": "",
        }
        return {"list": [vod]}

    def _abstract(self, vid):
        ck = "a:%s" % vid
        hit = self._cache.get(ck)
        if hit and time.time() - hit[0] < 1800:
            return hit[1]
        try:
            d = _req("https://movie.douban.com/j/subject_abstract?subject_id=%s" % vid, timeout=6).json()
            s = d.get("subject") or {}
        except Exception:
            s = {}
        self._cache[ck] = (time.time(), s)
        return s

    # ---------------- 播放 ----------------
    def playerContent(self, flag, pid, vipFlags):
        # 豆瓣本身不提供播放地址，这里给出豆瓣条目页，壳内通常提示无法播放
        return {"parse": 0, "playUrl": "", "url": "https://movie.douban.com/subject/%s/" % str(pid).split("#")[0], "header": ""}
