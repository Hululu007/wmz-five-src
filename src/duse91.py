#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""91毒舌电影（duse0.com）TVBox/Koreplay 源"""
import base64
import re
import sys
import time
from urllib.parse import quote, unquote

import requests

sys.path.append('..')
try:
    from base.spider import Spider
except ImportError:
    class Spider(object):
        def init(self, extend=""):
            pass

NAME = '91毒舌'
HOST = 'https://www.duse0.com'
IMGS = ['https://vres.crw279.com', 'https://103.39.111.180:51050']
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
HEAD = {'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*',
        'Accept-Language': 'zh-CN,zh;q=0.9'}

AREAS = {'中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国', '英国', '法国', '德国',
         '印度', '泰国', '丹麦', '瑞典', '巴西', '加拿大', '俄罗斯', '意大利', '比利时',
         '爱尔兰', '西班牙', '澳大利亚', '其他', '中国', '香港', '台湾'}

CATS = [('c1', '电影'), ('c2', '电视剧'), ('c3', '动漫'), ('c4', '综艺'), ('c6', '短剧')]
FKEY = {'类型': 'class', '地区': 'area', '语言': 'lang', '年份': 'year', '排序': 'sort'}

FILTERS = {'c1': {'类型': [['全部', ''],
               ['剧情', '剧情'],
               ['喜剧', '喜剧'],
               ['动作', '动作'],
               ['爱情', '爱情'],
               ['恐怖', '恐怖'],
               ['惊悚', '惊悚'],
               ['犯罪', '犯罪'],
               ['科幻', '科幻'],
               ['悬疑', '悬疑'],
               ['奇幻', '奇幻'],
               ['冒险', '冒险'],
               ['战争', '战争'],
               ['历史', '历史'],
               ['古装', '古装'],
               ['家庭', '家庭'],
               ['传记', '传记'],
               ['武侠', '武侠'],
               ['歌舞', '歌舞'],
               ['短片', '短片'],
               ['动画', '动画'],
               ['儿童', '儿童'],
               ['职场', '职场']],
        '地区': [['全部', ''],
               ['大陆', '中国大陆'],
               ['香港', '中国香港'],
               ['台湾', '中国台湾'],
               ['美国', '美国'],
               ['日本', '日本'],
               ['韩国', '韩国'],
               ['英国', '英国'],
               ['法国', '法国'],
               ['德国', '德国'],
               ['印度', '印度'],
               ['泰国', '泰国'],
               ['丹麦', '丹麦'],
               ['瑞典', '瑞典'],
               ['巴西', '巴西'],
               ['加拿大', '加拿大'],
               ['俄罗斯', '俄罗斯'],
               ['意大利', '意大利'],
               ['比利时', '比利时'],
               ['爱尔兰', '爱尔兰'],
               ['西班牙', '西班牙'],
               ['澳大利亚', '澳大利亚'],
               ['其他', '其他']],
        '语言': [['全部', ''],
               ['国语', '国语'],
               ['粤语', '粤语'],
               ['英语', '英语'],
               ['日语', '日语'],
               ['韩语', '韩语'],
               ['法语', '法语'],
               ['其他', '其他']],
        '年份': [['全部', ''],
               ['2027', '2027'],
               ['2026', '2026'],
               ['2025', '2025'],
               ['2024', '2024'],
               ['2023', '2023'],
               ['2022', '2022'],
               ['2021', '2021'],
               ['2020', '2020'],
               ['10年代', '2010_2019'],
               ['00年代', '2000_2009'],
               ['90年代', '1990_1999'],
               ['80年代', '1980_1989'],
               ['更早', '0_1979']],
        '排序': [['综合', '1'], ['最新', '2'], ['最热', '3'], ['评分', '4']]},
 'c2': {'类型': [['全部', ''],
               ['剧情', '剧情'],
               ['爱情', '爱情'],
               ['喜剧', '喜剧'],
               ['犯罪', '犯罪'],
               ['悬疑', '悬疑'],
               ['古装', '古装'],
               ['动作', '动作'],
               ['家庭', '家庭'],
               ['惊悚', '惊悚'],
               ['奇幻', '奇幻'],
               ['美剧', '美剧'],
               ['科幻', '科幻'],
               ['历史', '历史'],
               ['战争', '战争'],
               ['韩剧', '韩剧'],
               ['武侠', '武侠'],
               ['言情', '言情'],
               ['恐怖', '恐怖'],
               ['冒险', '冒险'],
               ['都市', '都市'],
               ['职场', '职场']],
        '地区': [['大陆', '中国大陆'],
               ['香港', '中国香港'],
               ['韩国', '韩国'],
               ['美国', '美国'],
               ['日本', '日本'],
               ['法国', '法国'],
               ['英国', '英国'],
               ['德国', '德国'],
               ['台湾', '中国台湾'],
               ['泰国', '泰国'],
               ['印度', '印度'],
               ['其他', '其他']],
        '语言': [['全部', ''],
               ['国语', '国语'],
               ['粤语', '粤语'],
               ['英语', '英语'],
               ['日语', '日语'],
               ['韩语', '韩语'],
               ['法语', '法语'],
               ['其他', '其他']],
        '年份': [['全部', ''],
               ['2027', '2027'],
               ['2026', '2026'],
               ['2025', '2025'],
               ['2024', '2024'],
               ['2023', '2023'],
               ['2022', '2022'],
               ['2021', '2021'],
               ['2020', '2020'],
               ['10年代', '2010_2019'],
               ['00年代', '2000_2009'],
               ['90年代', '1990_1999'],
               ['80年代', '1980_1989'],
               ['更早', '0_1979']],
        '排序': [['综合', '1'], ['最新', '2'], ['最热', '3'], ['评分', '4']]},
 'c3': {'类型': [['全部', ''],
               ['动态漫画', '动态漫画'],
               ['剧情', '剧情'],
               ['动画', '动画'],
               ['喜剧', '喜剧'],
               ['冒险', '冒险'],
               ['动作', '动作'],
               ['奇幻', '奇幻'],
               ['科幻', '科幻'],
               ['儿童', '儿童'],
               ['搞笑', '搞笑'],
               ['爱情', '爱情'],
               ['家庭', '家庭'],
               ['短片', '短片'],
               ['热血', '热血'],
               ['益智', '益智'],
               ['悬疑', '悬疑'],
               ['经典', '经典'],
               ['校园', '校园'],
               ['Anime', 'Anime'],
               ['运动', '运动'],
               ['亲子', '亲子'],
               ['青春', '青春'],
               ['恋爱', '恋爱'],
               ['武侠', '武侠'],
               ['惊悚', '惊悚']],
        '地区': [['全部', ''],
               ['日本', '日本'],
               ['大陆', '中国大陆'],
               ['台湾', '中国台湾'],
               ['美国', '美国'],
               ['香港', '中国香港'],
               ['韩国', '韩国'],
               ['英国', '英国'],
               ['法国', '法国'],
               ['德国', '德国'],
               ['印度', '印度'],
               ['泰国', '泰国'],
               ['丹麦', '丹麦'],
               ['瑞典', '瑞典'],
               ['巴西', '巴西'],
               ['加拿大', '加拿大'],
               ['俄罗斯', '俄罗斯'],
               ['意大利', '意大利'],
               ['比利时', '比利时'],
               ['爱尔兰', '爱尔兰'],
               ['西班牙', '西班牙'],
               ['澳大利亚', '澳大利亚'],
               ['其他', '其他']],
        '语言': [['全部', ''],
               ['国语', '国语'],
               ['粤语', '粤语'],
               ['英语', '英语'],
               ['日语', '日语'],
               ['韩语', '韩语'],
               ['法语', '法语'],
               ['其他', '其他']],
        '年份': [['全部', ''],
               ['2027', '2027'],
               ['2026', '2026'],
               ['2025', '2025'],
               ['2024', '2024'],
               ['2023', '2023'],
               ['2022', '2022'],
               ['2021', '2021'],
               ['2020', '2020'],
               ['10年代', '2010_2019'],
               ['00年代', '2000_2009'],
               ['90年代', '1990_1999'],
               ['80年代', '1980_1989'],
               ['更早', '0_1979']],
        '排序': [['综合', '1'], ['最新', '2'], ['最热', '3'], ['评分', '4']]},
 'c4': {'类型': [['全部', ''],
               ['纪录', '纪录'],
               ['真人秀', '真人秀'],
               ['记录', '记录'],
               ['脱口秀', '脱口秀'],
               ['剧情', '剧情'],
               ['历史', '历史'],
               ['喜剧', '喜剧'],
               ['传记', '传记'],
               ['相声', '相声'],
               ['节目', '节目'],
               ['歌舞', '歌舞'],
               ['冒险', '冒险'],
               ['运动', '运动'],
               ['Season', 'Season'],
               ['犯罪', '犯罪'],
               ['短片', '短片'],
               ['搞笑', '搞笑'],
               ['晚会', '晚会']],
        '地区': [['全部', ''],
               ['大陆', '中国大陆'],
               ['香港', '中国香港'],
               ['台湾', '中国台湾'],
               ['美国', '美国'],
               ['日本', '日本'],
               ['韩国', '韩国'],
               ['其他', '其他']],
        '语言': [['全部', ''],
               ['国语', '国语'],
               ['粤语', '粤语'],
               ['英语', '英语'],
               ['日语', '日语'],
               ['韩语', '韩语'],
               ['法语', '法语'],
               ['其他', '其他']],
        '年份': [['全部', ''],
               ['2027', '2027'],
               ['2026', '2026'],
               ['2025', '2025'],
               ['2024', '2024'],
               ['2023', '2023'],
               ['2022', '2022'],
               ['2021', '2021'],
               ['2020', '2020'],
               ['10年代', '2010_2019'],
               ['00年代', '2000_2009'],
               ['90年代', '1990_1999'],
               ['80年代', '1980_1989'],
               ['更早', '0_1979']],
        '排序': [['综合', '1'], ['最新', '2'], ['最热', '3'], ['评分', '4']]},
 'c6': {'类型': [['王爷太子', '王爷太子'],
               ['霸道总裁', '霸道总裁'],
               ['屌丝逆袭', '屌丝逆袭'],
               ['赘婿系列', '赘婿系列'],
               ['重生系列', '重生系列'],
               ['穿越短剧', '穿越短剧'],
               ['美女总裁', '美女总裁'],
               ['娇妻系列', '娇妻系列'],
               ['龙王系列', '龙王系列'],
               ['都市言情', '都市言情'],
               ['逆袭', '逆袭'],
               ['甜宠', '甜宠'],
               ['虐恋', '虐恋'],
               ['穿越', '穿越'],
               ['重生', '重生'],
               ['剧情', '剧情'],
               ['科幻', '科幻'],
               ['武侠', '武侠'],
               ['爱情', '爱情'],
               ['动作', '动作'],
               ['战争', '战争'],
               ['冒险', '冒险'],
               ['其它', '其它']],
        '排序': [['综合', '1'], ['最新', '2'], ['最热', '3']]}}

_C = {}


def _get(url, ttl=300, ref=None):
    now = time.time()
    hit = _C.get(url)
    if hit and now - hit[0] < ttl:
        return hit[1]
    h = dict(HEAD)
    if ref:
        h['Referer'] = ref
    try:
        r = requests.get(url, headers=h, timeout=20, verify=False)
        if r.status_code != 200:
            return ''
        txt = r.content.decode('utf-8', 'ignore')
    except Exception:
        return ''
    _C[url] = (now, txt)
    return txt


def _img(p):
    if not p or 'placeholder' in p:
        return ''
    if p.startswith('http'):
        return p if '/vod1/' in p else ''
    return IMGS[0] + p if p.startswith('/') else ''


def _clean(t):
    t = re.sub(r'<[^>]+>', '', t or '')
    t = t.replace('&nbsp;', ' ').replace('&amp;', '&')
    return re.sub(r'\s+', ' ', t).strip()


def _bad(s):
    s = str(s or '')
    return (not s) or ('kekys' in s.lower()) or ('可可影视' in s) or (not re.search(r'[\u4e00-\u9fa5]', s))


def _token(force=False):
    now = time.time()
    c = _C.get('__tok')
    if c and not force and now - c[0] < 600:
        return c[1]
    h = _get(HOST + '/', ttl=0 if force else 120)
    m = re.search(r'/search\?k=[^&"]+&(?:amp;)?t=([^"&\']+)', h)
    tok = unquote(m.group(1)) if m else ''
    if tok:
        _C['__tok'] = (now, tok)
    return tok


def _vpic(blk):
    for p in re.findall(r'data-original="([^"]+)"', blk):
        if '/vod1/' in p:
            v = _img(p)
            if v:
                return v
    return ''


def _items(html):
    out = []
    if not html:
        return out
    for m in re.finditer(r'<a href="/detail/(\d+)\.html" class="v-item">(.*?)</a>\s*</div>', html, re.S):
        vid, blk = m.group(1), m.group(2)
        name = ''
        for t in re.findall(r'class="v-item-title"[^>]*>(.*?)</div>', blk, re.S):
            t = _clean(t)
            if not _bad(t):
                name = t
                break
        if not name:
            continue
        rem = ''
        mm = re.search(r'class="v-item-bottom">\s*<span>(.*?)</span>', blk, re.S)
        if mm:
            rem = _clean(mm.group(1))
        out.append({'vod_id': vid, 'vod_name': name, 'vod_pic': _vpic(blk), 'vod_remarks': rem})
    starts = [(m.start(), m.group(1)) for m in
              re.finditer(r'<a href="/detail/(\d+)\.html" class="search-result-item">', html)]
    for i, (pos, vid) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else pos + 6000
        blk = html[pos:end]
        name = ''
        mm = re.search(r'<div class="title">(.*?)</div>', blk, re.S)
        if mm:
            name = _clean(mm.group(1))
        if not name:
            continue
        rem = ''
        cc = re.search(r'search-result-item-header">\s*<div>(.*?)</div>', blk, re.S)
        if cc:
            rem = _clean(cc.group(1))
        out.append({'vod_id': vid, 'vod_name': name, 'vod_pic': _vpic(blk), 'vod_remarks': rem})
    seen = set()
    res = []
    for x in out:
        if x['vod_id'] in seen:
            continue
        seen.add(x['vod_id'])
        res.append(x)
    return res


class Spider(Spider):
    def getName(self):
        return NAME

    def init(self, extend=''):
        pass

    def homeContent(self, filter):
        cls = []
        for tid, nm in CATS:
            cls.append({'type_id': tid, 'type_name': nm, 'type': tid, 'name': nm})
        out = {'class': cls}
        if filter:
            f = {}
            for tid, _ in CATS:
                rows = []
                for k in ('类型', '地区', '语言', '年份', '排序'):
                    vv = (FILTERS.get(tid) or {}).get(k)
                    if not vv:
                        continue
                    rows.append({'key': FKEY[k], 'name': k,
                                 'value': [{'n': n, 'v': v} for n, v in vv]})
                if rows:
                    f[tid] = rows
            out['filters'] = f
        return out

    def homeVideoContent(self):
        urls = []
        for tid, _ in CATS:
            urls.append('%s/show/%s-----2-1.html' % (HOST, tid[1:]))

        pics = []
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=5) as ex:
                for t in ex.map(lambda u: _get(u, ttl=600), urls):
                    pics += _items(t)
        except Exception:
            for u in urls[:3]:
                pics += _items(_get(u, ttl=600))
        seen = set()
        lst = []
        for x in pics:
            if x['vod_id'] in seen:
                continue
            seen.add(x['vod_id'])
            lst.append(x)
        return {'list': lst[:60]}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        ext = extend if isinstance(extend, dict) else {}
        cid = str(tid).lstrip('c') or '1'
        cls = str(ext.get('class') or '').strip()
        area = str(ext.get('area') or '').strip()
        lang = str(ext.get('lang') or '').strip()
        year = str(ext.get('year') or '').strip()
        sort = str(ext.get('sort') or '1').strip() or '1'
        url = '%s/show/%s-%s-%s-%s-%s-%s-%s.html' % (
            HOST, cid, quote(cls, safe=''), quote(area, safe=''), quote(lang, safe=''),
            quote(year, safe=''), sort, pg)
        t = _get(url, ttl=180)
        lst = _items(t)
        if not lst and pg > 1:
            t = _get(url, ttl=0)
            lst = _items(t)
        # 站点分页只给「下一页」，没有总页数：有数据就再放一页，翻空即止
        return {'list': lst, 'page': pg, 'pagecount': (pg + 1) if lst else pg,
                'limit': 18, 'total': len(lst)}

    def searchContent(self, key, quick, pg='1'):
        pg = str(pg or '1')
        tok = _token()
        if not tok:
            return {'list': []}
        url = '%s/search?k=%s&page=%s&t=%s' % (HOST, quote(key, safe=''), pg, quote(tok, safe=''))
        t = _get(url, ttl=120, ref=HOST + '/')
        if not t or 'search-result-item' not in t:
            tok = _token(True)
            url = '%s/search?k=%s&page=%s&t=%s' % (HOST, quote(key, safe=''), pg, quote(tok, safe=''))
            t = _get(url, ttl=0, ref=HOST + '/')
        lst = _items(t)
        try:
            total = int((re.search(r'找到<span[^>]*>\s*(\d+)\s*</span>', t) or [None, '0'])[1])
        except Exception:
            total = len(lst)
        return {'list': lst, 'page': int(pg), 'pagecount': max(1, (total + 17) // 18),
                'limit': 18, 'total': total}

    def detailContent(self, array):
        vid = str(array[0] if isinstance(array, list) else array).strip()
        if not vid.isdigit():
            try:
                vid = base64.urlsafe_b64decode(vid).decode()
            except Exception:
                pass
        t = _get('%s/detail/%s.html' % (HOST, vid), ttl=600)
        if not t:
            return {'list': []}
        name = ''
        mt = re.search(r'<div class="detail-title">(.*?)</div>', t, re.S)
        if mt:
            for s in re.findall(r'<strong[^>]*>(.*?)</strong>', mt.group(1), re.S):
                s = _clean(s)
                if not _bad(s):
                    name = s
                    break
        if not name:
            mm = re.search(r'<title>(.*?)</title>', t, re.S)
            name = _clean(mm.group(1)).split('-')[0] if mm else vid
        pic = ''
        mp = re.search(r'<div class="detail-pic">(.*?)</div>', t, re.S)
        if mp:
            pic = _vpic(mp.group(1))
        year, area, kind = '', '', ''
        for tag in [_clean(x) for x in re.findall(r'class="detail-tags-item">(.*?)</a>', t, re.S)]:
            if not tag:
                continue
            if re.match(r'^\d{4}$', tag):
                if not year:
                    year = tag
            elif tag in AREAS:
                if not area:
                    area = tag
            elif not kind:
                kind = tag.replace(' / ', ',').replace('/', ',')
        desc = ''
        md = re.search(r'<div class="detail-desc">(.*?)</div>', t, re.S)
        if md:
            desc = _clean(md.group(1))
        director, actor = '', ''
        for side, main in re.findall(r'class="detail-info-row-side">(.*?)</div>\s*<div class="detail-info-row-main">(.*?)</div>', t, re.S):
            side = _clean(side)
            v = _clean(re.sub(r'<[^>]+>', ' ', main))
            if '导演' in side and not director:
                director = v
            elif ('主演' in side or '演员' in side) and not actor:
                actor = v

        labels = re.findall(
            r'class="source-item[^"]*">\s*<span class="source-item-label">(.*?)</span>\s*'
            r'<span class="source-item-sublabel">(.*?)</span>\s*<i class="source-item-num">(\d+)</i>',
            t, re.S)
        groups = re.findall(r'<div class="episode-list"[^>]*>(.*?)</div>', t, re.S)
        fr, ur = [], []
        for i, (lb, sub, num) in enumerate(labels):
            if i >= len(groups):
                break
            eps = re.findall(r'href="(/play/[^"]+)"[^>]*>\s*<span>(.*?)</span>', groups[i], re.S)
            if not eps:
                continue
            lb = _clean(lb)
            sub = _clean(sub)
            title = lb + ('·' + sub if sub and sub not in lb else '')
            segs = []
            for j, (pu, pn) in enumerate(eps, 1):
                pn = _clean(pn) or ('第%02d集' % j)
                segs.append('%s$%s%s' % (pn, HOST, pu))
            fr.append('%s %d集' % (title, len(segs)))
            ur.append('#'.join(segs))
        if not fr:
            fr = ['提示']
            ur = ['暂无$none']
        return {'list': [{
            'vod_id': vid, 'vod_name': name, 'vod_pic': pic,
            'vod_year': year, 'vod_area': area, 'type_name': kind,
            'vod_actor': actor, 'vod_director': director, 'vod_content': desc,
            'vod_remarks': (fr[0].rsplit(' ', 1)[-1] if fr else ''),
            'vod_play_from': '$$$'.join(fr),
            'vod_play_url': '$$$'.join(ur),
        }]}

    def playerContent(self, flag, pid, vipFlags=None):
        s = str(pid or '')
        if s.startswith('/'):
            s = HOST + s
        if not s.startswith('http'):
            return {'parse': 0, 'url': '', 'header': {}}
        t = _get(s, ttl=120, ref=HOST + '/')
        url = ''
        m = re.search(r'src:\s*"([^"]+)"', t)
        if m and 'm3u8' in m.group(1):
            url = m.group(1)
        if not url:
            m = re.search(r'(https?://[^"\'\s]+?\.m3u8[^"\'\s]*)', t)
            if m:
                url = m.group(1)
        if not url:
            m = re.search(r'src:\s*"([^"]+)"', t)
            if m:
                url = m.group(1)
        return {'parse': 0, 'url': url, 'header': {'User-Agent': UA, 'Referer': s}}
