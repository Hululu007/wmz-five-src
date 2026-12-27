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
import hashlib
import difflib
import urllib.parse
import urllib.request
from collections import Counter
import threading
try:
    from concurrent.futures import ThreadPoolExecutor, wait as _fw
except Exception:
    ThreadPoolExecutor = None
    _fw = None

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
_BG = set()
_BG_LOCK = threading.Lock()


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


# ---------------- 详情页线路整理 ----------------
_TAG_WORDS = ('【推荐】', '推荐', '官采', '直链', '备用', '线路')


def _line_clean(name):
    """线路名去噪：删括号里的域名/编码、压空格、限长"""
    s = _clean(name)
    s = re.sub(r'\((?:[^()]*)\)|\（[^（）]*\）|\[[^\[\]]*\]', '', s)
    s = re.sub(r'\s+', ' ', s).strip(' -·|')
    s = re.sub(r'(?i)\b(?:https?|www)\S*', '', s).strip(' -·|')
    # 去掉后面段里重复出现的前缀词：四平台·洛雪·官采蓝光·洛雪4K → 四平台·官采蓝光·洛雪4K
    parts = [p for p in re.split(r'[·・]', s) if p.strip()]
    keep = []
    for i, p in enumerate(parts):
        later = ''.join(parts[i + 1:])
        if len(p) >= 2 and p in later:
            continue
        keep.append(p)
    s = '·'.join(keep[:4])
    if len(s) > 28:
        s = s[:28].rstrip(' -·|')
    return s or _clean(name)[:28]


def _line_family(name):
    """同家族判定：前 3 段相同（不足 3 段取全部）"""
    parts = [p for p in re.split(r'[·・]', name) if p.strip()]
    return '·'.join(parts[:3])


def _line_fp(group):
    """前 3 集地址指纹，用于识别换名同源"""
    eps = [x for x in str(group or '').split('#') if x.strip()]
    toks = []
    for e in eps[:3]:
        u = e.split('$')[-1]
        toks.append(hashlib.md5(u.encode('utf-8', 'replace')).hexdigest()[:10])
    return '|'.join(toks)


def _ep_count(group):
    return len([x for x in str(group or '').split('#') if x.strip()])


def _line_rank(name):
    """真4K > 蓝光 > 1080P/超清/高清 > 其他；同画质里【推荐】靠前"""
    u = name.upper()
    if '4K' in u:
        lv = 0
    elif '蓝光' in name:
        lv = 1
    elif '1080' in u or '超清' in name or '高清' in name:
        lv = 2
    else:
        lv = 3
    return (lv, 0 if '【推荐】' in name else 1)


def _dedup_lines(lines):
    """① 剔空线 ② 集数众数剔截断线 ③ 同家族留集数最多的一条 ④ 同地址指纹去重"""
    lines = [(n, g) for n, g in lines if g and _ep_count(g) > 0]
    cnts = [_ep_count(g) for _, g in lines]
    if cnts:
        mode = Counter(cnts).most_common(1)[0][0]
        if mode >= 10:
            keep = mode * 0.8
            lines = [(n, g) for n, g in lines if _ep_count(g) >= keep]
    fam = {}
    out = []
    for n, g in lines:
        k = _line_family(n)
        c = _ep_count(g)
        if k in fam:
            i = fam[k]
            if c > out[i][2] or (c == out[i][2] and len(n) < len(out[i][0])):
                out[i] = (n, g, c)
            continue
        fam[k] = len(out)
        out.append((n, g, c))
    seen, res = set(), []
    for n, g, c in out:
        fp = _line_fp(g)
        if fp and fp in seen:
            continue
        if fp:
            seen.add(fp)
        res.append((n, g))
    # 同一来源（四平台 / MINO影视 …）聚成一块，块内按画质排，画质好的块在前
    groups = {}
    order = []
    for n, g in res:
        tag = n.split('·')[0]
        if tag not in groups:
            groups[tag] = []
            order.append(tag)
        groups[tag].append((n, g))
    ranked = []
    for tag in order:
        items = sorted(groups[tag], key=lambda x: _line_rank(x[0]))
        ranked.append((_line_rank(min(items, key=lambda x: _line_rank(x[0]))[0]), tag, items))
    ranked.sort(key=lambda x: x[0])
    out = []
    for _, _, items in ranked:
        out.extend(items)
    return out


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

    def _one_src(self, item, cands, title, year):
        """单个源：搜同名剧 → 取详情 → 拆线路，返回 (lines, note)"""
        tag, sp = item
        best = None
        for nm in cands[:2]:
            try:
                r = sp.searchContent(nm, True)
            except Exception:
                continue
            for v in (r.get('list') or [])[:10]:
                sc = _ratio(title, v.get('vod_name'))
                vy = str(v.get('vod_year') or '')[:4]
                if year and vy and vy == str(year)[:4]:
                    sc += 0.2
                if best is None or sc > best[0]:
                    best = (sc, v)
            if best and best[0] >= 0.95:
                break
        if not best or best[0] < 0.45:
            return [], '%s: 未匹配到同名剧' % tag
        v = best[1]
        try:
            d = sp.detailContent([v['vod_id']])
            one = (d.get('list') or [{}])[0]
        except Exception:
            return [], '%s: 详情失败' % tag
        pf = [x for x in str(one.get('vod_play_from') or '').split('$$$') if x.strip()]
        pu = str(one.get('vod_play_url') or '').split('$$$')
        n = min(len(pf), len(pu))
        lines = []
        for i in range(n):
            if _ep_count(pu[i]) > 0:
                lines.append(('%s·%s' % (tag, _line_clean(pf[i])), pu[i]))
        if not lines:
            return [], '%s: %s 无播放地址' % (tag, v.get('vod_name'))
        return lines, ''

    def _merge(self, parts):
        lines, notes = [], []
        for ls, nt in parts:
            lines.extend(ls)
            if nt:
                notes.append(nt)
        return _dedup_lines(lines), notes

    def _bg_fill(self, key, srcs, cands, title, year, done):
        """慢源后台补齐：跑完写进缓存，用户返回再进即见全部线路"""
        try:
            parts = list(done)
            for item in srcs:
                try:
                    parts.append(self._one_src(item, cands, title, year))
                except Exception:
                    pass
            lines, _ = self._merge(parts)
            if lines:
                _cache[key] = (time.time(), ('$$$'.join(n for n, _ in lines),
                                             '$$$'.join(g for _, g in lines), ''))
        except Exception:
            pass
        finally:
            with _BG_LOCK:
                _BG.discard(key)

    def _pick_play(self, title, year, kind):
        cands = _name_cands(title)
        key = 'PLAY:%s|%s' % (title, str(year)[:4])
        now = time.time()
        hit = _cache.get(key)
        if hit and now - hit[0] < 10800 and hit[1][0]:
            return hit[1]
        srcs = self._sources()
        if not srcs:
            return '', '', '提示: 豆瓣只提供条目资料，未取到片源'

        budget = 15.0
        parts, pending = [], list(srcs)
        if ThreadPoolExecutor and len(srcs) > 1:
            ex = ThreadPoolExecutor(max_workers=len(srcs))
            futs = {ex.submit(self._one_src, it, cands, title, str(year)): it for it in srcs}
            done, notdone = _fw(list(futs), timeout=budget)
            for fu in done:
                try:
                    parts.append(fu.result())
                except Exception:
                    pass
            pending = [futs[fu] for fu in notdone]
            go = False
            if pending:
                with _BG_LOCK:
                    if key not in _BG:
                        _BG.add(key)
                        go = True
            if go:
                threading.Thread(target=self._bg_fill,
                                 args=(key, pending, cands, title, str(year), list(parts)),
                                 daemon=True).start()
            ex.shutdown(wait=False)
        else:
            for it in srcs:
                try:
                    parts.append(self._one_src(it, cands, title, str(year)))
                except Exception:
                    pass
            pending = []

        lines, notes = self._merge(parts)
        if not lines and pending:
            # 一条线都没拿到，就只能等慢源
            extra = []
            for it in pending:
                try:
                    extra.append(self._one_src(it, cands, title, str(year)))
                except Exception:
                    pass
            lines, notes = self._merge(parts + extra)
            pending = []
        if not lines:
            return '', '', '提示: 豆瓣只提供条目资料，' + ('；'.join(notes) if notes else '未取到片源')
        frm = [n for n, _ in lines]
        purl = [g for _, g in lines]
        tip = ''
        if pending:
            tip = '提示: 部分线路仍在后台补齐，退出详情再进即可看到全部'
        out = ('$$$'.join(frm), '$$$'.join(purl), tip)
        if not pending:
            _cache[key] = (now, out)
        return out

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags=None):
        flag = str(flag or '')
        srcs = self._sources()
        if not srcs:
            return {'parse': 1, 'url': id, 'header': ''}
        sp0, f2 = None, flag
        for tag, sp in sorted(srcs, key=lambda x: -len(x[0])):
            if flag == tag or flag.startswith(tag + '·'):
                sp0, f2 = sp, flag[len(tag) + 1:] if flag != tag else flag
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
        urls = self._res_urls()

        def _ld(kv):
            i, u = kv
            try:
                return i, self._load_res(u)
            except Exception:
                return i, None

        loaded = {}
        if ThreadPoolExecutor and len(urls) > 1:
            try:
                with ThreadPoolExecutor(max_workers=len(urls)) as ex:
                    for i, sp in ex.map(_ld, list(enumerate(urls))):
                        if sp is not None:
                            loaded[i] = sp
            except Exception:
                loaded = {}
        if not loaded:
            for i, u in enumerate(urls):
                try:
                    loaded[i] = self._load_res(u)
                except Exception:
                    pass
        for i in sorted(loaded):
            sp = loaded[i]
            tag = '四平台' if i == 0 else ''
            if not tag:
                nm = _clean(getattr(sp, 'getName', lambda: '')())
                tag = re.sub(r'[^0-9A-Za-z\u4e00-\u9fa5]', '', nm)[:6] or ('S%d' % i)
            if tag in [t for t, _ in out]:
                tag = '%s%d' % (tag, i)
            out.append((tag, sp))
        _cache[ck] = (now, out)
        return out
