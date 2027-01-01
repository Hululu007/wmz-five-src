# -*- coding: utf-8 -*-
# 共青春影院（gqc.ink）
# 传统 HTML 站（vfed 主题），无签名
#   列表：/neirong/<id>.html 卡片  <a class="fed-list-pics" href="/neirong/123.html" data-background="封面图">
#   分类：/fenlei/dianying.html / lianxuju / zongyi / dongman / duanju / dongzuo / xiju / juqing / aiqing / kehuan / kongbu / zhanzheng
#   详情：/neirong/<id>.html → og:title / og:image + 播放入口 /bofang/<id>-<线路>-<集>.html
#   播放：/bofang/<id>-<line>-<ep>.html 页面里直接有 window.__ecPlayUrls = ["https://.../index.m3u8", ...]
#   搜索：站内 ajax 接口被 WAF 拦（403），改为抓各分类页建本地索引做标题匹配
import sys
import re
import json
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

HOST = 'https://gqc.ink'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

CATS = [
    ('dianying', '电影'),
    ('lianxuju', '电视剧'),
    ('zongyi', '综艺'),
    ('dongman', '动漫'),
    ('duanju', '短剧'),
    ('dongzuo', '动作片'),
    ('xiju', '喜剧片'),
    ('juqing', '剧情片'),
    ('aiqing', '爱情片'),
    ('kehuan', '科幻片'),
    ('kongbu', '恐怖片'),
    ('zhanzheng', '战争片'),
]

# 一级分类（电影的类型维度收进筛选，不再并列）
MAIN_CATS = [
    ('dianying', '电影'),
    ('lianxuju', '电视剧'),
    ('zongyi', '综艺'),
    ('dongman', '动漫'),
    ('duanju', '短剧'),
    ('news', '最新100部'),
]

MOVIE_CATS = [(k, n) for k, n in CATS if k in ('dongzuo', 'xiju', 'juqing', 'aiqing', 'kehuan', 'kongbu', 'zhanzheng')]

MOVIE_SUBS = [{'n': '全部', 'v': ''}] + [{'n': n.replace('片', ''), 'v': k} for k, n in MOVIE_CATS]

CARD_RE = re.compile(
    r'<a class="fed-list-pics[^"]*"[^>]*?href="(/neirong/(\d+)\.html)"[^>]*?data-(?:background|original)="([^"]+)"', re.S)


class Spider(object):
    def init(self, extend=""):
        self.extend = extend or ''
        self.cache = {}
        self.timeout = 15
        self.sess = requests.Session()
        try:
            self.sess.trust_env = False
            self.sess.verify = False
            from requests.adapters import HTTPAdapter
            ad = HTTPAdapter(pool_connections=16, pool_maxsize=16)
            self.sess.mount('https://', ad)
            self.sess.mount('http://', ad)
        except Exception:
            pass

    def getName(self):
        return '共青春'

    def isVideo(self):
        return True

    # ---------------- 基础 ----------------
    def _text(self, url, ref=None):
        hd = {'User-Agent': UA, 'Referer': ref or (HOST + '/')}
        r = self.sess.get(url, headers=hd, timeout=self.timeout)
        t = r.content.decode('utf-8', 'ignore')
        if t.count('\ufffd') > 5:
            try:
                t = r.content.decode('gbk', 'ignore')
            except Exception:
                pass
        return t

    def _cached(self, key, fn, ttl=900):
        now = time.time()
        hit = self.cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        val = fn()
        self.cache[key] = (now, val)
        return val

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

    # ---------------- 列表解析 ----------------
    def _parse(self, html, limit=120):
        data = {}
        order = []
        # 卡片有两种：轮播（data-background + fed-swip-head）、列表（data-original + fed-list-title）
        for m in CARD_RE.finditer(html):
            url, vid, pic = m.group(1), m.group(2), m.group(3)
            if vid in data:
                continue
            tail = html[m.end():m.end() + 800]
            tm = re.search(r'fed-swip-head[^>]*>([^<]{1,60})<', tail) or \
                 re.search(r'fed-list-title[^>]*>\s*([^<]{1,60}?)\s*<', tail)
            name = re.sub(r'\s+', ' ', tm.group(1)).strip() if tm else ''
            if not name:
                continue
            rm = re.search(r'fed-list-remarks[^>]*>\s*([^<]{1,20}?)\s*<', tail)
            data[vid] = {
                'vod_id': HOST + url,
                'vod_name': name,
                'vod_pic': self._pic(pic),
                'vod_remarks': rm.group(1) if rm else '',
            }
            order.append(vid)
            if len(order) >= limit:
                break
        return [data[v] for v in order]

    # ---------------- 首页 ----------------
    def homeContent(self, filter):
        def cls(tid, name):
            # Koreplay 这类壳只认 type_id/type_name；TVBox 认 type/name，两套都给
            return {'type_id': tid, 'type_name': name, 'type': tid, 'name': name}
        classes = [cls('home', '首页推荐')]
        for tid, name in MAIN_CATS:
            classes.append(cls(tid, name))
        filters = {'dianying': [{'key': 'cate', 'name': '类型', 'value': MOVIE_SUBS}]}
        out = {'class': classes}
        if filter:
            out['filters'] = filters
        return out

    def homeVideoContent(self):
        def load():
            try:
                return self._parse(self._text(HOST + '/'), 60)
            except Exception:
                return []
        return {'list': self._cached('home', load)}

    # ---------------- 分类 ----------------
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        if isinstance(extend, str):
            try:
                extend = json.loads(extend) if extend.strip() else {}
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        tid = str(tid or '').strip()
        if tid == 'home':
            data = self.homeVideoContent().get('list', [])
            return {'list': data if pg == 1 else [], 'page': pg, 'pagecount': 1, 'limit': 60, 'total': len(data)}
        if pg > 1:
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': 60, 'total': 0}
        known = dict(CATS).keys()
        url = '%s/fenlei/%s.html' % (HOST, tid if tid in known else 'dianying')
        if tid == 'dianying' and extend:
            sub = (extend.get('cate') or '').strip()
            if sub and any(sub == k for k, _ in MOVIE_CATS):
                url = '%s/fenlei/%s.html' % (HOST, sub)
        if tid == 'news':
            url = HOST + '/label/news.html'
        elif tid == 'rank':
            url = HOST + '/label/rank.html'

        def load():
            try:
                return self._parse(self._text(url), 150)
            except Exception:
                return []
        data = self._cached('cat_' + url, load)
        return {'list': data, 'page': 1, 'pagecount': 1, 'limit': 60, 'total': len(data)}

    # ---------------- 搜索（分类索引兜底） ----------------
    def _index(self):
        def load():
            import concurrent.futures as cf
            out = []
            seen = set()

            def one(u):
                try:
                    return self._parse(self._text(u), 150)
                except Exception:
                    return []
            urls = [HOST + '/'] + ['%s/fenlei/%s.html' % (HOST, s) for s, _ in CATS] + \
                   [HOST + '/label/rank.html', HOST + '/label/news.html']
            with cf.ThreadPoolExecutor(8) as ex:
                for items in ex.map(one, urls):
                    for it in items:
                        key = it['vod_name']
                        if it['vod_id'] in seen or key in seen:
                            continue
                        seen.add(it['vod_id'])
                        seen.add(key)
                        out.append(it)
            return out
        return self._cached('index', load, 1800)

    def searchContent(self, key, quick, pg=1):
        pg = int(pg or 1)
        kw = (key or '').strip()
        out = [x for x in self._index() if not kw or kw in x['vod_name']]
        total = len(out)
        start = (pg - 1) * 40
        pc = max(1, (total + 39) // 40)
        return {'list': out[start:start + 40], 'page': pg, 'pagecount': pc, 'limit': 40, 'total': total}

    # ---------------- 详情 ----------------
    def _clean_title(self, t):
        t = re.sub(r'\s+', ' ', t).strip()
        t = re.sub(r'_[^_]{1,12}_在线电影_在线播放.*$', '', t)
        t = re.sub(r'_共青春影院$', '', t)
        t = re.sub(r'_在线.*$', '', t)
        return t.strip()

    def _playlist(self, html):
        raw = []
        for m in re.finditer(r'href="(/bofang/(\d+)-(\d+)-(\d+)\.html)"[^>]*>\s*([^<]{0,30})', html):
            url, vid, line, ep, txt = m.groups()
            t = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', txt)).strip()
            raw.append((url, int(line), int(ep), t))
        order = []
        lines = {}
        for url, line, ep, t in raw:
            if line not in lines:
                lines[line] = {'name': '', 'eps': {}}
                order.append(line)
            e = lines[line]
            is_tab = (t == '' or t == '立即播放' or re.search(r'(线|弹幕|\(弹\))$', t))
            if is_tab:
                if not e['name'] and t and t != '立即播放':
                    e['name'] = t
                continue
            if url not in e['eps']:
                e['eps'][url] = {'ep': ep, 'name': t}
        result = []
        for line in order:
            e = lines[line]
            eps = sorted(e['eps'].items(), key=lambda kv: kv[1]['ep'])
            if not eps:
                continue
            name = e['name'] or ('线路%d' % line)
            urls = []
            used = {}
            for url, info in eps:
                ep_name = info['name'] or ('第%d集' % info['ep'])
                if ep_name in used:
                    used[ep_name] += 1
                    ep_name = '%s%d' % (ep_name, used[ep_name])
                else:
                    used[ep_name] = 1
                urls.append('%s$%s' % (ep_name, HOST + url))
            result.append((name, urls))
        return result

    # 线路探活 + 精简：只留能播的（最多 4 条），全挂才给 2 条备用
    # 线路：全部保留（官方线优先排前），只做实测标注，不删任何一条
    def _rank(self, plays, limit=9):
        if not plays:
            return plays
        sel = plays[:limit]

        def probe(item):
            name, urls = item
            try:
                p = self.playerContent('', urls[0].split('$', 1)[1], [])
                u = p.get('url') or ''
                if not u:
                    return 0
                if '.m3u8' not in u and '.mp4' not in u:
                    return 2   # 官方网页线（优酷/爱奇艺等），壳里靠解析
                r = self.sess.get(u, headers={'User-Agent': UA, 'Referer': HOST + '/'},
                                  timeout=1.8, stream=True)
                head = r.raw.read(6)
                r.close()
                return 1 if (r.status_code == 200 and head.startswith(b'#EXTM3')) else 0
            except Exception:
                return 0

        import concurrent.futures as cf
        ck = 'probe_' + '|'.join(sel[i][1][0] for i in range(len(sel)))
        hit = self.cache.get(ck)
        if hit and time.time() - hit[0] < 1500:
            codes = hit[1]
        else:
            try:
                with cf.ThreadPoolExecutor(9) as ex:
                    codes = list(ex.map(probe, sel))
            except Exception:
                codes = [1] * len(sel)
            self.cache[ck] = (time.time(), codes)

        SYM = {1: '✔', 0: '✖', 2: '官方'}
        rows = []
        for i, (name, urls) in enumerate(sel):
            nm = (name or '线路').replace('·', ' ').strip()
            official = 0 if re.search(r'(弹|腾视|优视|B站|芒果|优酷|爱奇艺|企鹅)', nm) else 1
            rows.append((official, -len(urls), nm, urls, SYM.get(codes[i], '')))
        rows.sort(key=lambda r: (r[0], r[1]))
        out = []
        used = {}
        for _, _, nm, urls, sym in rows:
            if nm in used:
                used[nm] += 1
                nm = '%s%d' % (nm, used[nm])
            else:
                used[nm] = 1
            out.append(('%s·%d集%s' % (nm, len(urls), sym), urls))
        return out

    def detailContent(self, ids):
        u = ids[0] if isinstance(ids, list) else ids
        if not u.startswith('http'):
            u = HOST + '/' + str(u).lstrip('/')
        try:
            h = self._text(u, HOST + '/')
        except Exception:
            h = ''
        name = ''
        m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', h)
        if m:
            name = self._clean_title(m.group(1))
        if not name:
            m = re.search(r'<title>(.*?)</title>', h)
            name = self._clean_title(m.group(1)) if m else u
        pic = ''
        m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]*)"', h)
        if m:
            pic = self._pic(m.group(1))
        area = ''
        m = re.search(r'property="og:video:class"[^>]+content="([^"]*)"', h)
        if m:
            area = m.group(1)
        year = ''
        m = re.search(r'property="og:video:date"[^>]+content="([^"]*)"', h)
        if m:
            year = m.group(1)[:4]
        desc = ''
        i = h.find('简介：')
        if i > 0:
            seg = h[i + 3:i + 2500]
            seg = re.split(r'立即播放|播放列表|剧情简介|<li|网盘搜索', seg)[0]
            seg = re.sub(r'<[^>]+>', ' ', seg)
            seg = seg.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
            desc = re.sub(r'\s+', ' ', seg).strip()[:800]
        plays = self._playlist(h)
        if not plays:
            m = re.search(r'href="(/bofang/\d+-\d+-\d+\.html)"', h)
            if m:
                plays = [('正片', ['正片$' + HOST + m.group(1)])]
        ep_max = 0
        for _, urls in plays:
            ep_max = max(ep_max, len(urls))
        plays = self._rank(plays)
        mark = area or ''
        if ep_max > 1:
            mark = ('%s·全%d集' % (mark, ep_max)) if mark else ('全%d集' % ep_max)
        elif plays:
            mark = (mark + '·高清') if mark else '高清'
        # TVBox 标准：多线路 $$$，集间 #，集名与地址 $
        froms = '$$$'.join(p[0] for p in plays)
        urlstr = '$$$'.join('#'.join(p[1]) for p in plays)
        vod = {
            'vod_id': u,
            'vod_name': name,
            'vod_pic': pic,
            'vod_content': desc,
            'vod_area': area,
            'vod_year': year,
            'vod_remarks': mark,
            'vod_play_from': froms,
            'vod_play_url': urlstr,
        }
        return {'list': [vod]}

    # ---------------- 播放 ----------------
    def _alive(self, u):
        try:
            r = requests.get(u, headers={'User-Agent': UA, 'Referer': HOST + '/'},
                             timeout=1.5, verify=False, stream=True)
            head = r.raw.read(6)
            r.close()
            return r.status_code == 200 and head.startswith(b'#EXTM3')
        except Exception:
            return False

    def playerContent(self, flag, id, vipFlags):
        url = ''
        cand = []
        raw = []
        if str(id).startswith('http'):
            try:
                h = self._text(id, HOST + '/')
                m = re.search(r'__ecPlayUrls\s*=\s*(\[[^\]]*\])', h)
                if m:
                    raw = re.findall(r'"(https?://[^"]+)"', m.group(1))
                    cand = [x for x in raw if '.m3u8' in x or '.mp4' in x]
                if not cand:
                    m2 = re.search(r'data-play="(https?://[^"]+?\.(?:m3u8|mp4)[^"]*)"', h)
                    if m2:
                        cand = [m2.group(1)]
            except Exception:
                cand = []
        header = {'User-Agent': UA, 'Referer': HOST + '/'}
        cand = ['https:' + c if c.startswith('//') else c for c in cand if c]
        if cand:
            return {'parse': 0, 'playUrl': '', 'url': cand[0], 'header': header}
        # 官方平台线（腾讯/爱奇艺/优酷/B站/芒果）：站点只给官网页，交给壳用解析
        raw = ['https:' + c if c.startswith('//') else c for c in raw if c]
        if raw:
            return {'parse': 1, 'playUrl': '', 'url': raw[0], 'header': header}
        return {'parse': 0, 'playUrl': '', 'url': '', 'header': header}
