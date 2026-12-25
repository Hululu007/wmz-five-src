# coding=utf-8
"""豆瓣·官方条目 + 四平台直取播放
接口走 frodo.douban.com rexxar（微信小程序通道，免登录）：
  搜索   /rexxar/api/v2/search/weixin?q=&start=&count=&apikey=
  推荐   /rexxar/api/v2/{movie|tv}/recommend?tags=&sort=&start=&count=&apikey=
  榜单   /rexxar/api/v2/subject_collection/<key>/items?start=&count=&apikey=
  条目   /rexxar/api/v2/{movie|tv}/<id>?apikey=
播放：拿豆瓣标题去四平台合体 / MINO 搜同名剧，直取各自真实播放地址，不返回解析占位。
"""
import json
import re
import time
import difflib
import urllib.parse
import urllib.request

API = 'https://frodo.douban.com/rexxar/api/v2'
KEY = '0ac44ae016490db2204ce0a042db2916'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/53.0.2785.143 Safari/537.36 MicroMessenger/7.0.9.501 NetType/WIFI '
      'MiniProgramEnv/Windows WindowsWechat')
REF = 'https://servicewechat.com/wx2f9b06c1de1ccfca/84/page-frame.html'
UA2 = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
       'Chrome/158.0.0.0 Safari/537.36')

DEFAULT_RES = [
    'https://gh-proxy.org/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/four_in_one.py?v=1486&k=tqP',
    'https://gh-proxy.org/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/mino_tv.py?v=3',
]

_CLS = [
    ('6', '电影·推荐', 'm||U'),
    ('7', '电影·喜剧', 'm|喜剧|U'),
    ('8', '电影·烧脑', 'm|烧脑|U'),
    ('1', '剧集·国产剧', 't|国产剧|U'),
    ('2', '剧集·推理', 't|推理|U'),
    ('3', '剧集·家庭', 't|家庭|U'),
    ('4', '综艺', 't|综艺|U'),
    ('5', '动画', 't|动画|U'),
    ('9', '纪录片', 't|纪录片|U'),
    ('10', '热门剧集榜', 'c|tv_hot'),
    ('11', '正在热映', 'c|movie_showing'),
    ('12', '电影Top250', 'c|movie_top250'),
]

_cache = {}


def _get(url, ttl=600, tries=2, ua=None):
    ck = 'G:' + url
    now = time.time()
    hit = _cache.get(ck)
    if hit and now - hit[0] < ttl:
        return hit[1]
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': ua or UA,
                'Referer': REF,
                'Accept': 'application/json, text/plain, */*',
            })
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode('utf-8', 'replace')
            j = json.loads(raw)
            _cache[ck] = (now, j)
            return j
        except Exception:
            time.sleep(0.3)
    return None


def _clean(t):
    t = re.sub(r'<[^>]+>', '', str(t or ''))
    t = t.replace('&nbsp;', ' ').replace('&amp;', '&')
    return re.sub(r'\s+', ' ', t).strip()


def _v5(r):
    try:
        return float(r)
    except Exception:
        return 0.0


def _sub(obj, kind=''):
    """把 collection / recommend / search 条目解析成 vod"""
    if not isinstance(obj, dict):
        return None
    sid = obj.get('id')
    title = _clean(obj.get('title'))
    if not sid or not title:
        return None
    pic = ''
    cov = obj.get('cover')
    if isinstance(cov, dict):
        pic = cov.get('url') or ''
    if not pic:
        pic = obj.get('cover_url') or ''
    if not pic:
        p = obj.get('pic')
        if isinstance(p, dict):
            pic = p.get('large') or p.get('normal') or p.get('small') or ''
    rating = obj.get('rating')
    rv = _v5(rating.get('value')) if isinstance(rating, dict) else 0.0
    sub = _clean(obj.get('card_subtitle'))
    year = str(obj.get('year') or '')
    if not year and sub:
        m = re.match(r'^(\d{4})', sub)
        if m:
            year = m.group(1)
    uri = obj.get('uri') or ''
    m = re.search(r'douban\.com/(movie|tv)/', uri)
    tp = m.group(1) if m else (obj.get('type') if obj.get('type') in ('movie', 'tv') else kind)
    remarks = ('%.1f分' % rv) if rv else '豆瓣'
    if year:
        remarks += ' · ' + year
    return {
        'vod_id': (tp or 'movie') + '|' + str(sid),
        'vod_name': title,
        'vod_pic': pic,
        'vod_remarks': remarks,
        'vod_year': year,
        'vod_content': '',
    }


def _ratio(a, b):
    a = re.sub(r'[^0-9A-Za-z\u4e00-\u9fa5]', '', str(a or '')).lower()
    b = re.sub(r'[^0-9A-Za-z\u4e00-\u9fa5]', '', str(b or '')).lower()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.85
    return difflib.SequenceMatcher(None, a, b).ratio()


def _name_cands(t):
    t = _clean(t)
    out = [t]
    base = re.sub(r'\s*(第[0-9一二三四五六七八九十]+季|Season\s*\d+|第[0-9一二三四五六七八九十]+部)', '', t).strip()
    if base and base != t:
        out.append(base)
        m = re.search(r'第([0-9一二三四五六七八九十]+)季', t)
        if m:
            out.append('%s第%s季' % (base, m.group(1)))
            out.append('%s %s' % (base, m.group(1)))
    b2 = re.sub(r'[:：].*$', '', t).strip()
    if b2 and b2 not in out:
        out.append(b2)
    seen, res = set(), []
    for x in out:
        if x and x not in seen:
            seen.add(x)
            res.append(x)
    return res


class Spider(object):
    def __init__(self):
        self.extend = ''

    def getName(self):
        return '豆瓣'

    def init(self, extend=''):
        self.extend = extend or ''

    # ---------- 首页 / 分类 ----------
    def homeContent(self, filter):
        return {
            'class': [{'type_id': c[2], 'type_name': c[1]} for c in _CLS],
            'filters': {},
        }

    def homeVideoContent(self):
        j = _get('%s/subject_collection/tv_hot/items?start=0&count=20&apikey=%s' % (API, KEY))
        items = (j or {}).get('subject_collection_items') or []
        return {'list': [v for v in (_sub(x, 'tv') for x in items) if v]}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        start = (pg - 1) * 20
        tid = str(tid or '')
        items, total = [], 0
        if tid.startswith('c|'):
            key = tid[2:]
            j = _get('%s/subject_collection/%s/items?start=%d&count=20&apikey=%s'
                     % (API, key, start, KEY))
            items = (j or {}).get('subject_collection_items') or []
            total = (j or {}).get('total') or 0
        else:
            p = tid.split('|')
            kind = 'movie' if p and p[0] == 'm' else 'tv'
            tags = p[1] if len(p) > 1 else ''
            sort = p[2] if len(p) > 2 else 'T'
            j = _get('%s/%s/recommend?tags=%s&sort=%s&start=%d&count=20&apikey=%s'
                     % (API, kind, urllib.parse.quote(tags), sort, start, KEY))
            items = (j or {}).get('items') or []
            total = (j or {}).get('total') or 0
        lst = [v for v in (_sub(x, 'movie' if tid.startswith('m|') else 'tv') for x in items) if v]
        pagecount = max(1, int((total + 19) / 20)) if total else (pg + 1)
        return {'list': lst, 'page': pg, 'pagecount': pagecount, 'limit': 20, 'total': total or len(lst)}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick=False, pg='1'):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        start = (pg - 1) * 20
        j = _get('%s/search/weixin?q=%s&start=%d&count=20&apikey=%s'
                 % (API, urllib.parse.quote(_clean(key)), start, KEY), ttl=300)
        out = []
        for it in (j or {}).get('items') or []:
            if it.get('layout') != 'subject':
                continue
            v = _sub(it.get('target') or {}, '')
            if v:
                out.append(v)
        return {'list': out, 'page': pg}

    # ---------- 详情 ----------
    def detailContent(self, ids):
        raw = str(ids[0] if ids else '')
        kind, sid = ('movie', raw)
        if '|' in raw:
            kind, sid = raw.split('|', 1)
        if kind not in ('movie', 'tv'):
            kind = 'movie'
        info = _get('%s/%s/%s?apikey=%s' % (API, kind, sid, KEY), ttl=1800)
        if not info or info.get('code') == 404:
            other = 'tv' if kind == 'movie' else 'movie'
            alt = _get('%s/%s/%s?apikey=%s' % (API, other, sid, KEY), ttl=1800)
            if alt and alt.get('title'):
                kind, info = other, alt
        if not info or not info.get('title'):
            return {'list': []}
        title = _clean(info.get('title'))
        rating = info.get('rating') or {}
        rv = _v5(rating.get('value')) if isinstance(rating, dict) else 0.0
        years = info.get('year') or ''
        countries = info.get('countries') or []
        genres = info.get('genres') or []
        directors = [x.get('name') for x in (info.get('directors') or []) if isinstance(x, dict)]
        actors = [x.get('name') for x in (info.get('actors') or []) if isinstance(x, dict)]
        pic = info.get('cover_url') or ''
        if not pic:
            cov = info.get('cover')
            if isinstance(cov, dict):
                pic = cov.get('url') or ''
        intro = _clean(info.get('intro') or '')
        eps = info.get('episodes_count') or 0
        lines = []
        if years:
            lines.append('年份: ' + str(years))
        if countries:
            lines.append('地区: ' + '/'.join(countries))
        if genres:
            lines.append('类型: ' + '/'.join(genres))
        if eps:
            lines.append('集数: %s' % eps)
        if directors:
            lines.append('导演: ' + '/'.join(directors[:3]))
        if actors:
            lines.append('演员: ' + '/'.join(actors[:8]))
        if rv:
            lines.append('豆瓣: %.1f' % rv)
        if intro:
            lines.append('简介: ' + intro)
        frm, purl, tip = self._pick_play(title, str(years), kind)
        if intro:
            lines.append('')
        if tip:
            lines.append(tip)
        return {'list': [{
            'vod_id': raw,
            'vod_name': title,
            'vod_pic': pic,
            'type_name': '/'.join(genres[:3]),
            'vod_year': str(years),
            'vod_area': '/'.join(countries),
            'vod_actor': '/'.join(actors[:8]),
            'vod_director': '/'.join(directors[:3]),
            'vod_content': '\n'.join(lines),
            'vod_remarks': ('%.1f分' % rv) if rv else '豆瓣',
            'vod_play_from': frm,
            'vod_play_url': purl,
        }]}

    def _pick_play(self, title, year, kind):
        cands = _name_cands(title)
        srcs = self._sources()
        frm, purl, notes = [], [], []
        for tag, sp in srcs:
            best = None
            for nm in cands[:3]:
                try:
                    r = sp.searchContent(nm, True)
                except Exception:
                    continue
                for v in (r.get('list') or [])[:10]:
                    sc = _ratio(title, v.get('vod_name'))
                    vy = str(v.get('vod_year') or '')[:4]
                    if year and vy and vy == year[:4]:
                        sc += 0.2
                    if best is None or sc > best[0]:
                        best = (sc, v)
                if best and best[0] >= 0.95:
                    break
            if not best or best[0] < 0.45:
                notes.append('%s: 未匹配到同名剧' % tag)
                continue
            v = best[1]
            try:
                d = sp.detailContent([v['vod_id']])
                one = (d.get('list') or [{}])[0]
            except Exception:
                notes.append('%s: 详情失败' % tag)
                continue
            pf = one.get('vod_play_from') or ''
            pu = one.get('vod_play_url') or ''
            if not pu:
                notes.append('%s: %s 无播放地址' % (tag, v.get('vod_name')))
                continue
            frm.append('$$$'.join('%s·%s' % (tag, x) for x in pf.split('$$$') if x))
            purl.append(pu)
        if not purl:
            return '', '', '提示: 豆瓣只提供条目资料，' + ('；'.join(notes) if notes else '未取到片源')
        return '$$$'.join(frm), '$$$'.join(purl), ''

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags=None):
        flag = str(flag or '')
        srcs = self._sources()
        if not srcs:
            return {'parse': 1, 'url': id, 'header': ''}
        sp0, f2 = None, flag
        for tag, sp in srcs:
            if flag.startswith(tag + '·'):
                sp0, f2 = sp, flag[len(tag) + 1:]
                break
        if sp0 is None:
            sp0 = srcs[0][1]
            f2 = flag.split('·', 1)[1] if '·' in flag else flag
        try:
            return sp0.playerContent(f2, id, vipFlags)
        except TypeError:
            try:
                return sp0.playerContent(f2, id)
            except Exception:
                pass
        except Exception:
            pass
        return {'parse': 1, 'url': id, 'header': ''}

    def isVideoFormat(self, url):
        return bool(url) and ('.m3u8' in url or '.mp4' in url)

    def manualVideoCheck(self):
        return False

    # ---------- 片源加载 ----------
    def _res_urls(self):
        urls = []

        def _take(v):
            if isinstance(v, str) and v.strip():
                urls.append(v.strip())
            elif isinstance(v, (list, tuple)):
                for x in v:
                    if isinstance(x, str) and x.strip():
                        urls.append(x.strip())

        def _scan(d):
            if not isinstance(d, dict):
                return
            for k in ('res', 'resources', 'source', 'src', 'extra', 'mino', 'sources'):
                if d.get(k):
                    _take(d.get(k))

        ext = self.extend
        if isinstance(ext, str) and ext.strip():
            e = ext.strip()
            if e.startswith('{'):
                try:
                    _scan(json.loads(e))
                except Exception:
                    pass
            elif e.startswith('['):
                try:
                    _take(json.loads(e))
                except Exception:
                    pass
            elif e.startswith('http'):
                urls.append(e)
        elif isinstance(ext, dict):
            _scan(ext)
        if not urls:
            urls = list(DEFAULT_RES)
        out, seen = [], set()
        for u in urls:
            if u not in seen:
                seen.add(u)
                out.append(u)
        return out

    def _load_res(self, url):
        ck = 'RES:' + url
        now = time.time()
        hit = _cache.get(ck)
        if hit and now - hit[0] < 21600 and hit[1]:
            return hit[1]
        req = urllib.request.Request(url, headers={'User-Agent': UA2})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode('utf-8', 'replace')
        g = {'__name__': 'db_res'}
        exec(compile(raw, 'db_res.py', 'exec'), g)
        cls = g.get('Spider') or g.get('spider')
        sp = cls()
        try:
            sp.init('')
        except Exception:
            pass
        _cache[ck] = (now, sp)
        return sp

    def _sources(self):
        ck = 'SRCS'
        now = time.time()
        hit = _cache.get(ck)
        if hit and now - hit[0] < 1800 and hit[1]:
            return hit[1]
        out = []
        for i, u in enumerate(self._res_urls()):
            try:
                sp = self._load_res(u)
            except Exception:
                continue
            if sp is None:
                continue
            tag = '四平台' if i == 0 else ''
            if not tag:
                nm = _clean(getattr(sp, 'getName', lambda: '')())
                tag = re.sub(r'[^0-9A-Za-z\u4e00-\u9fa5]', '', nm)[:6] or ('S%d' % i)
            if tag in [t for t, _ in out]:
                tag = '%s%d' % (tag, i)
            out.append((tag, sp))
        _cache[ck] = (now, out)
        return out
