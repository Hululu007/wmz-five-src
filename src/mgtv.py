# -*- coding: utf-8 -*-
"""芒果TV 片单源：列表走官方 pianku 接口，线路/播放全部走小蜜蜂。"""

import re
import json
import urllib.request
import urllib.parse

UA = ('Mozilla/5.0 (Linux; Android 12; Pixel 5) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')
CH = [('2', '电视剧'), ('3', '电影'), ('1', '综艺'),
      ('50', '动漫'), ('51', '纪录片'), ('10', '少儿')]


# ==================== 小蜜蜂线路桥 ====================
_XMF_HOST = 'https://www.xmfyy.com'
_XMFUA = ('Mozilla/5.0 (Linux; Android 12; Pixel 5) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')
_XMF_LINES = ['全网·蓝光4K【推荐】', '小酷·4K', '片帝·4K', '橘汁·自建4K', '花卷·夸克4K']
_XV = {}


def _xmf_get(u, ref=None):
    r = urllib.request.Request(u, headers={
        'User-Agent': _XMFUA,
        'Referer': ref or (_XMF_HOST + '/'),
        'Accept-Encoding': 'identity'})
    return urllib.request.urlopen(r, timeout=10).read().decode('utf-8', 'ignore')


def _xmf_vid(nm):
    if not nm:
        return ''
    if nm in _XV:
        return _XV[nm]
    vid = ''
    try:
        h = _xmf_get('%s/search?keyword=%s&sort=hits&page=1'
                     % (_XMF_HOST, urllib.parse.quote(nm)))
        m = re.search(r'href="/detail/(\d+)\.html"', h)
        if m:
            vid = m.group(1)
    except Exception:
        vid = ''
    _XV[nm] = vid
    return vid


_YT_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/ytpro.py')
_YT_OBJ = {'o': None}
_YT_D = {}


def _yt_obj():
    if _YT_OBJ['o'] is not None:
        return _YT_OBJ['o'] or None
    _YT_OBJ['o'] = False
    try:
        src = _xmf_get(_YT_URL)
        ns = {'__name__': 'yt_emb'}
        exec(compile(src, 'yt_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _YT_OBJ['o'] = o
        return o
    except Exception:
        return None


def _yt_lines(name):
    if name in _YT_D:
        return _YT_D[name]
    yt = _yt_obj()
    if not yt or not name:
        return None
    try:
        r = yt.searchContent(name, False, '1') or {}
        cands = r.get('list') or []

        def _k(t):
            t = re.sub(r'[（(].*?[）)]', '', str(t or ''))
            t = re.sub(r'第[一二三四五六七八九十\d]+[季部篇]', '', t)
            return re.sub(r'[\s·\-—:：]', '', t).lower()

        key = _k(name)
        best = None
        for it in cands[:10]:
            if _k(it.get('vod_name')) == key:
                best = it
                break
        if best is None and key:
            for it in cands[:10]:
                a = _k(it.get('vod_name'))
                if a and (key in a or a in key):
                    best = it
                    break
        if best is None and cands:
            best = cands[0]
        if not best:
            return None
        d = (yt.detailContent([best.get('vod_id')]) or {}).get('list') or [{}]
        v = d[0]
        froms = (v.get('vod_play_from') or '').split('$$$')
        urls = (v.get('vod_play_url') or '').split('$$$')
        out = [(f, u) for f, u in zip(froms, urls)
               if f and u and '1080' not in str(f)]
        if out:
            _YT_D[name] = out
        return out or None
    except Exception:
        return None


def _yt_play(name, ep, li, want=''):
    lines = _yt_lines(name)
    if not lines:
        return None
    pick = None
    if want:
        for f, u in lines:
            if want in str(f):
                pick = (f, u)
                break
    if pick is None:
        try:
            pick = lines[(int(li) - 1) % len(lines)]
        except Exception:
            pick = lines[0]
    f, u = pick
    segs = [s for s in str(u).split('#') if s]
    if not segs:
        return None
    k = min(max(int(ep), 1), len(segs)) - 1
    seg = segs[k].split('$', 1)[-1]
    yt = _yt_obj()
    if not yt:
        return None
    try:
        r = yt.playerContent(f, seg, None) or {}
        if str(r.get('url') or '').startswith('http'):
            r.setdefault('parse', 0)
            r.setdefault('jx', 0)
            return r
    except Exception:
        pass
    return None


_MINO_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
             'gaijinxiang/wmz-five-src/main/src/mino_lib.py')
_MINO_OBJ = {'o': None}
_MINO_D = {}


def _mino_obj():
    if _MINO_OBJ['o'] is not None:
        return _MINO_OBJ['o'] or None
    _MINO_OBJ['o'] = False
    try:
        src = _xmf_get(_MINO_URL)
        ns = {'__name__': 'mino_emb'}
        exec(compile(src, 'mino_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _MINO_OBJ['o'] = o
        return o
    except Exception:
        return None


def _mino_lines(name):
    if name in _MINO_D:
        return _MINO_D[name]
    o = _mino_obj()
    if not o or not name:
        return None
    try:
        r = o.searchContent(name, False, '1') or {}
        best = None
        for it in (r.get('list') or [])[:6]:
            if str(it.get('vod_name') or '').strip() == name:
                best = it
                break
        if best is None and (r.get('list') or []):
            best = r['list'][0]
        if not best:
            return None
        d = (o.detailContent([best.get('vod_id')]) or {}).get('list') or [{}]
        v = d[0]
        froms = (v.get('vod_play_from') or '').split('$$$')
        urls = (v.get('vod_play_url') or '').split('$$$')
        out = [(f, u) for f, u in zip(froms, urls) if f and u]
        if out:
            _MINO_D[name] = out
        return out or None
    except Exception:
        return None


def _mino_play(name, ep, li, lname='', idx=None):
    lines = _mino_lines(name)
    if not lines:
        return None
    idx = (int(idx) if idx is not None else (int(li) - 3)) % len(lines)
    f, u = lines[idx]
    segs = [s for s in str(u).split('#') if s]
    if not segs:
        return None
    k = min(max(int(ep), 1), len(segs)) - 1
    seg = segs[k].split('$', 1)[-1]
    o = _mino_obj()
    try:
        r = o.playerContent(f, seg, None) or {}
        if str(r.get('url') or '').startswith('http'):
            r.setdefault('parse', 0)
            r.setdefault('jx', 0)
            return r
    except Exception:
        pass
    return None


_JZ_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/jz4k.py')
_JZ_OBJ = {'o': None}
_JZ_D = {}


def _jz_obj():
    if _JZ_OBJ['o'] is not None:
        return _JZ_OBJ['o'] or None
    _JZ_OBJ['o'] = False
    try:
        src = _xmf_get(_JZ_URL)
        ns = {'__name__': 'jz_emb'}
        exec(compile(src, 'jz_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _JZ_OBJ['o'] = o
        return o
    except Exception:
        return None


def _jz_lines(name):
    if name in _JZ_D:
        return _JZ_D[name]
    o = _jz_obj()
    if not o or not name:
        return None
    try:
        r = o.searchContent(name, False, '1') or {}
        best = None
        for it in (r.get('list') or [])[:6]:
            if str(it.get('vod_name') or '').strip() == name:
                best = it
                break
        if best is None and (r.get('list') or []):
            best = r['list'][0]
        if not best:
            return None
        d = (o.detailContent([best.get('vod_id')]) or {}).get('list') or [{}]
        v = d[0]
        froms = (v.get('vod_play_from') or '').split('$$$')
        urls = (v.get('vod_play_url') or '').split('$$$')
        out = [(f, u) for f, u in zip(froms, urls) if f and u]
        if out:
            _JZ_D[name] = out
        return out or None
    except Exception:
        return None


def _jz_play(name, ep, pref='自建4K-3'):
    lines = _jz_lines(name)
    if not lines:
        return None
    order = []
    for want in (pref, '自建4K-3', '自建4K-4', '自建4K'):
        for f, u in lines:
            if f == want and (f, u) not in order:
                order.append((f, u))
    for f, u in lines:
        if '4K' in f.upper() and (f, u) not in order:
            order.append((f, u))
    o = _jz_obj()
    for f, u in order:
        segs = [s for s in str(u).split('#') if s]
        if not segs:
            continue
        k = min(max(int(ep), 1), len(segs)) - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            r = o.playerContent(f, seg, None) or {}
            url = str(r.get('url') or '')
            if url.startswith('http') and len(url) > 25 and 'iqiyi.com' not in url:
                r.setdefault('parse', 0)
                r.setdefault('jx', 0)
                return r
        except Exception:
            continue
    return None



_PD_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/pd4k.py')
_PD_OBJ = {'o': None}
_PD_D = {}


def _pd_obj():
    if _PD_OBJ['o'] is not None:
        return _PD_OBJ['o'] or None
    _PD_OBJ['o'] = False
    try:
        src = _xmf_get(_PD_URL)
        ns = {'__name__': 'pd_emb'}
        exec(compile(src, 'pd_emb.py', 'exec'), ns)
        o = ns['Pd']()
        _PD_OBJ['o'] = o
        return o
    except Exception:
        return None


def _pd_lines(name):
    if name in _PD_D:
        return _PD_D[name]
    o = _pd_obj()
    if not o or not name:
        return None
    try:
        vid = o.search(name)
        if not vid:
            return None
        froms, urls = o.lines(vid)
        out = [(f, u) for f, u in zip(froms, urls) if f and u]
        if out:
            _PD_D[name] = out
        return out or None
    except Exception:
        return None


def _pd_play(name, ep):
    lines = _pd_lines(name)
    if not lines:
        return None
    order = []
    for want in ('4K官方', '官方'):
        for f, u in lines:
            if want in f and '专享' not in f and (f, u) not in order:
                order.append((f, u))
    for f, u in lines:
        if '4K' in f.upper() and '专享' not in f and (f, u) not in order:
            order.append((f, u))
    o = _pd_obj()
    for f, u in order:
        segs = [s for s in str(u).split('#') if s]
        if not segs:
            continue
        k = min(max(int(ep), 1), len(segs)) - 1
        eid = segs[k].split('$', 1)[-1]
        if '@@' not in eid:
            continue
        tok, lid = eid.split('@@', 1)
        try:
            url = o.play(tok, lid)
            if url.startswith('http') and len(url) > 25:
                return {'parse': 0, 'url': url, 'jx': 0,
                        'header': {'User-Agent': o.ua}}
        except Exception:
            continue
    return None


_HJ_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/quark_huajuan.py')
_HJ_OBJ = {'o': None}


def _hj_obj():
    if _HJ_OBJ['o'] is not None:
        return _HJ_OBJ['o'] or None
    _HJ_OBJ['o'] = False
    try:
        src = _xmf_get(_HJ_URL)
        ns = {'__name__': 'hj_emb'}
        exec(compile(src, 'hj_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _HJ_OBJ['o'] = o
        return o
    except Exception:
        return None


def _hj_play(nm, ep):
    """花卷·夸克4K：夸克分享走游客直链，免登录"""
    o = _hj_obj()
    if not o:
        return None
    try:
        cands = [nm]
        m = re.search(r'《([^》]{1,30})》', nm)
        if m:
            cands.append(m.group(1).strip())
        t = re.split(r'[，,。：:！!？?\s]+', nm)[0].strip()
        if t and t not in cands:
            cands.append(t)
        lst = []
        for cn in cands:
            r = o.searchContent(cn, False, '1')
            if isinstance(r, dict) and (r.get('list') or []):
                lst = r.get('list') or []
                break
        if not lst:
            return None
        key = re.sub(r'\s+', '', nm)
        pick = None
        for it in lst[:6]:
            if re.sub(r'\s+', '', str(it.get('vod_name') or '')) == key:
                pick = it
                break
        if pick is None:
            pick = lst[0]
        d = o.detailContent([pick['vod_id']]) or {}
        v = (d.get('list') or [None])[0]
        if not v:
            return None
        frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
        urs = (v.get('vod_play_url') or '').split('$$$')
        best = None
        for f, u in zip(frs, urs):
            n = len([x for x in str(u).split('#') if x])
            if n and (best is None or n > best[0]):
                best = (n, f, u)
        if not best:
            return None
        segs = [x for x in str(best[2]).split('#') if x]
        k = min(max(int(ep), 1), len(segs)) - 1
        seg = segs[k].split('$', 1)[-1]
        res = o.playerContent(best[1], seg, None) or {}
        if str(res.get('url') or '').startswith('http'):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    except Exception:
        pass
    return None


def _xmf_resolve(nm, ep, li):
    try:
        li = int(li)
    except Exception:
        li = 0
    # 每条线「自己的源优先，其余源兜底」，避免某站缺片就只剩空线
    chains = {
        0: ('mn0', 'pd', 'jz', 'hj'),
        1: ('mn1', 'pd', 'jz', 'hj'),
        2: ('pd', 'jz', 'mn1', 'hj'),
        3: ('jz', 'pd', 'hj', 'mn1'),
        4: ('hj', 'pd', 'jz', 'mn1'),
    }
    for src in chains.get(li, ('pd', 'jz', 'hj', 'mn1')):
        try:
            if src == 'mn0':
                r = _mino_play(nm, ep, 0, idx=0)
            elif src == 'mn1':
                r = _mino_play(nm, ep, 1, idx=1)
            elif src == 'pd':
                r = _pd_play(nm, ep)
            elif src == 'jz':
                r = _jz_play(nm, ep, '自建4K-3')
            else:
                r = _hj_play(nm, ep)
            if r and str(r.get('url') or '').startswith('http'):
                return r
        except Exception:
            continue
    return None



class Spider:
    def getName(self):
        return '芒果TV'

    def init(self, extend=''):
        return None

    def _get(self, u, ref='https://www.mgtv.com/'):
        r = urllib.request.Request(u, headers={
            'User-Agent': UA, 'Referer': ref,
            'Accept': 'application/json, text/plain, */*',
            'Accept-Encoding': 'identity'})
        return urllib.request.urlopen(r, timeout=10).read().decode('utf-8', 'ignore')

    def homeContent(self, filter):
        return {'class': [{'type_id': c, 'type_name': n} for c, n in CH], 'filters': {}}

    def homeVideoContent(self):
        try:
            r = self.categoryContent('2', 1, False, {})
            return {'list': (r.get('list') or [])[:30]}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        u = ('https://pianku.api.mgtv.com/rider/list/pcweb/v3?platform=pcweb'
             '&channelId=%s&pn=%d&pc=30&hudong=1&_support=10000000&kind=a1&area=a1'
             % (str(tid), pg))
        out = []
        try:
            j = json.loads(self._get(u))
            for it in ((j.get('data') or {}).get('hitDocs') or []):
                t = str(it.get('title') or '').strip()
                if not t:
                    continue
                rc = it.get('rightCorner') or {}
                rem = rc.get('text') if isinstance(rc, dict) else ''
                rem = rem or it.get('updateInfo') or ''
                out.append({'vod_id': 'mg|' + t, 'vod_name': t,
                            'vod_pic': it.get('img') or '',
                            'vod_remarks': str(rem)[:30]})
        except Exception:
            out = []
        return {'list': out, 'page': pg, 'pagecount': 999, 'limit': 30, 'total': 999999}

    def searchContent(self, key, quick, pg='1'):
        return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0}

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, list) else ids
        nm = str(raw).split('|', 1)[-1] if '|' in str(raw) else str(raw)
        nm = nm.replace('|', ' ').strip()
        eps = 0
        pic = ''
        vid = _xmf_vid(nm)
        if vid:
            try:
                d = _xmf_get('%s/detail/%s.html' % (_XMF_HOST, vid))
                ns = [int(m.group(1)) for m in
                      re.finditer(r'/vodplay/%s-[A-Za-z0-9_]+-(\d+)\.html' % vid, d)]
                eps = max(ns) if ns else 0
                pm = re.search(r'<img[^>]+src="(https?://[^"]+)"', d)
                if pm:
                    pic = pm.group(1)
            except Exception:
                eps = 0
        if eps <= 0:
            eps = 40
        parts = []
        for li in range(len(_XMF_LINES)):
            parts.append('#'.join(
                '第%d集$XMF|%s|%d|%d' % (k, nm, k, li) for k in range(1, eps + 1)))
        item = {'vod_id': 'mg|' + nm, 'vod_name': nm, 'vod_pic': pic,
                'vod_content': '', 'vod_remarks': '%d集' % eps,
                'vod_play_from': '$$$'.join(_XMF_LINES),
                'vod_play_url': '$$$'.join(parts)}
        return {'list': [item]}

    def playerContent(self, flag, id, vipFlags):
        try:
            if isinstance(id, str) and id.startswith('XMF|'):
                _, nm, ep, li = id.split('|', 3)
                r = _xmf_resolve(nm, int(ep), int(li))
                if r:
                    return r
        except Exception:
            pass
        return {'parse': 1, 'url': 'https://www.mgtv.com/', 'header': {'User-Agent': UA}}

    def localProxy(self, param):
        return [404, 'text/plain', b'', {}]
