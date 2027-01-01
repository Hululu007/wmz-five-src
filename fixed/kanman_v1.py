# -*- coding: utf-8 -*-
import sys
import re
import json
import time
import urllib.request
import urllib.parse
import gzip
import io

sys.path.append('..')
from base.spider import Spider


class Spider(Spider):
    """看漫画(kanman) 漫画源 - 皮卡丘标准格式"""

    host = "https://m.kanman.com"

    # 站点真实分类（/sort/<slug>.html）
    CATS = [
        ("", "全部"), ("rexue", "热血"), ("xuanhuan", "玄幻"), ("gufeng", "古风"),
        ("lianai", "恋爱"), ("dushi", "都市"), ("mangai", "漫改"), ("chuanyue", "穿越"),
        ("xiuzhen", "修真"), ("wuxia", "武侠"), ("kehuan", "科幻"), ("xuanyi", "悬疑"),
        ("kongbu", "恐怖"), ("gaoxiao", "搞笑"), ("maoxian", "冒险"), ("tuili", "推理"),
        ("jizhan", "激战"), ("dongzuo", "动作"), ("zhanzhen", "战争"), ("shenmo", "神魔"),
        ("renzhe", "忍者"), ("youxi", "游戏"), ("jingji", "竞技"), ("yundong", "运动"),
        ("bazong", "霸总"), ("yujie", "御姐"), ("luoli", "萝莉"), ("chongwu", "宠物"),
        ("xixue", "吸血"), ("baozou", "暴走"), ("heibai", "黑白"), ("quancai", "全彩"),
        ("shenghuo", "生活"), ("shehui", "社会"), ("lishi", "历史"), ("mingjia", "名家"),
        ("oumei", "欧美"), ("riben", "日本"), ("gangtai", "港台"), ("dalu", "大陆"),
        ("zhenren", "真人"), ("zazhi", "杂志"), ("xiaoshuo", "小说"), ("jingpin", "精品"),
        ("lianzai", "连载中"), ("wanjie", "已完结"),
    ]

    def getName(self):
        return "看漫画"

    def init(self, extend=""):
        pass

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def getHeader(self):
        return {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36",
            "Referer": self.host + "/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }

    def fetch(self, url, method='GET', data=None, headers=None, timeout=12):
        """统一请求（仅标准库，处理 gzip）"""
        try:
            h = dict(self.getHeader())
            if headers:
                h.update(headers)
            req = urllib.request.Request(url, method=method.upper())
            for key, value in h.items():
                req.add_header(key, value)
            if method.upper() == 'POST' and data:
                if isinstance(data, dict):
                    data = urllib.parse.urlencode(data).encode('utf-8')
                req.data = data
            with urllib.request.urlopen(req, timeout=timeout) as response:
                content = response.read()
                if 'gzip' in (response.info().get('Content-Encoding') or '').lower():
                    try:
                        content = gzip.decompress(content)
                    except Exception:
                        try:
                            with gzip.GzipFile(fileobj=io.BytesIO(content)) as f:
                                content = f.read()
                        except Exception:
                            pass
                return content.decode('utf-8', errors='ignore')
        except Exception as e:
            print(f"[ERROR] 请求失败: {url}, 错误: {e}")
            return None

    def api(self, path, params):
        """请求 JSON 接口"""
        url = f"{self.host}{path}?{urllib.parse.urlencode(params)}"
        html = self.fetch(url, headers={"X-Requested-With": "XMLHttpRequest"})
        if not html:
            return None
        try:
            return json.loads(html)
        except Exception:
            return None

    # ---------------- 首页 ----------------
    def homeContent(self, filter):
        classes = [{"type_id": tid or "all", "type_name": name} for tid, name in self.CATS]
        filters = {}
        if filter:
            order = [
                {"n": "人气", "v": "click"},
                {"n": "更新", "v": "update"},
                {"n": "评分", "v": "score"},
            ]
            for c in classes:
                filters[c["type_id"]] = [{"key": "orderby", "name": "排序", "value": order}]
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        return self.categoryContent("all", "1", False, None)

    # ---------------- 列表 ----------------
    def categoryContent(self, tid, pg, filter, extend):
        try:
            orderby = "click"
            if isinstance(extend, dict) and extend.get("orderby"):
                orderby = extend["orderby"]
            params = {"orderby": orderby, "page": int(pg), "size": 30}
            if tid and tid not in ("all", "", "newbook"):
                params["comic_sort"] = tid
            return self._list_result(self._getsort(params), pg)
        except Exception as e:
            print(f"[ERROR] categoryContent error: {e}")
            return {"list": []}

    def searchContent(self, key, quick, pg="1"):
        try:
            params = {"orderby": "click", "search_key": key, "page": int(pg), "size": 30}
            return self._list_result(self._getsort(params), pg)
        except Exception as e:
            print(f"[ERROR] searchContent error: {e}")
            return {"list": []}

    def _getsort(self, params):
        d = self.api("/api/getsortlist/", params)
        if not d:
            return []
        body = d.get("data") or {}
        if not isinstance(body, dict):
            return []
        arr = body.get("data") or []
        pageinfo = body.get("page") or {}
        vlist = []
        for it in arr:
            cid = str(it.get("comic_id") or "")
            if not cid:
                continue
            pic = it.get("cover_img") or ""
            if pic.startswith("http://"):
                pic = "https://" + pic[7:]
            note = (it.get("last_chapter_name") or "").strip()
            vlist.append({
                "vod_id": cid,
                "vod_name": (it.get("comic_name") or "").strip(),
                "vod_pic": pic,
                "vod_remarks": note,
            })
        self._last_total_page = pageinfo.get("total_page") or 1
        return vlist

    def _list_result(self, vlist, pg):
        total_page = getattr(self, "_last_total_page", 1) or 1
        try:
            if int(pg) >= int(total_page):
                total_page = int(pg)
        except Exception:
            total_page = 1
        return {
            "list": vlist,
            "page": int(pg),
            "pagecount": int(total_page),
            "limit": 30,
            "total": int(total_page) * 30,
        }

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        try:
            vid = str(ids[0]).strip()
            if vid.startswith("http"):
                m = re.search(r'kanman\.com/(\d+)', vid)
                vid = m.group(1) if m else vid
            html = self.fetch(f"{self.host}/{vid}/")
            if not html:
                return {"list": []}

            # 书名 / comic_id
            name = ""
            m = re.search(r'<h1[^>]*class="[^"]*comic-title[^"]*"[^>]*>(.*?)</h1>', html, re.S)
            if m:
                name = self.cleanHtml(m.group(1))
            if not name:
                m = re.search(r'<meta[^>]*property="og:novel:book_name"[^>]*content="([^"]*)"', html)
                name = m.group(1) if m else "未知漫画"

            def meta(prop):
                mm = re.search(r'<meta[^>]*property="%s"[^>]*content="([^"]*)"' % prop, html, re.S)
                return self.cleanHtml(mm.group(1)) if mm else ""

            pic = meta("og:image")
            if pic.startswith("//"):
                pic = "https:" + pic
            elif pic.startswith("http://"):
                pic = "https://" + pic[7:]
            if not pic:
                mm = re.search(r'data-src="([^"]+)"', html)
                pic = self.fixUrl(mm.group(1)) if mm else ""

            author = meta("og:novel:author")
            tags = meta("og:novel:category")
            desc = meta("og:description")
            if not desc:
                mm = re.search(r'<div[^>]*class="[^"]*comic-detail-desc[^"]*"[^>]*>(.*?)</div>', html, re.S)
                desc = self.cleanHtml(mm.group(1)) if mm else ""
            status = ""
            mm = re.search(r'comic-update-status">(.*?)</p>', html, re.S)
            if mm:
                status = self.cleanHtml(mm.group(1))
                sm = re.search(r'(已完结|连载中|即将上线|暂停更新)', status)
                status = sm.group(1) if sm else ""
            if not status:
                mm = re.search(r'og:novel:status"[^>]*content="([^"]*)"', html)
                status = self.cleanHtml(mm.group(1)) if mm else ""

            # 章节：接口拿全量（HTML 只给一页）
            chapters = self._chapters(vid)
            play_url = "#".join(chapters)

            remark = " ".join([x for x in [status, tags] if x]).strip()
            return {
                "list": [{
                    "vod_id": vid,
                    "vod_name": name,
                    "vod_pic": pic,
                    "type_name": tags,
                    "vod_year": "",
                    "vod_area": "",
                    "vod_remarks": remark,
                    "vod_actor": author,
                    "vod_director": "",
                    "vod_content": desc,
                    "vod_play_from": "看漫画",
                    "vod_play_url": play_url,
                }]
            }
        except Exception as e:
            print(f"[ERROR] detailContent error: {e}")
            import traceback
            traceback.print_exc()
            return {"list": []}

    def _chapters(self, cid):
        """章节列表：/api/getchapterlist?comic_id= -> 正序 '章名$cid|chapter_id'"""
        d = self.api("/api/getchapterlist", {"comic_id": cid})
        arr = []
        if d and isinstance(d.get("data"), list):
            arr = d["data"]
        if not arr:
            # 兜底：解析详情页静态章节
            html = self.fetch(f"{self.host}/{cid}/")
            items = re.findall(
                r'<li[^>]*data-chapterid="(\d+)"[^>]*>\s*<a[^>]*href="([^"]*)"[^>]*class="chapter-name"[^>]*title="([^"]*)"',
                html or "", re.S)
            for chid, _href, title in items:
                arr.append({"chapter_id": chid, "chapter_name": title, "order_num": 0})

        rows = []
        for it in arr:
            chid = str(it.get("chapter_id") or "")
            cname = self.cleanHtml(str(it.get("chapter_name") or ""))
            if not chid or not cname:
                continue
            if "公告" in cname or "请假" in cname or "停更" in cname or "道歉" in cname or "致歉" in cname or "感言" in cname:
                continue
            num = it.get("order_num")
            try:
                num = float(num)
            except Exception:
                num = 0
            if num == 0 and re.match(r'^\d+$', str(it.get("chapter_newid") or "")):
                num = float(it.get("chapter_newid"))
            rows.append((num, cname, chid))
        rows.sort(key=lambda x: x[0])
        return [f"{c}${cid}|{ch}" for _n, c, ch in rows]

    # ---------------- 播放（图片列表） ----------------
    def playerContent(self, flag, id, vipFlags):
        try:
            raw = str(id).strip()
            if raw.startswith("http"):
                m = re.search(r'kanman\.com/(\d+)/([\w\-]+)\.html', raw)
                if not m:
                    return {"parse": 1, "url": raw, "header": self.getHeader()}
                cid, newid = m.group(1), m.group(2)
                d = self.api("/api/getchapterlist", {"comic_id": cid})
                chid = ""
                for it in (d or {}).get("data") or []:
                    if str(it.get("chapter_newid")) == newid:
                        chid = str(it.get("chapter_id"))
                        break
                if not chid:
                    return {"parse": 1, "url": raw, "header": self.getHeader()}
            elif "|" in raw:
                cid, chid = raw.split("|", 1)
            else:
                return {"parse": 1, "url": raw, "header": self.getHeader()}

            page_url = f"{self.host}/{cid}/"
            d = self.api("/api/getchapterinfov2", {"comic_id": cid, "chapter_id": chid})
            imgs = []
            if d:
                body = d.get("data") or {}
                cur = body.get("current_chapter") if isinstance(body, dict) else None
                if isinstance(cur, dict):
                    imgs = cur.get("chapter_img_list") or []
                    page_url = f"{self.host}/{cid}/{cur.get('chapter_newid')}.html"
            imgs = [i for i in imgs if isinstance(i, str) and i.startswith("http")]
            if imgs:
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": "pics://" + "&&".join(imgs),
                    "header": "",
                }
            return {"parse": 1, "url": page_url, "header": self.getHeader()}
        except Exception as e:
            print(f"[ERROR] playerContent error: {e}")
            return {"parse": 1, "url": str(id), "header": self.getHeader()}

    def localProxy(self, param):
        pass

    # ---------------- 工具 ----------------
    def cleanHtml(self, text):
        if not text:
            return ""
        text = re.sub(r'<[^>]+>', '', text)
        text = text.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<')
        text = text.replace('&gt;', '>').replace('&quot;', '"').replace('&#39;', "'")
        return text.strip()

    def fixUrl(self, url):
        if not url:
            return ""
        if url.startswith("http"):
            return url
        if url.startswith("//"):
            return "https:" + url
        return self.host + url


if __name__ == '__main__':
    spider = Spider()
    print("== 首页")
    home = spider.homeContent(True)
    print("分类", len(home["class"]), "filters", bool(home["filters"]))
    hv = spider.homeVideoContent()
    print("首页条数", len(hv["list"]), hv["list"][:1])
    print("== 分类 玄幻")
    cat = spider.categoryContent("xuanhuan", "1", False, {"orderby": "click"})
    print("条数", len(cat["list"]), cat["list"][:1])
    print("== 搜索 仙")
    s = spider.searchContent("仙", False, "1")
    print("条数", len(s["list"]), [x["vod_name"] for x in s["list"][:4]])
    print("== 详情 107289")
    d = spider.detailContent(["107289"])
    v = d["list"][0]
    print(v["vod_name"], "|", v["vod_author"] if "vod_author" in v else v["vod_actor"], "|", v["vod_remarks"])
    print("章节数", len(v["vod_play_url"].split("#")), v["vod_play_url"].split("#")[:2])
    print("== 播放 第1话")
    p = spider.playerContent("", v["vod_play_url"].split("#")[0].split("$")[1], [])
    print(p["parse"], p["url"][:120], "图数", p["url"].count("&&") + 1 if p["url"].startswith("pics://") else 0)
