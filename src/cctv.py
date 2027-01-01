# -*- coding: utf-8 -*-
# 央视网 TV（tv.cctv.com）
# 站点是传统 HTML 站，栏目页列表直接内嵌在 HTML 里，不需要任何签名
#   列表：https://tv.cctv.com/lm/<栏目>/index.shtml
#         → <li><div class="image"><a href=".../VIDE....shtml" title="标题"><img src="//p1.img.cctvpic.com/...">
#   详情：https://tv.cctv.com/YYYY/MM/DD/VIDE....shtml → og:title / og:image / og:description + var guid = "..."
#   播放：https://vdn.apps.cntv.cn/api/getHttpVideoInfo.do?pid=<guid> → hls_url（m3u8 直链，parse=0）
#   搜索：https://search.cctv.com/search.php?qtext=<kw>&type=video&page=N
#        搜索页对多数关键词只回栏目直达，所以另建"全栏目本地索引"做标题匹配兜底
# 只收 VIDE 页（可播放）；VIDA 页（专题/图集）里没有 guid，取不到流，直接跳过
import sys
import re
import time

import requests

try:
    requests.packages.urllib3.disable_warnings()
except Exception:
    pass

sys.path.append('..')
try:
    from base.spider import Spider
except Exception:
    class Spider(object):
        def init(self, extend=""):
            pass

HOST = 'https://tv.cctv.com'
API_PLAY = 'https://vdn.apps.cntv.cn/api/getHttpVideoInfo.do?pid='
SEARCH = 'https://search.cctv.com/search.php?qtext=%s&type=video&page=%d'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

CATS = [
    ('xwlb', '新闻联播'),
    ('zwtx', '朝闻天下'),
    ('xwzbj', '新闻直播间'),
    ('zgxw', '中国新闻'),
    ('xw30f', '新闻30分'),
    ('wyxw', '午间新闻'),
    ('hqcjlx', '天下财经'),
    ('zdcj', '正点财经'),
    ('zgjjdjt', '经济大讲堂'),
    ('fzsyd', '法治深壹度'),
    ('lsll', '律师来了'),
    ('zgwy', '中国文艺'),
    ('kltx', '快乐童心'),
    ('smx', '生命线'),
    ('dysj', '第一时间'),
    ('gtgz', '共同关注'),
]

VID_RE = re.compile(r'href="(https?://tv\.cctv\.com/\d{4}/\d{2}/\d{2}/VIDE[A-Za-z0-9]+\.shtml)"')


class Spider(object):
    def init(self, extend=""):
        self.extend = extend or ''
        self.cache = {}
        self.timeout = 15

    def getName(self):
        return '央视网'

    def isVideo(self):
        return True

    # ---------------- 基础请求 ----------------
    def _text(self, url, ref=None):
        hd = {'User-Agent': UA, 'Referer': ref or (HOST + '/')}
        r = requests.get(url, headers=hd, timeout=self.timeout, verify=False)
        raw = r.content
        t = raw.decode('utf-8', 'ignore')
        if t.count('\ufffd') > 5 or t.count('\u00c3') > 8:
            try:
                t = raw.decode('gbk', 'ignore')
            except Exception:
                pass
        return t

    def _json(self, url):
        hd = {'User-Agent': UA, 'Referer': HOST + '/'}
        return requests.get(url, headers=hd, timeout=self.timeout, verify=False).json()

    def _cached(self, key, fn, ttl=600):
        now = time.time()
        hit = self.cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        val = fn()
        self.cache[key] = (now, val)
        return val

    # ---------------- 解析 ----------------
    @staticmethod
    def _pic(p):
        if not p:
            return ''
        p = p.strip()
        if p.startswith('//'):
            return 'https:' + p
        if p.startswith('http'):
            return p
        if p.startswith('/'):
            return HOST + p
        return ''

    @staticmethod
    def _clean(items):
        return [{k: v for k, v in it.items() if not k.startswith('_')} for it in items]

    def _parse(self, html, limit=80, slug=''):
        out = []
        seen = set()
        for m in VID_RE.finditer(html):
            url = m.group(1).replace('http://', 'https://')
            if url in seen:
                continue
            seen.add(url)
            tail = html[m.end():m.end() + 900]
            # 只在本 <a> 标签自己的属性里找标题，避免串到相邻元素
            attr = tail.split('>', 1)[0] if '>' in tail else tail
            tm = re.search(r'title="([^"]{2,120})"', attr) or re.search(r'alt="([^"]{2,120})"', attr)
            title = tm.group(1).strip() if tm else ''
            if not title:
                am = re.search(r'>([^<>]{2,80})</a>', tail[:500])
                title = am.group(1) if am else ''
            title = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', title)).strip()
            im = re.search(r'<img[^>]+(?:data-original|data-src|src)="([^"]+)"', tail[:800])
            pic = self._pic(im.group(1)) if im else ''
            if not title:
                continue
            out.append({
                'vod_id': url,
                'vod_name': title,
                'vod_pic': pic,
                'vod_remarks': '',
                '_slug': slug,
            })
            if len(out) >= limit:
                break
        return out

    def _fill_pic(self, items, limit=60):
        """栏目页里有的条目只有文字没有图，去详情页补 og:image（并发，最多补 limit 条）"""
        todo = [it for it in items if not it.get('vod_pic')][:limit]
        if not todo:
            return items
        import concurrent.futures as cf

        def one(it):
            try:
                h = self._text(it['vod_id'])
                m = re.search(r'og:image"[^>]+content="([^"]*)"', h)
                if m:
                    pic = self._pic(m.group(1))
                    if pic:
                        it['vod_pic'] = pic
            except Exception:
                pass
            return it
        try:
            with cf.ThreadPoolExecutor(8) as ex:
                list(ex.map(one, todo))
        except Exception:
            pass
        return items

    # ---------------- 首页 ----------------
    def homeContent(self, filter):
        classes = [{'type': 'home', 'name': '首页推荐'}]
        for tid, name in CATS:
            classes.append({'type': tid, 'name': name})
        return {'class': classes}

    def homeVideoContent(self):
        def load():
            out = []
            seen = set()
            for slug in ('xwlb', 'zwtx', 'zgxw', 'hqcjlx', 'zdcj', 'fzsyd', 'kltx'):
                try:
                    items = self._parse(self._text('%s/lm/%s/index.shtml' % (HOST, slug)), 40, slug)
                except Exception:
                    items = []
                for it in items:
                    if it['vod_id'] in seen:
                        continue
                    seen.add(it['vod_id'])
                    out.append(it)
                if len(out) >= 60:
                    break
            return self._clean(self._fill_pic(out[:60], 60))
        return {'list': self._cached('home', load)}

    # ---------------- 分类 ----------------
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        if tid == 'home':
            data = self.homeVideoContent().get('list', [])
            return {'list': data if pg == 1 else [], 'page': pg, 'pagecount': 1, 'limit': 60, 'total': len(data)}
        if pg > 1:
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': 60, 'total': 0}
        slug = tid if any(tid == k for k, _ in CATS) else 'xwlb'

        def load():
            try:
                return self._parse(self._text('%s/lm/%s/index.shtml' % (HOST, slug)), 100, slug)
            except Exception:
                return []
        data = [x for x in self._clean(self._cached('cat_' + slug, lambda: self._fill_pic(load(), 60)))[:60] if x['vod_pic']]
        return {'list': data, 'page': 1, 'pagecount': 1, 'limit': 60, 'total': len(data)}

    # ---------------- 搜索 ----------------
    def _index(self):
        def load():
            import concurrent.futures as cf
            pairs = [(t, '%s/lm/%s/index.shtml' % (HOST, t)) for t, _ in CATS]
            out = []
            seen = set()

            def one(pair):
                slug, u = pair
                try:
                    return self._parse(self._text(u), 120, slug)
                except Exception:
                    return []
            with cf.ThreadPoolExecutor(8) as ex:
                for items in ex.map(one, pairs):
                    for it in items:
                        if it['vod_id'] in seen:
                            continue
                        seen.add(it['vod_id'])
                        out.append(it)
            return out
        return self._cached('index', load, 1800)

    def searchContent(self, key, quick, pg=1):
        pg = int(pg or 1)
        from urllib.parse import quote
        kw = (key or '').strip()
        out = []
        seen = set()
        # 1) 站内搜索页（多数关键词只回栏目直达，能捞到就捞）
        if kw:
            try:
                for it in self._parse(self._text(SEARCH % (quote(kw), 1), HOST + '/'), 40):
                    if it['vod_id'] in seen:
                        continue
                    seen.add(it['vod_id'])
                    out.append(it)
            except Exception:
                pass
        # 2) 全栏目索引兜底：命中栏目名的整栏并入，其余按标题匹配
        hits = set(t for t, n in CATS if kw and (kw in n or n in kw))
        try:
            for it in self._index():
                if kw and kw not in it['vod_name'] and it.get('_slug') not in hits:
                    continue
                if it['vod_id'] in seen:
                    continue
                seen.add(it['vod_id'])
                out.append(it)
        except Exception:
            pass
        total = len(out)
        start = (pg - 1) * 40
        pc = max(1, (total + 39) // 40)
        page_list = [x for x in self._clean(out[start:start + 40]) if x['vod_pic']]
        return {'list': page_list, 'page': pg, 'pagecount': pc, 'limit': 40, 'total': total}

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        u = ids[0] if isinstance(ids, list) else ids
        if not u.startswith('http'):
            u = HOST + '/' + str(u).lstrip('/')
        u = u.replace('http://', 'https://')
        try:
            h = self._text(u, HOST + '/')
        except Exception:
            h = ''
        name = ''
        m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', h)
        if m:
            name = m.group(1)
        if not name:
            m = re.search(r'<title>(.*?)</title>', h)
            name = m.group(1) if m else u
        pic = ''
        m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]*)"', h)
        if m:
            pic = self._pic(m.group(1))
        desc = ''
        m = re.search(r'<meta[^>]+property="og:description"[^>]+content="([^"]*)"', h)
        if m:
            desc = m.group(1)
        if not desc:
            m = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', h)
            desc = m.group(1) if m else ''
        guid = ''
        m = re.search(r'guid\s*=\s*"([A-Za-z0-9]{16,})"', h)
        if m:
            guid = m.group(1)
        if not guid:
            m = re.search(r'videoCenterId\s*[=:]\s*"([A-Za-z0-9]{16,})"', h)
            if m:
                guid = m.group(1)
        pu = ('正片$' + guid) if guid else ('正片$' + u)
        vod = {
            'vod_id': u,
            'vod_name': name,
            'vod_pic': pic,
            'vod_content': desc,
            'vod_remarks': '央视网',
            'vod_play_from': 'CCTV',
            'vod_play_url': pu,
        }
        return {'list': [vod]}

    # ---------------- 播放 ----------------
    def playerContent(self, flag, id, vipFlags):
        pid = str(id)
        if pid.startswith('http'):
            try:
                h = self._text(pid, HOST + '/')
                m = re.search(r'guid\s*=\s*"([A-Za-z0-9]{16,})"', h)
                pid = m.group(1) if m else ''
            except Exception:
                pid = ''
        url = ''
        if pid:
            try:
                j = self._json(API_PLAY + pid)
                url = j.get('hls_url') or j.get('hls_url2') or ''
                if not url:
                    ch = j.get('chapters') or []
                    if isinstance(ch, list) and ch:
                        url = (ch[0] or {}).get('hls_url') or ''
            except Exception:
                url = ''
        if url and url.startswith('//'):
            url = 'https:' + url
        return {
            'parse': 0,
            'playUrl': '',
            'url': url,
            'header': {'User-Agent': UA, 'Referer': HOST + '/'},
        }
