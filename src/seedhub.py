# -*- coding: utf-8 -*-
"""SeedHub（seedhub.cc）小蜜蜂 / TVBox Python 源
=====================================================================
由「海阔视界」规则 SeedHub（author: AJ）移植：首页 / 分类 / 搜索 / 详情 / 磁力 / 网盘链接。

站点是 Cloudflare 全站防护（Just a moment）。Python 直连时两种结果：
  1) 200 正常页面        —— 直接可用
  2) 403 + Just a moment —— 需要 cf_clearance
同目录放 seedhub_cookie.txt（一行 `cf_clearance=xxx; ...` 或整条 Cookie）即可带上；
没 cookie 时首页会挂一张「需要过盾」的提示卡，不会静默空白。

线路说明（先看清楚再判断「失效」）：
  · 磁力线 —— 点开是把 magnet 交给播放器/下载器，能不能播取决于壳是否支持磁力。
  · 网盘线 —— 给的是网盘分享页（百度/夸克/UC/阿里/迅雷），能不能播取决于壳有没有
              对应的网盘转存/解析。本文件不做转存，只把真实分享地址取出来。
"""

import base64
import html as _html
import os
import re
import threading
import time

import requests

SH_HOST = 'https://seedhub.cc'
SH_UA = ('Mozilla/5.0 (Linux; Android 13; Redmi K80 Ultra) AppleWebKit/537.36 '
         '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')

HOME_TTL = 600
DETAIL_TTL = 900
_CACHE = {}
_LOCK = threading.Lock()
_CF = {'blocked': False, 'ts': 0.0}

PAN_LABEL = (
    ('pan.baidu.com', '百度网盘'),
    ('pan.quark.cn', '夸克网盘'),
    ('drive.uc.cn', 'UC网盘'),
    ('pan.xunlei.com', '迅雷云盘'),
    ('aliyundrive', '阿里云盘'),
    ('alipan', '阿里云盘'),
    ('cloud.189.cn', '天翼云盘'),
    ('caiyun', '移动云盘'),
)


# ----------------------------------------------------------------------------
# 基础工具
# ----------------------------------------------------------------------------
def _cache_get(key):
    it = _CACHE.get(key)
    if it and it[0] > time.time():
        return it[1]
    return None


def _cache_put(key, val, ttl):
    with _LOCK:
        _CACHE[key] = (time.time() + ttl, val)
        if len(_CACHE) > 200:
            _CACHE.pop(next(iter(_CACHE)), None)


def _unesc(s):
    return re.sub(r'\s+', ' ', _html.unescape(str(s or ''))).strip()


def _strip(s):
    return _unesc(re.sub(r'<[^>]+>', ' ', str(s or '')))


def _b64e(s):
    return base64.urlsafe_b64encode(str(s).encode('utf-8')).decode('ascii').rstrip('=')


def _b64d(s):
    s = str(s or '')
    s += '=' * (-len(s) % 4)
    return base64.urlsafe_b64decode(s.encode('ascii')).decode('utf-8')


def _cookie():
    paths = ['/sdcard/py/seedhub_cookie.txt', '/storage/emulated/0/py/seedhub_cookie.txt']
    try:
        paths.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     'seedhub_cookie.txt'))
    except Exception:
        pass
    for p in paths:
        try:
            if os.path.exists(p):
                t = open(p, encoding='utf-8', errors='ignore').read().strip()
                if t:
                    return re.sub(r'\s+', ' ', t)
        except Exception:
            continue
    return ''


def _is_cf(text):
    t = text or ''
    return ('Just a moment' in t or 'Attention Required' in t or 'cf-challenge' in t
            or 'Checking your browser' in t or 'challenges.cloudflare.com' in t)


def _http(url, referer=None, timeout=15):
    h = {'User-Agent': SH_UA,
         'Referer': referer or (SH_HOST + '/'),
         'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
         'Accept-Language': 'zh-CN,zh;q=0.9'}
    ck = _cookie()
    if ck:
        h['Cookie'] = ck
    r = requests.get(url, headers=h, timeout=timeout, allow_redirects=False)
    txt = r.text or ''
    if _is_cf(txt):
        _CF['blocked'] = True
        _CF['ts'] = time.time()
    else:
        _CF['blocked'] = False
    return r.status_code, txt, r.headers


def _get_html(url, referer=None, timeout=15):
    code, txt, _ = _http(url, referer=referer, timeout=timeout)
    if code != 200 or _is_cf(txt) or len(txt) < 2000:
        return ''
    return txt


# ----------------------------------------------------------------------------
# 列表页解析（首页 / 分类 / 搜索 同一套 DOM）
# ----------------------------------------------------------------------------
_COVER_SPLIT = '<div class="cover"'


def _parse_covers(page):
    """返回 [{vod_id, vod_name, vod_pic, vod_year, vod_remarks, 类型}]"""
    out = []
    if not page:
        return out
    for blk in page.split(_COVER_SPLIT)[1:]:
        hm = re.search(r'href="(/movies/(\d+)/?)"', blk)
        if not hm:
            continue
        vid = hm.group(2)
        pic = ''
        pm = re.search(r'<img[^>]*src="([^"]+)"', blk)
        if pm:
            pic = pm.group(1)
            if pic.startswith('//'):
                pic = 'https:' + pic
        tm = re.search(r'<h2>.*?</a>\s*([^<]+)</h2>', blk, re.S)
        title = _unesc(tm.group(1)) if tm else ''
        if not title:
            om = re.search(r'alt="([^"]*)"', blk)
            title = _unesc(om.group(1)) if om else ''
        title = re.sub(r'^#\s*', '', title)
        # 第一个 <li> 之后的纯文本行：年代 / 类型 / 地区 / 语言 / 演员
        meta = ''
        mm = re.search(r'<li>([^<]*\d{4}[^<]*)</li>', blk)
        if mm:
            meta = _unesc(mm.group(1))
        year = ''
        ym = re.search(r'(19|20)\d{2}', meta or title)
        if ym:
            year = ym.group(0)
        genres = re.findall(r'<a[^>]*title="([^"]+)"[^>]*href="/categories/\d+/types/', blk)
        score = ''
        sm = re.search(r'豆瓣评分:\s*<a[^>]*>([^<]+)</a>', blk)
        if sm:
            score = _unesc(sm.group(1))
        cat = ''
        if meta:
            parts = [x.strip() for x in meta.split('/')]
            if len(parts) >= 2:
                cat = parts[1]
        remarks = ' · '.join([x for x in (score and ('豆瓣' + score), '/'.join(genres[:2])) if x])
        out.append({'vod_id': vid, 'vod_name': title, 'vod_pic': pic,
                    'vod_year': year, 'vod_remarks': remarks,
                    'vod_area': cat})
    return out


def _home_url(page=1, order='update'):
    if page <= 1:
        return SH_HOST + '/'
    return SH_HOST + '/movies/?page=%d&order=%s' % (page, order)


def _cat_url(tid, page, ext=None):
    ext = ext or {}
    order = ext.get('order') or 'update'
    typ = ext.get('type') or ''
    base = SH_HOST + '/categories/%s' % (tid,)
    if typ:
        base += '/types/%s' % (typ,)
    return base + '/movies/?page=%d&order=%s' % (page, order)


def _parse_orders(page):
    """分类页里的筛选（类型 / 排序）→ TVBox filter"""
    out = {}
    types = re.findall(r'href="/categories/\d+/types/(\d+)/movies/"[^>]*>([^<]+)</a>', page)
    if types:
        out['type'] = [{'n': _unesc(name), 'v': tid} for tid, name in types]
    return out


# ----------------------------------------------------------------------------
# 详情页解析
# ----------------------------------------------------------------------------
def _parse_detail(page, vid):
    det = {'vod_id': vid, 'vod_name': '', 'vod_pic': '', 'vod_content': '',
           'vod_year': '', 'vod_area': '', 'vod_remarks': '',
           'vod_actor': '', 'vod_director': '', 'vod_play_from': '',
           'vod_play_url': '', 'vod_play_note': ''}
    if not page:
        return det
    tm = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
    if tm:
        det['vod_name'] = re.sub(r'^#\s*', '', _strip(tm.group(1)))
    cm = re.search(r'class="cover-container".*?<img[^>]*src="([^"]+)"', page, re.S)
    if cm:
        det['vod_pic'] = cm.group(1)

    # 信息表
    im = re.search(r'class="cover-container".*?<ul>(.*?)</ul>', page, re.S)
    info = {}
    if im:
        for li in im.group(1).split('</li>'):
            txt = _strip(li)
            if not txt:
                continue
            km = re.match(r'^([^:：]{1,8})[:：]\s*(.*)$', txt)
            if km:
                info[km.group(1)] = km.group(2)
    det['vod_year'] = re.search(r'(19|20)\d{2}', info.get('上映时间', '') or info.get('首播时间', '')).group(0) \
        if re.search(r'(19|20)\d{2}', info.get('上映时间', '') or info.get('首播时间', '')) else ''
    det['vod_area'] = info.get('地区', '')
    det['vod_actor'] = info.get('主演', '')
    det['vod_director'] = info.get('导演', '')
    note_bits = []
    if info.get('类型'):
        note_bits.append(info['类型'])
    if info.get('豆瓣评分'):
        note_bits.append('豆瓣' + info['豆瓣评分'])
    det['vod_remarks'] = ' · '.join(note_bits)

    dm = re.search(r'<h2[^>]*id="description"[^>]*>.*?</h2>\s*<p>(.*?)</p>', page, re.S)
    if dm:
        det['vod_content'] = _strip(dm.group(1))

    # 磁力（seeds）
    seeds = []
    sm = re.search(r'<ul class="seeds"[^>]*>(.*?)</ul>', page, re.S)
    if sm:
        for li in sm.group(1).split('<li>')[1:]:
            ah = re.search(r'href="(/link_start/\?seed_id=\d+[^"]*)"', li)
            at = re.search(r'title="([^"]*)"', li)
            sz = re.search(r'<code class="size">([^<]+)</code>', li)
            feats = re.findall(r'<code class="seed-feature">([^<]+)</code>', li)
            if not ah:
                continue
            name = _unesc(at.group(1)) if at else ('磁力' + (sz.group(1) if sz else ''))
            seeds.append({'url': _html.unescape(ah.group(1)),
                          'name': name,
                          'size': _unesc(sz.group(1)) if sz else '',
                          'feats': [_unesc(f) for f in feats]})

    # 网盘（pan-links）
    pans = []
    pm2 = re.search(r'<ul class="pan-links"[^>]*>(.*?)</ul>', page, re.S)
    if pm2:
        for li in pm2.group(1).split('<li>')[1:]:
            ah = re.search(r'href="(/link_start/\?redirect_to=pan_id_\d+[^"]*)"', li)
            at = re.search(r'title="([^"]*)"', li)
            dl = re.search(r'data-link="([^"]*)"', li)
            if not ah:
                continue
            pans.append({'url': _html.unescape(ah.group(1)),
                         'name': _unesc(at.group(1)) if at else '网盘',
                         'host': _unesc(dl.group(1)) if dl else ''})

    # 推荐
    rec = []
    rm = re.search(r'id="recommend".*?<ul class="pictures">(.*?)</ul>', page, re.S)
    if rm:
        for li in rm.group(1).split('<li>')[1:]:
            h = re.search(r'href="(/movies/(\d+)/?)"', li)
            if not h:
                continue
            t = re.search(r'<div>([^<]+)</div>', li)
            p = re.search(r'<img[^>]*src="([^"]+)"', li)
            rec.append({'vod_id': h.group(2), 'vod_name': _unesc(t.group(1)) if t else '',
                        'vod_pic': p.group(1) if p else ''})
    det['_rec'] = rec

    froms, urls = [], []
    if seeds:
        froms.append('🧲磁力')
        items = []
        for i, s in enumerate(seeds, 1):
            lab = s['name']
            if len(lab) > 60:
                lab = lab[:58] + '…'
            tag = '·'.join([x for x in s['feats'][:2] if x])
            label = '磁力%02d' % i
            if tag:
                label += '[' + tag + ']'
            if s['size']:
                label += ' ' + s['size']
            items.append('%s$%s' % (label, 'seed:' + _b64e(s['url'])))
        urls.append('#'.join(items))
    for host in dict.fromkeys([h for h, _l in PAN_LABEL]):
        label = dict(PAN_LABEL)[host]
        got = [p for p in pans if p['host'] and host in p['host']]
        if not got or label in froms:
            continue
        froms.append(label)
        items = []
        for i, p in enumerate(got, 1):
            lab = re.sub(r'\s+', ' ', p['name'])
            if len(lab) > 44:
                lab = lab[:42] + '…'
            items.append('%s$%s' % (lab, 'pan:' + _b64e(p['url'])))
        urls.append('#'.join(items))
    det['vod_play_from'] = '$$$'.join(froms)
    det['vod_play_url'] = '$$$'.join(urls)
    return det


# ----------------------------------------------------------------------------
# Spider
# ----------------------------------------------------------------------------
class Spider(object):
    def init(self, extend=''):
        self.extend = extend or ''

    # 首页 ---------------------------------------------------------------
    def homeContent(self, filter=False):
        page = _get_html(_home_url())
        if not page:
            return {'class': [], 'filters': {}, 'list': [_cf_card()]}
        items = _parse_covers(page)
        cats = [{'type_id': '1', 'type_name': '电影'},
                {'type_id': '2', 'type_name': '动漫'},
                {'type_id': '3', 'type_name': '剧集'}]
        filters = {}
        for cid in ('1', '2', '3'):
            f = _parse_orders(_get_html(_cat_url(cid, 1)) or '')
            if f:
                filters[cid] = [{'key': 'type', 'name': '类型', 'value': f['type']},
                                {'key': 'order', 'name': '排序', 'value': [
                                    {'n': '最近更新', 'v': 'update'},
                                    {'n': '上映时间', 'v': 'date'},
                                    {'n': '豆瓣评分', 'v': 'score'}]}]
        return {'class': cats, 'filters': filters, 'list': items}

    def homeVideoContent(self):
        return {'list': _parse_covers(_get_html(_home_url()))}

    # 分类 ---------------------------------------------------------------
    def categoryContent(self, tid, pg, filter=False, extend=None):
        ext = {}
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(extend, str) and extend.strip() in ('', '{}'):
            ext = {}
        page = _get_html(_cat_url(tid, int(pg), ext))
        lst = _parse_covers(page)
        return {'list': lst, 'page': int(pg), 'pagecount': 9999, 'limit': len(lst),
                'total': 9999 * max(len(lst), 1)}

    # 搜索 ---------------------------------------------------------------
    def searchContent(self, key, quick=False, pg='1'):
        kw = urllib_quote(key)
        for u in (SH_HOST + '/search?q=' + kw, SH_HOST + '/?s=' + kw,
                  SH_HOST + '/search/?keyword=' + kw):
            page = _get_html(u)
            lst = _parse_covers(page)
            if lst:
                return {'list': lst, 'page': 1}
        return {'list': [_empty_card(key)]}

    # 详情 ---------------------------------------------------------------
    def detailContent(self, array):
        key = array[0] if isinstance(array, list) and array else str(array)
        vid = re.search(r'(\d+)', str(key))
        vid = vid.group(1) if vid else ''
        hit = _cache_get('d:' + vid)
        if hit:
            return {'list': [hit]}
        page = _get_html(SH_HOST + '/movies/%s/' % vid)
        det = _parse_detail(page, vid)
        _cache_put('d:' + vid, det, DETAIL_TTL)
        return {'list': [det]}

    # 播放 ---------------------------------------------------------------
    def playerContent(self, flag, pdt, vipFlags=None):
        tok = str(pdt or '')
        target = ''
        try:
            if tok.startswith('seed:'):
                path = _b64d(tok[5:])
            elif tok.startswith('pan:'):
                path = _b64d(tok[4:])
            else:
                path = tok
            if not path.startswith('http'):
                path = SH_HOST + path
            target = _resolve_link(path)
        except Exception:
            target = ''
        if not target:
            return {'parse': 1, 'playUrl': '', 'url': '', 'header': {}}
        if target.startswith('magnet:'):
            return {'parse': 0, 'playUrl': '', 'url': target, 'header': {}, 'jx': 0}
        return {'parse': 0, 'playUrl': '', 'url': target, 'header': {}, 'jx': 0}


# ----------------------------------------------------------------------------
def urllib_quote(s):
    import urllib.parse
    return urllib.parse.quote(str(s or ''))


def _resolve_link(path):
    """link_start 是跳板：按 302 Location 取 magnet / 网盘分享地址"""
    try:
        r = requests.get(path, headers={'User-Agent': SH_UA, 'Referer': SH_HOST + '/'},
                         timeout=12, allow_redirects=False)
        loc = r.headers.get('Location') or ''
        if loc:
            return _html.unescape(loc)
        txt = r.text or ''
        m = re.search(r'(magnet:\?xt=[^"\'\s<>]+)', txt)
        if m:
            return _html.unescape(m.group(1))
        m = re.search(r'https?://[^"\'\s<>]*(?:pan\.baidu\.com|pan\.quark\.cn|drive\.uc\.cn|'
                      r'pan\.xunlei\.com|aliyundrive|alipan)[^"\'\s<>]*', txt)
        if m:
            return _html.unescape(m.group(0))
        return ''
    except Exception:
        return ''


def _cf_card():
    return {'vod_id': 'card_cf', 'vod_name': '⚠️ SeedHub 需要过盾（Cloudflare）',
            'vod_pic': '', 'vod_remarks': '点我看怎么过',
            'vod_content': ('这台设备的 Python 请求被 Cloudflare 挡了（Just a moment）。\n'
                            '做法：在壳里用内置浏览器打开一次 https://seedhub.cc/ 过盾，'
                            '然后把 Cookie 里的 cf_clearance 存成 seedhub_cookie.txt，'
                            '放到源码同一目录（比如 /sdcard/py/）。\n'
                            '没有 cookie 时首页/分类/详情都拿不到，这是站点防护，不是源坏了。')}


def _empty_card(key):
    return {'vod_id': 'card_empty', 'vod_name': '没有结果：' + str(key),
            'vod_pic': '', 'vod_remarks': '站内搜索被盾/无此片',
            'vod_content': ('站内搜索页返回盾页或没有命中。可以在「分类」里翻，'
                            '或者换个关键词再试一次。')}
