# -*- coding: utf-8 -*-
# 爪机书屋（m.zjsw.org）
# 首页/分类：/、/sort/{分类}/、/sort/{分类}/{页}.html（HTML 直出）
# 详情：/book/{id}/   （og:novel:* 带书名/作者/分类/状态，div.intro 为简介）
# 目录：/read/{id}/、/read/{id}_{页}/（每页 51 章，ul.read 内正序）
# 章节：/read/{id}/{cid}.html  → div.content 里 <p> 段落，明文无混淆
# 搜索：/search.html?keyword=词
import sys
import re
import json
import html as htmlmod

import requests

try:
    requests.packages.urllib3.disable_warnings()
except Exception:
    pass

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except Exception:
    try:
        from base.spider import BaseSpider
    except Exception:
        class BaseSpider(object):
            pass

HOST = 'https://m.zjsw.org'
UA = ('Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36')

CATS = [
    ('1', '玄幻'), ('2', '奇幻'), ('3', '武侠'), ('4', '都市'), ('5', '历史'),
    ('6', '军事'), ('7', '悬疑'), ('8', '游戏'), ('9', '科幻'), ('10', '体育'),
    ('11', '古言'), ('12', '现言'), ('13', '幻言'), ('14', '仙侠'), ('15', '青春'),
    ('16', '穿越'), ('17', '女生'), ('18', '其他'),
]

# 正文里要剔除的站内尾巴
JUNK = (
    '爪机书屋', 'zjsw.org', '本章未完', '请收藏', '最新章节', '手机阅读',
    '一秒记住', '无弹窗', '百度搜索', '加入书签',
)


def _txt(s):
    if not s:
        return ''
    s = re.sub(r'<br\s*/?>', '\n', str(s), flags=re.I)
    s = re.sub(r'<[^>]+>', '', s)
    s = htmlmod.unescape(s)
    s = s.replace('\u3000', ' ')
    s = re.sub(r'[ \t\r\xa0]+', ' ', s)
    s = re.sub(r'\n{3,}', '\n\n', s)
    return s.strip()


class Spider(BaseSpider):

    def getName(self):
        return '爪机书屋'

    @staticmethod
    def _now():
        import time as _t
        return int(_t.time())

    def init(self, extend=''):
        self.host = HOST
        self.cache = {}
        self.warm = False
        self.search_tpl = ''
        self.s = requests.Session()
        self.s.verify = False
        self.s.headers.update({'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9'})
        try:
            if isinstance(extend, str) and extend.strip().startswith('{'):
                ext = json.loads(extend)
                if ext.get('host'):
                    self.host = str(ext['host']).rstrip('/')
        except Exception:
            pass

    # ---------- 请求 ----------
    def _html(self, path, timeout=12, tries=2):
        url = path if path.startswith('http') else self.host + path
        for i in range(tries):
            try:
                r = self.s.get(url, timeout=timeout)
                r.encoding = 'utf-8' if r.encoding in (None, 'ISO-8859-1') else r.encoding
                if r.status_code == 200 and len(r.text) > 500:
                    return r.text
            except Exception:
                if i + 1 < tries:
                    continue
        return ''

    # ---------- 列表解析 ----------
    def _parse_cover(self, h, limit=60):
        """兼容两种卡片：<a href=/book/id/><img alt=书名><p>书名</p>作者</a>"""
        out, seen = [], set()
        for m in re.finditer(r'<a\s[^>]*href="/book/(\d+)/"[^>]*>([\s\S]{0,400}?)</a>', h):
            bid, inner = m.group(1), m.group(2)
            if bid in seen:
                continue
            pic = re.search(r'<img[^>]+src="([^"]+)"', inner)
            alt = re.search(r'alt="([^"]{2,60})"', inner)
            pt = re.search(r'<p[^>]*>([^<]{2,60})</p>', inner)
            name = (alt.group(1) if alt else '') or (pt.group(1) if pt else '')
            name = _txt(name)
            if not name or len(name) < 2:
                continue
            author = ''
            ap = re.search(r'</p>\s*([^<>\s]{1,20})\s*$', inner) or re.search(r'</p>([^<]{1,20})', inner)
            if ap:
                author = _txt(ap.group(1))[:16]
            seen.add(bid)
            p_src = pic.group(1) if pic else ''
            out.append({
                'vod_id': bid,
                'vod_name': name[:60],
                'vod_pic': (p_src if p_src.startswith('http') else self.host + p_src) if p_src else '',
                'vod_remarks': author,
            })
            if len(out) >= limit:
                break
        return out

    def _parse_shuku(self, h, limit=30):
        """兜底：只取 <a href="/book/id/">书名</a> 这种纯文本链接"""
        out, seen = [], set()
        for m in re.finditer(r'<a\s[^>]*href="(/book/(\d+)/)"[^>]*>([^<>]{2,40})</a>', h):
            bid, name = m.group(2), _txt(m.group(3))
            if bid in seen or not name or len(name) < 2:
                continue
            if re.search(r'(span|class|href|img|div|\[\d|\])', name, re.I):
                continue
            seen.add(bid)
            out.append({'vod_id': bid, 'vod_name': name[:60], 'vod_pic': '', 'vod_remarks': ''})
            if len(out) >= limit:
                break
        return out

    # ---------- 首页 ----------
    def homeContent(self, filter):
        h = self._html('/')
        lst = self._parse_cover(h, 60)
        if len(lst) < 30:
            seen = set(v['vod_id'] for v in lst)
            for v in self._parse_shuku(h, 80):
                if v['vod_id'] not in seen:
                    seen.add(v['vod_id'])
                    lst.append(v)
                if len(lst) >= 60:
                    break
        return {
            'class': [{'type_id': t, 'type_name': n} for t, n in CATS],
            'filters': {},
            'list': lst,
        }

    def homeVideoContent(self):
        return {'list': self.homeContent(False).get('list', [])}

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        path = '/sort/%s/' % tid if pg <= 1 else '/sort/%s/%d.html' % (tid, pg)
        h = self._html(path)
        lst = self._parse_cover(h, 40) or self._parse_shuku(h, 40)
        nxt = ('/sort/%s/%d.html' % (tid, pg + 1)) in h
        return {'list': lst, 'page': pg, 'pagecount': pg + 1 if (nxt and lst) else pg,
                'limit': 40, 'total': len(lst)}

    # ---------- 搜索 ----------
    def _warmup(self):
        """搜索必须先有 waf_sc/server_name_session cookie，否则一律回“找不到内容”"""
        if self.warm:
            return
        try:
            self.s.get(self.host + '/', timeout=12)
            self.warm = True
        except Exception:
            pass

    def _search_page(self, key):
        """POST /search.html 拿第 1 页与分页模板 /search/{hash}/{page}.html"""
        self._warmup()
        for _ in range(2):
            try:
                r = self.s.post(self.host + '/search.html', data={'searchkey': str(key)}, timeout=15)
                r.encoding = 'utf-8'
                if len(r.text) > 2500:
                    m = re.search(r'/search/(\d+)/\d+\.html', r.text)
                    if m:
                        self.search_tpl = '/search/%s/%%d.html' % m.group(1)
                    return r.text
                self.warm = False
                self._warmup()
            except Exception:
                self.warm = False
                self._warmup()
        return ''

    def _parse_search(self, h, limit=30):
        out = []
        for blk in re.findall(r'<ul class="list">([\s\S]*?)</ul>', h)[:1] or [h]:
            for item in re.findall(r'<li>([\s\S]*?)</li>', blk):
                m = re.search(r'<a href="/book/(\d+)/">\s*<img[^>]*src="([^"]+)"[^>]*alt="([^"]*)"', item)
                if not m:
                    continue
                bid, pic, name = m.group(1), m.group(2), _txt(m.group(3))
                if not name:
                    mb = re.search(r'<p class="bookname">\s*<a[^>]*>([^<]{1,60})</a>', item)
                    name = _txt(mb.group(1)) if mb else ''
                author = ''
                ma = re.search(r'/author/[^"]+"[^>]*>([^<]{1,20})</a>', item)
                if ma:
                    author = _txt(ma.group(1))
                tags = [self._s(x) for x in re.findall(r'layui-btn-radius[^>]*>([^<]{1,10})<', item)]
                tags = [t for t in tags if t]
                rem = ' '.join(tags[:2]) or author
                out.append({
                    'vod_id': bid,
                    'vod_name': name[:60],
                    'vod_pic': pic if pic.startswith('http') else self.host + pic,
                    'vod_remarks': rem,
                    'vod_actor': author,
                })
                if len(out) >= limit:
                    break
        return out

    @staticmethod
    def _s(x):
        return _txt(x).strip()

    def searchContent(self, key, quick, pg='1'):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        h = ''
        if pg <= 1:
            h = self._search_page(key)
        else:
            if not self.search_tpl:
                self._search_page(key)
            if self.search_tpl:
                h = self._html(self.search_tpl % pg, timeout=15)
                if len(h) < 2000:
                    h = ''
        if not h:
            h = self._search_page(key)
        lst = self._parse_search(h, 30)
        nxt = bool(self.search_tpl) and ('/search/' in h and ('%d.html' % (pg + 1)) in h)
        return {'list': lst, 'page': pg, 'pagecount': pg + 1 if (nxt and lst) else pg}

    # ---------- 详情 + 全目录 ----------
    def _meta(self, h, key):
        m = re.search(r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]*)"' % re.escape(key), h)
        if not m:
            m = re.search(r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="%s"' % re.escape(key), h)
        return _txt(m.group(1)) if m else ''

    def detailContent(self, ids):
        bid = str(ids[0]).strip()
        vod = {'vod_id': bid, 'vod_name': '加载中', 'vod_play_from': '爪机书屋',
               'vod_play_url': '', 'vod_pic': '', 'vod_content': '',
               'vod_actor': '', 'type_name': '', 'vod_remarks': ''}
        h = self._html('/book/%s/' % bid, timeout=15)
        if not h:
            vod['vod_content'] = '书籍页打不开，返回重进一次。'
            return {'list': [vod]}

        name = self._meta(h, 'og:novel:book_name') or self._meta(h, 'og:title')
        if name:
            vod['vod_name'] = name
        vod['vod_pic'] = self._meta(h, 'og:image')
        vod['vod_actor'] = self._meta(h, 'og:novel:author')
        vod['type_name'] = self._meta(h, 'og:novel:category')
        st = self._meta(h, 'og:novel:status')
        last = self._meta(h, 'og:novel:latest_chapter_name')
        vod['vod_remarks'] = st or ''
        vod['vod_year'] = (self._meta(h, 'og:novel:update_time') or '')[:4]

        mi = re.search(r'<div class="intro">([\s\S]*?)</div>', h)
        intro = _txt(mi.group(1)) if mi else ''
        if last:
            intro = ('最新：%s\n\n' % last) + intro
        vod['vod_content'] = intro[:1200] or '暂无简介'

        # 目录只在 /read/{id}/ 上：第 1 页拿总章数/尾页，其余页并发
        ck = 'DIR:%s' % bid
        cch = self.cache.get(ck)
        if cch and (len(cch[1]) > 0) and (self._now() - cch[0] < 1800):
            uniq = list(cch[1])
            urls = ['%s$%s@@%s@@%s' % (t, bid, cid, t) for cid, t in uniq]
            vod['vod_play_url'] = '#'.join(urls)
            vod['vod_content'] = ('共 %d 章\n\n' % len(uniq)) + (intro[:1000] if intro else '')
            return {'list': [vod]}
        rh = self._html('/read/%s/' % bid, timeout=15)
        chs = self._chapters(rh)
        pages = 1
        mt = re.search(r'_(\d+)/">尾页', rh)
        if mt:
            try:
                pages = int(mt.group(1))
            except Exception:
                pages = 1
        else:
            mc = re.search(r'共\s*(\d+)\s*章', rh)
            if mc:
                pages = max(1, (int(mc.group(1)) + 50) // 51)
        pages = min(pages, 400)

        if pages > 1:
            got = self._chapters_parallel(bid, pages)
            for p in sorted(got.keys()):
                if p == 1:
                    continue
                chs.extend(got[p])

        # 去重 + 按章号排序（目录页正序，跨页需拼接）
        seen, uniq = set(), []
        for cid, title in chs:
            if cid in seen:
                continue
            seen.add(cid)
            uniq.append((cid, title))

        def _num(t):
            m = re.match(r'\s*第\s*(\d+)\s*章', t or '')
            return int(m.group(1)) if m else 10 ** 9

        if len(uniq) > 3 and _num(uniq[0][1]) > _num(uniq[-1][1]):
            uniq.sort(key=lambda x: _num(x[1]))

        if uniq:
            self.cache[ck] = (self._now(), list(uniq))
        urls = []
        for cid, title in uniq:
            t = title or ('章节%s' % cid)
            urls.append('%s$%s@@%s@@%s' % (t, bid, cid, t))
        if urls:
            vod['vod_play_url'] = '#'.join(urls)
        else:
            vod['vod_content'] = '目录没取到，退出去重进一次。\n\n' + vod['vod_content']
        return {'list': [vod]}

    def _chapters(self, h):
        """只解析 ul.read 里的章节（顶部“最新章节”块不算）"""
        out = []
        m = re.search(r'<ul class="read">([\s\S]*?)</ul>', h)
        seg = m.group(1) if m else ''
        if not seg:
            return out
        for mm in re.finditer(r'href="/read/(\d+)/(\d+)\.html"[^>]*>\s*([^<]{1,60})\s*<', seg):
            out.append((mm.group(2), _txt(mm.group(3))))
        return out

    def _chapters_parallel(self, bid, pages):
        import concurrent.futures as cf
        got = {}
        todo = list(range(2, pages + 1))

        def work(p):
            hh = self._html('/read/%s_%d/' % (bid, p), timeout=12, tries=1)
            return p, self._chapters(hh) if hh else []

        for _round in range(3):
            if not todo:
                break
            bad = []
            try:
                with cf.ThreadPoolExecutor(max_workers=14) as ex:
                    for p, chs in ex.map(work, todo):
                        if chs:
                            got[p] = chs
                        else:
                            bad.append(p)
            except Exception:
                bad = list(todo)
            todo = bad
        return got

    # ---------- 正文 ----------
    def playerContent(self, flag, id, vipFlags):
        try:
            parts = str(id).split('@@')
            bid = parts[0]
            cid = parts[1] if len(parts) > 1 else ''
            title = parts[2] if len(parts) > 2 else ''
            key = 'CH:%s:%s' % (bid, cid)
            payload = self.cache.get(key)
            if not payload:
                h = self._html('/read/%s/%s.html' % (bid, cid), timeout=15)
                body = ''
                m = re.search(r'<div class="content">([\s\S]*?)</div>', h)
                if m:
                    body = self._clean(m.group(1))
                if not body:
                    body = self._clean(h)
                if not title:
                    mt = re.search(r'<h1[^>]*>(.*?)</h1>', h, re.S)
                    title = _txt(mt.group(1)) if mt else '章节正文'
                if body:
                    payload = {'title': title, 'content': body}
                    self.cache[key] = payload
            if payload:
                return {'parse': 0, 'playUrl': '',
                        'url': 'novel://' + json.dumps(payload, ensure_ascii=False), 'header': ''}
            return {'parse': 0, 'playUrl': '', 'header': '',
                    'url': 'novel://' + json.dumps({'title': title or '章节正文',
                                                    'content': '本章正文没取到，退出重进目录再试。'},
                                                   ensure_ascii=False)}
        except Exception as e:
            return {'parse': 0, 'playUrl': '', 'header': '',
                    'url': 'novel://' + json.dumps({'title': '错误', 'content': '加载异常：%s' % e},
                                                   ensure_ascii=False)}

    def _clean(self, raw):
        paras = re.findall(r'<p[^>]*>([\s\S]*?)</p>', raw, re.S)
        if not paras:
            paras = re.split(r'<br\s*/?>', raw)
        lines = []
        for p in paras:
            s = _txt(p).strip()
            if not s:
                continue
            if any(j in s for j in JUNK):
                continue
            lines.append('　　' + s)
        return '\n'.join(lines)

    def localProxy(self, params):
        pass
