# -*- coding: utf-8 -*-
"""豆瓣·官方（rexxar 公开接口）——榜单 / 搜索 / 条目资料，不含片源。

接口（只用豆瓣官方 m.douban.com rexxar，不登录、不代理）：
  榜单  https://m.douban.com/rexxar/api/v2/subject_collection/<key>/items?start=&count=
  搜索  https://m.douban.com/rexxar/api/v2/search?q=&type=
  详情  https://m.douban.com/rexxar/api/v2/<movie|tv>/<id>

分类/搜索出卡，详情给评分、导演、主演、类型、地区、年份、片长和简介。
本源自带播放线路为空：它是资料/榜单入口，播放交给稀饭、四平台等资源站。
"""
import json
import re
import sys
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as _Base
except Exception:
    class _Base(object):
        def init(self, extend=''):
            pass

NAME = '豆瓣·官方'
UA = ('Mozilla/5.0 (Linux; Android 13; V2049A Build/TP1A.220624.014; wv) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/120.0.0.0 Mobile Safari/537.36')
REF = 'https://m.douban.com/'
API = 'https://m.douban.com/rexxar/api/v2'

# 内置片源（ext 没配也生效）：第一个是主源不加前缀，后面加「源名·」前缀
_RAW = 'https://gh-proxy.org/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/'
DEFAULT_RES = [
    _RAW + 'four_in_one5.py?v=1490',          # xmb79 的四平台合体：腾讯/爱奇艺/优酷/芒果线路
    _RAW + 'mino_tv.py?v=3',
]

# 分类：type_id -> (集合 key, 是否电影)
CATS = [
    ('tv_airing', '正在更新·最新集', 'airing', 0),
    ('mv_year', '电影·按年份/平台', 'recommend', 1),
    ('tv_year', '剧集·按年份/平台', 'recommend', 0),
    ('mv_hot', '实时热门电影', 'movie_real_time_hotest', 1),
    ('mv_now', '正在热映', 'movie_showing', 1),
    ('mv_soon', '即将上映', 'movie_soon', 1),
    ('mv_top250', 'TOP250', 'movie_top250', 1),
    ('tv_hot', '热门剧集', 'tv_hot', 0),
    ('tv_cn', '华语口碑剧集榜', 'tv_chinese_best_weekly', 0),
    ('tv_global', '全球口碑剧集榜', 'tv_global_best_weekly', 0),
    ('tv_show', '热门综艺', 'tv_variety_show', 0),
]
CAT_MAP = {c[0]: c for c in CATS}


UPD_KEYS = ('tv_hot', 'tv_domestic', 'tv_animation')


def _is_upd(it):
    return '更新' in str(it.get('episodes_info') or '')


def _ep_num(it):
    m = re.search(r'(\d+)', str(it.get('episodes_info') or ''))
    return int(m.group(1)) if m else 0


def _upd_first(items):
    """更新中的条目排前面（稳定排序，同组内保持豆瓣原序）。"""
    return sorted(items, key=lambda x: 0 if _is_upd(x) else 1)


_cache = {}


_last = [0.0]


def _get(url, ttl=300, tries=3):
    # 带缓存 + 请求间隔 + 403/429/5xx 退避重试（豆瓣对高频请求限流）
    now = __import__('time').time()
    hit = _cache.get(url)
    if hit and now - hit[0] < ttl:
        return hit[1]
    data = None
    for i in range(max(1, tries)):
        gap = 0.35 - (__import__('time').time() - _last[0])
        if gap > 0:
            __import__('time').sleep(gap)
        req = urllib.request.Request(url, headers={
            'User-Agent': UA, 'Referer': REF, 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode('utf-8', 'replace')
            data = json.loads(raw or '{}')
            _last[0] = __import__('time').time()
            break
        except Exception as e:
            _last[0] = __import__('time').time()
            code = getattr(e, 'code', 0)
            if code in (403, 429, 500, 502, 503) and i < tries - 1:
                __import__('time').sleep(1.2 * (i + 1))
                continue
            raise
    if data is None:
        raise RuntimeError('empty response')
    _cache[url] = (__import__('time').time(), data)
    if len(_cache) > 120:
        for k in list(_cache)[:40]:
            _cache.pop(k, None)
    return data


def _num(v):
    try:
        return float(v)
    except Exception:
        return 0.0


def _clean(t):
    return re.sub(r'[\x00-\x1f\x7f]', '', str(t or '')).strip()


def _pick_pic(v):
    # 豆瓣图片字段形态：字符串 / {url:..} / {large:..,normal:..}
    for _ in range(3):
        if isinstance(v, str):
            return v
        if isinstance(v, dict):
            nxt = ''
            for k in ('url', 'large', 'normal', 'medium', 'raw', 'small'):
                if v.get(k):
                    nxt = v.get(k)
                    break
            if not nxt:
                return ''
            v = nxt
            continue
        return ''
    return ''


def _cover(item):
    if not isinstance(item, dict):
        return ''
    for key in ('cover', 'cover_url', 'pic', 'cover_img', 'img', 'image'):
        got = _pick_pic(item.get(key))
        if got:
            return got if got.startswith('http') else ('https:' + got if got.startswith('//') else '')
    return ''



def _call_timeout(fn, seconds):
    # 单源取线路加时间上限，慢源直接放弃，别把详情页拖死
    box = {}

    def _run():
        try:
            box['v'] = fn()
        except Exception as e:
            box['e'] = e

    th = __import__('threading').Thread(target=_run)
    th.daemon = True
    th.start()
    th.join(seconds)
    return box.get('v')


VENDORS = [
    ('tencent', '腾讯视频'), ('qq', '腾讯视频'), ('iqiyi', '爱奇艺'), ('youku', '优酷'),
    ('mgtv', '芒果TV'), ('migu', '咪咕视频'), ('bilibili', '哔哩哔哩'), ('netflix', 'Netflix'),
    ('sohu', '搜狐视频'), ('pptv', 'PP视频'), ('wasu', '华数TV'), ('le', '乐视视频'),
]
PLAT_NAMES = ['腾讯视频', '爱奇艺', '优酷', '咪咕视频', '哔哩哔哩']
YEARS = ['2027', '2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019']


def _year_of(item):
    y = str(item.get('year') or '').strip()
    if y[:4].isdigit():
        return y[:4]
    m = re.search(r'(19|20)\d{2}', str(item.get('card_subtitle') or ''))
    return m.group(0) if m else ''


def _plats_of(item):
    out = []
    for u in (item.get('vendor_icons') or []):
        base = str(u).rsplit('/', 1)[-1].lower()
        for k, name in VENDORS:
            if k in base:
                if name not in out:
                    out.append(name)
                break
    return out


def _norm_name(t):
    t = _clean(t)
    t = re.sub(r'[（(\[【].*?[）)\]】]', '', t)
    t = re.sub(r'\s*第[一二三四五六七八九十百零\d]+季.*$', '', t)
    t = re.sub(r'\s*(年番|新番|番外篇?)\s*\d*$', '', t)
    t = re.sub(r'[\s·:：\-—_]+', '', t)
    return t


def _ratio(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.9
    sa, sb = set(a), set(b)
    return len(sa & sb) / float(len(sa | sb) or 1)



def _plat_lines_fast(src, title, year, budget=11.0):
    """四平台并行取线，先到先出：budget 内回来的平台立即出线，慢的直接跳过。"""
    g = getattr(src, '_db_g', None)
    if not isinstance(g, dict):
        return None
    _obj, _score = g.get('_obj'), g.get('_name_score')
    _names, _seg = g.get('_NAMES'), g.get('_tag_seg')
    if not (_obj and _score and _names and _seg):
        return None
    got = []

    def _one(t):
        try:
            o = _obj(t)
            if not o:
                return
            r = o.searchContent(title, True) or {}
            best, bs = None, 0.0
            for v in (r.get('list') or [])[:12]:
                sc = _score(title, v.get('vod_name') or '')
                if sc > bs:
                    best, bs = v, sc
            if not best or bs < 0.45:
                return
            d = o.detailContent([best.get('vod_id')]) or {}
            it = (d.get('list') or [{}])[0]
            pf = [x.strip() for x in str(it.get('vod_play_from') or '').split('$$$') if x.strip()]
            pu = str(it.get('vod_play_url') or '').split('$$$')
            lines = []
            for i in range(min(len(pf), len(pu))):
                if not pu[i].strip():
                    continue
                segs = [x for x in pu[i].split('#') if x.strip()]
                if not segs:
                    continue
                lines.append(('%s·%s' % (_names.get(t, t), pf[i]),
                              '#'.join(_seg(x, t) for x in segs)))
            if lines:
                got.append((t, lines))
        except Exception:
            pass

    ths = []
    for t in ('tx', 'iq', 'yk', 'mg'):
        th = __import__('threading').Thread(target=_one, args=(t,))
        th.daemon = True
        th.start()
        ths.append(th)
    end = __import__('time').time() + budget
    for th in ths:
        left = end - __import__('time').time()
        if left <= 0:
            break
        th.join(left)
    out = []
    for t in ('tx', 'iq', 'yk', 'mg'):
        for tt, lines in got:
            if tt == t:
                out.extend(lines)
                break
    return out


def _ep_count(d):
    """详情里取集数：episodes_count 优先，其次 episodes_info / 总集数"""
    try:
        n = d.get('episodes_count')
        if n and str(n).isdigit() and int(n) > 0:
            return '全%s集' % int(n)
        s = str(d.get('episodes_info') or '').strip()
        if s:
            return s
    except Exception:
        pass
    return ''


def _remark(rating, eps=''):
    bits = []
    if rating:
        bits.append('%.1f分' % rating)
    if eps:
        bits.append(eps)
    return ' · '.join(bits) if bits else '豆瓣'



ABS = 'https://movie.douban.com/j/subject_abstract?subject_id='
_abs_cache = {}


def _abs_ep(sid, title=''):
    """按豆瓣 id 查 subject_abstract，取总集数 -> 共N集（电影 is_tv=False 直接空）。"""
    sid = str(sid or '')
    if sid in _abs_cache:
        return _abs_cache[sid]
    out = ''
    try:
        req = urllib.request.Request(ABS + sid, headers={
            'User-Agent': UA, 'Referer': 'https://movie.douban.com/subject/%s/' % sid,
            'Accept': 'application/json'})
        for _try in range(2):
            __import__('time').sleep(0.08)
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    d = json.loads(resp.read().decode('utf-8', 'replace') or '{}')
                break
            except Exception as e2:
                if _try == 0 and getattr(e2, 'code', 0) in (403, 429):
                    __import__('time').sleep(1.2)
                    continue
                raise
        subj = d.get('subject') or {}
        n = str(subj.get('episodes_count') or '').strip()
        is_tv = subj.get('is_tv')
        if is_tv and n.isdigit() and int(n) > 0:
            out = '共%s集' % int(n)
    except Exception:
        out = ''
    if not out and title:
        out = _sug_ep(title, sid)
    _abs_cache[sid] = out
    if len(_abs_cache) > 600:
        for k in list(_abs_cache)[:200]:
            _abs_cache.pop(k, None)
    return out


SUG = 'https://movie.douban.com/j/subject_suggest?q='
_ep_cache = {}


def _sug_ep(title, sid):
    """按标题查豆瓣 suggest，id 对得上才取总集数 -> 共N集。"""
    title = (title or '').strip()
    sid = str(sid or '')
    if not title or not sid.isdigit():
        return ''
    key = sid + '|' + title
    if key in _ep_cache:
        return _ep_cache[key]
    out = ''
    try:
        url = SUG + urllib.parse.quote(title)
        req = urllib.request.Request(url, headers={
            'User-Agent': UA, 'Referer': 'https://movie.douban.com/',
            'Accept': 'application/json'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            rows = json.loads(resp.read().decode('utf-8', 'replace') or '[]')
        if isinstance(rows, list):
            for r in rows:
                if not isinstance(r, dict) or str(r.get('id') or '') != sid:
                    continue
                ep = str(r.get('episode') or '').strip()
                if ep.isdigit() and int(ep) > 0:
                    out = '共%s集' % int(ep)
                break
    except Exception:
        out = ''
    _ep_cache[key] = out
    if len(_ep_cache) > 600:
        for k in list(_ep_cache)[:200]:
            _ep_cache.pop(k, None)
    return out


def _fill_eps(items):
    """给没带 episodes_info 的剧集条目补总集数（并发 8，只打 tv）。"""
    need = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        t = it.get('target') if isinstance(it.get('target'), dict) else it
        if str(t.get('type') or '') == 'movie':
            continue          # 明确是电影就不查；搜索接口不带 type，一律补
        if _clean(t.get('episodes_info')):
            continue
        if not str(t.get('id') or '').isdigit() or not t.get('title'):
            continue
        need.append(t)
    if not need:
        return
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4) as ex:
            res = list(ex.map(
                lambda x: (x, _abs_ep(x.get('id'), _clean(x.get('title')))), need))
        for t, ep in res:
            if ep:
                t['_ep_fill'] = ep
    except Exception:
        for t in need:
            ep = _abs_ep(t.get('id'), _clean(t.get('title')))
            if ep:
                t['_ep_fill'] = ep


def _card(item):
    """榜单/搜索结果 -> TVBox 卡片。"""
    target = item.get('target') if isinstance(item.get('target'), dict) else None
    it = target or item
    sid = str(it.get('id') or '')
    title = _clean(it.get('title'))
    if not sid.isdigit() or not title:
        return None
    kind = str(it.get('type') or 'movie')
    if kind not in ('movie', 'tv'):
        if it.get('type'):
            return None          # doulist/广告/片单之类的卡片，不要
        kind = 'movie'
    bits = []
    rating = it.get('rating') or {}
    score = _num(rating.get('value'))
    if score:
        bits.append('%.1f分' % score)
    _epi = _clean(it.get('episodes_info')) or _clean(it.get('_ep_fill'))
    if _epi:
        bits.append(_epi)          # 集数：更新至10集 / 全40集 / 共12集
    info = _clean(it.get('info')) or _clean(it.get('card_subtitle'))
    if info:
        parts = [x.strip() for x in info.split('/') if x.strip()]
        if len(parts) >= 2:
            bits.append('/'.join(parts[:3]))
        else:
            bits.append(info[:40])
    return {
        'vod_id': '%s:%s' % (kind, sid),
        'vod_name': title,
        'vod_pic': _cover(it),
        'vod_remarks': ' · '.join(bits)[:60],
    }


class Spider(_Base):
    def __init__(self):
        self.extend = ''

    def getName(self):
        return NAME

    def init(self, extend=''):
        self.extend = extend or ''

    def homeContent(self, filter):
        classes = [{'type_id': c[0], 'type_name': c[1]} for c in CATS]
        classes.append({'type_id': 'mv_search', 'type_name': '搜索说明'})
        out = {'class': classes}
        # 分类筛选：年份 + 播出平台
        year_vals = ([{'n': '全部', 'v': ''}] + [{'n': y + '年', 'v': y} for y in YEARS]
                     + [{'n': '2010年代', 'v': '2010s'}, {'n': '2009及更早', 'v': 'old'}])
        plat_vals = ([{'n': '全部平台', 'v': ''}]
                     + [{'n': n, 'v': n} for n in ('腾讯视频', '爱奇艺', '优酷', '芒果TV',
                                                   '咪咕视频', '哔哩哔哩')])
        filts = {}
        for cid, _, _, _ in CATS:
            filts[cid] = [{'key': 'year', 'name': '年份', 'value': year_vals},
                          {'key': 'plat', 'name': '平台', 'value': plat_vals}]
        out['filters'] = filts
        # 只读 homeContent 的壳也要有首页内容：抓两页热门拼一份
        cards = []
        try:
            cards.extend(self._collection('tv_hot', 0, 20, upd_first=True))
            cards.extend(self._collection('tv_domestic', 0, 20, upd_first=True)[:10])
            cards.extend(self._collection('movie_real_time_hotest', 0, 10))
        except Exception:
            cards = []
        if cards:
            out['list'] = cards
        return out

    def homeVideoContent(self):
        try:
            cards = self._collection('tv_hot', 0, 20, upd_first=True)
            cards += self._collection('tv_domestic', 0, 20, upd_first=True)[:10]
            cards += self._collection('movie_real_time_hotest', 0, 12)
        except Exception:
            cards = []
        return {'list': cards}

    def _collection(self, key, start, count, upd_first=False):
        url = '%s/subject_collection/%s/items?start=%d&count=%d' % (API, key, start, count)
        data = _get(url)
        rows = data.get('subject_collection_items') or []
        _fill_eps(rows)
        if upd_first:
            rows = _upd_first(rows)
        cards = []
        for item in rows:
            card = _card(item)
            if card:
                cards.append(card)
        return cards

    def _recommend(self, movie, tags, start, count):
        url = '%s/%s/recommend?refresh=0&start=%d&count=%d&selected_categories=%%7B%%7D&uncollect=false' % (
            API, 'movie' if movie else 'tv', start, count)
        if tags:
            url += '&tags=' + urllib.parse.quote(tags)
        return _get(url, ttl=900)

    def categoryContent(self, tid, pg, filter, extend=None):
        page = max(1, int(pg or 1))
        tid = str(tid)
        cat = CAT_MAP.get(tid)
        if not cat:
            return {'list': [], 'page': page, 'pagecount': page, 'limit': 18, 'total': 0}
        ext = extend if isinstance(extend, dict) else {}
        year = str(ext.get('year') or '').strip()
        plat = str(ext.get('plat') or '').strip()
        if cat[2] == 'airing':
            items = self._airing_items()
            if plat:
                items = [x for x in items if plat in _plats_of(x)]
            total = len(items)
            size = 20
            chunk = items[(page - 1) * size: page * size]
            cards = [c for c in (_card(x) for x in chunk) if c]
            pages = max(1, (total + size - 1) // size)
            return {'list': cards, 'page': page, 'pagecount': pages,
                    'limit': size, 'total': total}
        if cat[2] == 'recommend':
            return self._by_year(page, bool(cat[3]), year, plat)
        items = self._items_all(cat[2])
        if year:
            if year == 'old':
                items = [x for x in items if _year_of(x) and _year_of(x) <= '2018']
            else:
                items = [x for x in items if _year_of(x) == year]
        if plat:
            items = [x for x in items if plat in _plats_of(x)]
        total = len(items)
        size = 18
        chunk = items[(page - 1) * size: page * size]
        _fill_eps(chunk)
        cards = [c for c in (_card(x) for x in chunk) if c]
        pages = max(1, (total + size - 1) // size)
        return {'list': cards, 'page': page, 'pagecount': pages, 'limit': size, 'total': total}

    def _airing_items(self):
        # 正在更新：热门剧集+国产剧+动漫三个集合合成，只留「更新至N集」，集数多的排前
        ck = 'AIRTNG'
        now = __import__('time').time()
        hit = _cache.get(ck)
        if hit and now - hit[0] < 900:
            return hit[1]
        out, seen = [], set()
        for k in UPD_KEYS:
            for it in self._items_all(k):
                sid = str(it.get('id') or '')
                if not sid or sid in seen or not _is_upd(it):
                    continue
                seen.add(sid)
                out.append(it)
        out.sort(key=lambda x: (-_ep_num(x), str(x.get('title') or '')))
        _cache[ck] = (now, out)
        return out

    def _by_year(self, page, movie, year, plat):
        # 分类「按年份」：豆瓣推荐接口按 tags 拉该年份条目，可再按平台过滤
        size = 18
        tags = ''
        if year == 'old':
            tags = '更早'
        elif year == '2010s':
            tags = '2010年代'
        elif year:
            tags = year
        else:
            tags = __import__('time').strftime('%Y')
        skip = (page - 1) * size
        if not plat:
            try:
                d = self._recommend(movie, tags, skip, size)
            except Exception:
                return {'list': [], 'page': page, 'pagecount': page, 'limit': size, 'total': 0}
            rows = d.get('items') or []
            _fill_eps(rows)
            cards = [c for c in (_card(x) for x in rows) if c]
            total = int(d.get('total') or 0)
            pages = max(1, (total + size - 1) // size) if total else page + (1 if len(cards) >= size else 0)
            return {'list': cards, 'page': page, 'pagecount': pages, 'limit': size, 'total': total}
        picked, scan = [], 0
        while scan < 160 and len(picked) < skip + size:
            try:
                d = self._recommend(movie, tags, scan, 50)
            except Exception:
                break
            got = d.get('items') or []
            if not got:
                break
            for x in got:
                if plat in _plats_of(x):
                    picked.append(x)
            scan += len(got)
        chunk = picked[skip: skip + size]
        _fill_eps(chunk)
        cards = [c for c in (_card(x) for x in chunk) if c]
        total = len(picked) if len(picked) < skip + size else (scan if scan < 160 else -1)
        pages = (total + size - 1) // size if total and total > 0 else page + (1 if len(cards) >= size else 0)
        return {'list': cards, 'page': page, 'pagecount': max(1, pages), 'limit': size, 'total': total}

    def _items_all(self, key):
        # 集合最多 250 条：先拿首页，其余页并发补齐（按年份/平台筛选要全量）
        ck = 'ITEMS:' + key
        now = __import__('time').time()
        hit = _cache.get(ck)
        if hit and now - hit[0] < 900:
            return hit[1]
        url = '%s/subject_collection/%s/items?start=%%d&count=50' % (API, key)
        try:
            first = _get(url % 0, ttl=1200)
        except Exception:
            return []
        out = list(first.get('subject_collection_items') or [])
        total = int(first.get('total') or 0)
        limit = min(total or 250, 250)
        starts = list(range(len(out), limit, 50))

        def _fetch(st):
            try:
                d = _get(url % st, ttl=1200)
                return d.get('subject_collection_items') or []
            except Exception:
                return []

        if starts:
            try:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=5) as ex:
                    for chunk in ex.map(_fetch, starts):
                        out.extend(chunk)
            except Exception:
                for st in starts:
                    out.extend(_fetch(st))
            # 页内抖动会少条目，按已拿数量补齐
            for _ in range(3):
                if len(out) >= limit:
                    break
                more = _fetch(len(out))
                if not more:
                    break
                out.extend(more)
        seen, uniq = set(), []
        for x in out:
            sid = str(x.get('id') or '')
            if sid and sid in seen:
                continue
            if sid:
                seen.add(sid)
            uniq.append(x)
        _cache[ck] = (now, uniq)
        return uniq

    def searchContent(self, key, quick=False, pg='1'):
        word = _clean(key)
        if not word:
            return {'list': []}
        page = max(1, int(pg or 1))
        start = (page - 1) * 20
        url = '%s/search/subjects?q=%s&type=movie&start=%d&count=20' % (
            API, urllib.parse.quote(word), start)
        try:
            data = _get(url, ttl=120)
        except Exception:
            return {'list': [], 'page': page, 'pagecount': page, 'limit': 0, 'total': 0}
        box = data.get('subjects') or {}
        rows = box.get('items') or []
        _fill_eps(rows)
        cards = []
        for row in rows:
            target = row.get('target') if isinstance(row.get('target'), dict) else row
            sid = str(target.get('id') or '')
            title = _clean(target.get('title'))
            if not sid.isdigit() or not title:
                continue
            kind = str(target.get('type') or 'movie')
            if kind not in ('movie', 'tv'):
                kind = 'movie'
            bits = []
            score = _num((target.get('rating') or {}).get('value'))
            if score:
                bits.append('%.1f分' % score)
            _epi = _clean(target.get('episodes_info')) or _clean(target.get('_ep_fill'))
            if _epi:
                bits.append(_epi)      # 搜索结果也标上集数
            sub = _clean(target.get('card_subtitle'))
            if sub:
                bits.append(sub[:36])
            cards.append({'vod_id': '%s:%s' % (kind, sid), 'vod_name': title,
                          'vod_pic': _cover(target),
                          'vod_remarks': ' · '.join(bits)[:60]})
        total = int(box.get('total') or 0)
        pages = max(1, (total + 19) // 20) if total else page + (1 if len(cards) >= 20 else 0)
        return {'list': cards, 'page': page, 'pagecount': pages, 'limit': 20, 'total': total}

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        m = re.match(r'(movie|tv):(\d+)$', str(raw or ''))
        if not m:
            return {'list': []}
        kind, sid = m.group(1), m.group(2)
        d = None
        for k in (kind, 'tv' if kind == 'movie' else 'movie'):
            try:
                d = _get('%s/%s/%s' % (API, k, sid), ttl=1800)
                if d and d.get('title'):
                    kind = k
                    break
                d = None
            except Exception:
                d = None
        if not d:
            return {'list': []}
        title = _clean(d.get('title'))
        ckd = 'DBDET:%s:%s' % (kind, sid)
        hitd = _cache.get(ckd)
        if hitd and __import__('time').time() - hitd[0] < 900:
            return hitd[1]
        rating = _num((d.get('rating') or {}).get('value'))
        genres = '/'.join([_clean(x) for x in (d.get('genres') or []) if _clean(x)])
        directors = '/'.join([_clean(x.get('name')) for x in (d.get('directors') or [])][:3])
        actors = '/'.join([_clean(x.get('name')) for x in (d.get('actors') or [])][:8])
        countries = '/'.join([_clean(x) for x in (d.get('countries') or []) if _clean(x)])
        year = _clean(d.get('year'))
        durations = d.get('durations') or []
        pubdates = d.get('pubdate') or []
        intro = _clean(d.get('intro'))
        lines = []
        if rating:
            lines.append('豆瓣评分：%.1f（%s 人评价）' % (rating, (d.get('rating') or {}).get('count') or 0))
        if directors:
            lines.append('导演：' + directors)
        if actors:
            lines.append('主演：' + actors)
        if genres:
            lines.append('类型：' + genres)
        if countries or year:
            lines.append('地区/年份：%s %s' % (countries, year))
        if durations:
            lines.append('片长：' + '/'.join([_clean(x) for x in durations][:2]))
        if pubdates:
            lines.append('上映：' + '/'.join([_clean(x) for x in pubdates][:2]))
        if intro:
            lines.append('')
            lines.append(intro[:1200])
        play_from, play_url, res_note = '', '', ''
        merged, notes = [], []
        key = _norm_name(title)

        def _lines_of(src, tag):
            out = []

            if hasattr(src, '_plat_lines'):   # 四平台合体：按剧名取腾讯/爱奇艺/优酷/芒果线路
                ck = 'PLAT:%s|%s' % (title, year or '')
                hitp = _cache.get(ck)
                nowp = __import__('time').time()
                if hitp and nowp - hitp[0] < 1800:
                    got = hitp[1]
                else:
                    got = []

                    def _workp():
                        try:
                            full = _plat_lines_fast(src, title, year or '', 10.0)
                            if full is None:
                                full = src._plat_lines(title, year or '') or []
                        except Exception:
                            full = []
                        got.extend(full)
                        if full:      # 空结果不缓存，下次重试
                            _cache[ck] = (__import__('time').time(), list(full))
                    _call_timeout(_workp, 14)     # 14 秒内已经到手的先出，其余的留给下次
                for nm, seg in got:
                    nm = _clean(nm)
                    if nm and seg:
                        out.append((((tag + '·') if tag else '') + nm, seg))
                return out

            def _work():
                cands = []
                for w in (key, title):
                    if not w:
                        continue
                    ck = 'RESQ:%s|%s' % (id(src), w)
                    now = __import__('time').time()
                    hitq = _cache.get(ck)
                    if hitq and now - hitq[0] < 600:
                        lst = hitq[1]
                    else:
                        try:
                            lst = (src.searchContent(w, False, '1') or {}).get('list') or []
                        except Exception:
                            lst = []
                        _cache[ck] = (now, lst)
                    if lst:
                        cands = lst
                        break
                best, pick = 0.0, None
                for c in cands[:12]:
                    rr = _ratio(key, _norm_name(c.get('vod_name')))
                    if rr > best:
                        best, pick = rr, c
                if not pick or best < 0.55:
                    return
                ckd = 'RESD:%s|%s' % (id(src), pick.get('vod_id'))
                nowd = __import__('time').time()
                hitd = _cache.get(ckd)
                if hitd and nowd - hitd[0] < 600:
                    rd = hitd[1]
                else:
                    try:
                        rd = (src.detailContent([pick.get('vod_id')]) or {}).get('list') or []
                    except Exception:
                        rd = []
                    _cache[ckd] = (nowd, rd)
                if not rd:
                    return
                froms = str(rd[0].get('vod_play_from') or '').split('$$$')
                urls = str(rd[0].get('vod_play_url') or '').split('$$$')
                for i, nm in enumerate(froms):
                    nm = _clean(nm)
                    eu = urls[i] if i < len(urls) else ''
                    if not nm or not eu:
                        continue
                    out.append((((tag + '·') if tag else '') + nm, eu))
                if out:
                    out.append(('__note__', '%s《%s》' % (tag or _clean(getattr(src, 'getName', lambda: '资源站')()), _clean(rd[0].get('vod_name')))))

            _call_timeout(_work, 26)
            return out

        pairs = []
        try:
            pairs = self._sources()
        except Exception:
            pairs = []
        if title:
            def _one_pair(pair):
                tag, src = pair
                try:
                    return tag, _lines_of(src, tag)
                except Exception:
                    return tag, []

            got_all = []
            try:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=3) as ex:
                    got_all = list(ex.map(_one_pair, pairs))
            except Exception:
                got_all = [_one_pair(x) for x in pairs]
            for _t, got in got_all:
                for nm, eu in got:
                    if nm == '__note__':
                        notes.append(eu)
                    else:
                        merged.append((nm, eu))
        if merged:
            # 每个平台只留第一条（优先带【推荐】的），线路面板不堆一堆
            first_of = {}
            for nm, eu in merged:
                plat = nm.split('·')[0]
                hitp = first_of.get(plat)
                if hitp is None or ('推荐' in nm and '推荐' not in hitp[0]):
                    if hitp is None or '推荐' in nm:
                        first_of[plat] = (nm, eu)
            merged = list(first_of.values())
            merged.sort(key=lambda x: 0 if '推荐' in x[0] else 1)
            play_from = '$$$'.join([x[0] for x in merged])
            play_url = '$$$'.join([x[1] for x in merged])
            res_note = '片源：' + '、'.join(notes)
        lines.append('')
        if play_from and play_url:
            lines.append('（%s；豆瓣这边只出资料，播放走该片源。）' % res_note)
        else:
            lines.append('（本条目为豆瓣官方资料，不含片源；播放请在稀饭聚合、四平台合体等资源站搜同名。）')
        _ret = {'list': [{
            'vod_id': '%s:%s' % (kind, sid),
            'vod_name': title or ('豆瓣条目 %s' % sid),
            'vod_pic': _cover(d),
            'vod_year': year,
            'vod_area': countries,
            'vod_actor': actors,
            'vod_director': directors,
            'vod_content': '\n'.join(lines),
            'vod_remarks': _remark(rating, _ep_count(d)),
            'vod_play_from': play_from,
            'vod_play_url': play_url,
        }]}
        _cache[ckd] = (__import__('time').time(), _ret)
        return _ret

    def _res_urls(self):
        # ext 里给资源站 py 地址，可单个、可用列表挂多个（第一个为主源，其余线路加前缀区分）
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
            for k in ('res', 'resources', 'source', 'src', 'extra', 'mino', 'res2', 'sources'):
                if d.get(k):
                    _take(d.get(k))

        ext = self.extend
        if isinstance(ext, dict):
            _scan(ext)
            if not urls:
                ext = ext.get('ext') or ''
        if not urls and isinstance(ext, str):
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
        if not urls:
            # 壳没把 ext 传进来时也用内置片源，保证详情一定有线路
            urls = list(DEFAULT_RES)
        out, seen = [], set()
        for u in urls:
            if u not in seen:
                seen.add(u)
                out.append(u)
        return out

    def _sources(self):
        # 返回 [(前缀, 源实例)]：第一个源不加前缀（主源），后面用短名做前缀防重名
        out = []
        for i, u in enumerate(self._res_urls()):
            try:
                sp = self._load_res(u)
            except Exception:
                continue
            if sp is None:
                continue
            tag = ''
            if i > 0:
                nm = _clean(getattr(sp, 'getName', lambda: '')())
                tag = re.sub(r'[^0-9A-Za-z\u4e00-\u9fa5]', '', nm)[:6] or ('S%d' % i)
                if tag in [t for t, _ in out]:
                    tag = '%s%d' % (tag, i)
            out.append((tag, sp))
        return out

    def _load_res(self, url):
        ck = 'RES:' + url
        now = __import__('time').time()
        hit = _cache.get(ck)
        if hit and now - hit[0] < 21600 and hit[1]:
            return hit[1]
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode('utf-8', 'replace')
        g = {'__name__': 'db_res'}
        exec(compile(raw, 'db_res.py', 'exec'), g)
        cls = g.get('Spider') or g.get('spider')
        sp = cls()
        try:
            sp.init('')
        except Exception:
            pass
        try:
            sp._db_g = g          # 留着模块全局，方便直接调它的平台子源
        except Exception:
            pass
        _cache[ck] = (now, sp)
        return sp

    def _res(self):
        srcs = self._sources()
        return srcs[0][1] if srcs else None

    def playerContent(self, flag, id, vipFlags=None):
        res, flag2 = None, flag
        try:
            srcs = self._sources()
        except Exception:
            srcs = []
        for tag, sp in srcs:
            if tag and str(flag or '').startswith(tag + '·'):
                res, flag2 = sp, str(flag)[len(tag) + 1:]
                break
        if res is None and srcs:
            res = srcs[0][1]
        if res is not None:
            try:
                return res.playerContent(flag2, id, vipFlags)
            except TypeError:
                try:
                    return res.playerContent(flag2, id)
                except Exception:
                    pass
            except Exception:
                pass
        # 没有片源：明确返回空地址，不让壳去猜解析
        return {'parse': 0, 'jx': 0, 'url': '', 'header': {}}

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False
