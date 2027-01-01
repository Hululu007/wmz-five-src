# -*- coding: utf-8 -*-
# 网飞猫（www.ncat31.com）
# 分类/首页：/channel/<类>.html、/label/new.html（HTML 直出）
# 搜索：/search?k=词&t=<页面签名>&page=N（t 从任意页面 hidden input 里取）
# 详情：/detail/<id>.html（线路 .source-item 与 .episode-list 顺序一一对应）
# 播放：/play/<id>-<src>-<ep>.html 内嵌 xgplayer 的 m3u8 直链（带 sign/timestamp，播放时现取）
import sys
import re
import time
import html as _html
from urllib.parse import quote, urljoin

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

HOST = 'https://www.ncat31.com'
# 站内 /vod1/ 图片真实挂在这两个资源域（主站路径会 403）
RES = 'https://vres.crw279.com'
RES_ALT = 'https://103.39.111.180:51050'
UA = 'Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36'

CATS = [
    ('1', '电影'),
    ('2', '连续剧'),
    ('3', '动漫'),
    ('4', '综艺纪录'),
    ('6', '短剧'),
]

YEARS = ['2027', '2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018']


def _txt(s):
    s = re.sub(r'<[^>]+>', '', str(s or ''))
    s = _html.unescape(s)
    return re.sub(r'\s+', ' ', s).strip()


def _pic_url(u):
    u = str(u or '').strip()
    if not u:
        return ''
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('http'):
        return u
    if u.startswith('/'):
        return RES + u
    return RES + '/' + u


def _clean_name(s):
    """去掉站里插在标题里的广告水印"""
    s = _txt(s)
    s = re.sub(r'[𝕜𝕪𝕤𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡.\s]*[𝕜𝕪𝕤𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡.]*com', '', s, flags=re.I)
    s = re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9\s:：·\-—（）()《》\[\]【】!！?？,.、\'"]+', '', s)
    return re.sub(r'\s+', ' ', s).strip()


class Spider(object):
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9'})
        self._tk = ''
        self._tk_ts = 0

    def getName(self):
        return '网飞猫'

    def init(self, extend=''):
        pass

    def destroy(self):
        pass

    def isVideoFormat(self, url):
        return any(x in str(url) for x in ('.m3u8', '.mp4', '.ts'))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    # ---------------- 基础 ----------------
    def _get(self, url, timeout=18, referer=None):
        if url.startswith('/'):
            url = HOST + url
        h = {'Referer': referer or (HOST + '/')}
        for i in range(3):
            try:
                r = self.s.get(url, headers=h, timeout=timeout, verify=False)
                if r.status_code == 200 and len(r.content) > 800:
                    r.encoding = r.apparent_encoding or 'utf-8'
                    return r.text
                if r.status_code in (301, 302):
                    url = urljoin(url, r.headers.get('Location') or '')
                    continue
            except Exception:
                pass
            time.sleep(0.4)
        return ''

    def _token(self, force=False):
        """搜索签名 t：站内每个页面都会渲染一个 hidden input"""
        if not force and self._tk and time.time() - self._tk_ts < 600:
            return self._tk
        for path in ('/', '/channel/1.html', '/label/new.html'):
            t = self._get(path, timeout=15)
            m = re.search(r'name="t"\s+value="([^"]+)"', t)
            if m:
                self._tk = m.group(1)
                self._tk_ts = time.time()
                return self._tk
        return self._tk

    def _search_page(self, kw, page=1):
        tk = self._token()
        url = '%s/search?k=%s&t=%s&page=%d' % (HOST, quote(kw), quote(tk, safe=''), page)
        txt = self._get(url)
        if '找到' not in txt and 'search-result' not in txt:
            tk = self._token(force=True)
            url = '%s/search?k=%s&t=%s&page=%d' % (HOST, quote(kw), quote(tk, safe=''), page)
            txt = self._get(url)
        return txt

    @staticmethod
    def _parse_cards(txt):
        """分类页 .v-item 与搜索页 .search-result-item 两种卡片统一解析"""
        out = []
        for m in re.finditer(r'<a[^>]+href="(/detail/(\d+)\.html)"[^>]*>(.*?)</a>', txt, re.S):
            vid, body = m.group(2), m.group(3)
            pic = ''
            for pm in re.finditer(r'data-original="([^"]+)"', body):
                u = pm.group(1)
                if 'logo_placeholder' in u or 'logo_horizontal' in u or 'images/p/' in u:
                    continue
                if '/vod' in u or 'cover' in u:
                    pic = _pic_url(u)
                    break
            if not pic:
                pm = re.search(r'data-original="([^"]+)"', body)
                if pm and 'logo_placeholder' not in pm.group(1):
                    pic = _pic_url(pm.group(1))
            name = ''
            # 分类卡片：多个 .v-item-title，隐藏的是广告，取可见的那个
            for tm in re.finditer(r'<div class="v-item-title"([^>]*)>(.*?)</div>', body, re.S):
                if 'display: none' in (tm.group(1) or ''):
                    continue
                c = _clean_name(tm.group(2))
                if c and 'kekys' not in c.lower() and '可可影视' not in c:
                    name = c
                    break
            if not name:
                tm = re.search(r'class="title"[^>]*>(.*?)</div>', body, re.S)
                if tm:
                    c = _clean_name(tm.group(1))
                    name = c if 'kekys' not in c.lower() else ''
            if not name:
                for tm in re.finditer(r'title="([^"]+)"', body):
                    c = _clean_name(tm.group(1))
                    if c and 'kekys' not in c.lower() and '可可影视' not in c and len(c) >= 2:
                        name = c
                        break
            if not name:
                continue
            remark = ''
            rm = re.search(r'class="v-item-bottom"[^>]*>(.*?)</div>', body, re.S)
            if rm:
                remark = _txt(rm.group(1))
            if not remark:
                gm = re.search(r'class="tags"[^>]*>(.*?)</div>', body, re.S)
                if gm:
                    parts = [_txt(x) for x in re.findall(r'<span>(.*?)</span>', gm.group(1), re.S)]
                    parts = [x for x in parts if x]
                    if parts:
                        remark = parts[0]
                        if len(parts) > 2 and parts[-1]:
                            remark += ' ' + parts[-1][:14]
            if not remark:
                gm = re.search(r'search-result-item-header[^>]*>(.*?)</div>', body, re.S)
                if gm:
                    remark = _txt(gm.group(1))[:12]
            out.append({'vod_id': vid, 'vod_name': name, 'vod_pic': pic,
                        'vod_remarks': remark, 'vod_tag': ''})
        return out

    # ---------------- 首页 ----------------
    def homeContent(self, filter):
        classes = [{'type_id': t, 'type_name': n} for t, n in CATS]
        filters = {}
        if filter:
            y = [{'n': '全部', 'v': ''}] + [{'n': v, 'v': v} for v in YEARS]
            for t, _n in CATS:
                filters[t] = [{'key': 'year', 'name': '年份', 'value': y}]
        return {'class': classes, 'filters': filters}

    def homeVideoContent(self):
        out = []
        seen = set()
        for path in ('/label/new.html', '/channel/2.html', '/channel/1.html'):
            txt = self._get(path, timeout=15)
            for it in self._parse_cards(txt):
                if it['vod_id'] in seen:
                    continue
                seen.add(it['vod_id'])
                out.append(it)
                if len(out) >= 30:
                    return {'list': out}
        return {'list': out}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        year = ''
        if isinstance(extend, dict):
            year = str(extend.get('year') or '')
        if pg > 1:
            # 该站分类页没有翻页参数，只有筛选，翻到第 2 页就返回空
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': 48, 'total': 0}
        if year:
            url = '/show/%s----%s--.html' % (tid, year)
        else:
            url = '/channel/%s.html' % tid
        txt = self._get(url)
        vlist = self._parse_cards(txt)
        if not vlist and year:
            txt = self._get('/channel/%s.html' % tid)
            vlist = self._parse_cards(txt)
        return {'list': vlist, 'page': 1, 'pagecount': 1, 'limit': 48, 'total': len(vlist)}

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        txt = self._search_page(key, pg)
        vlist = self._parse_cards(txt)
        total = 0
        m = re.search(r'找到\s*<[^>]*>\s*(\d+)\s*<', txt) or re.search(r'找到\s*(\d+)\s*部', txt)
        if m:
            total = int(m.group(1))
        pagecount = max(1, min(60, (total + 17) // 18)) if total else max(1, pg)
        if not vlist:
            pagecount = max(1, pg - 1)
        return {'list': vlist, 'page': pg, 'pagecount': pagecount, 'limit': 18, 'total': total}

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '')
        m = re.search(r'(\d+)', vid)
        if not m:
            return {'list': []}
        vid = m.group(1)
        txt = self._get('/detail/%s.html' % vid)
        if not txt:
            return {'list': []}

        name = ''
        tm = re.search(r'<title>\s*(.+?)\s*[-_|]', txt)
        if tm:
            name = _clean_name(tm.group(1))
        if not name:
            for s in re.findall(r'<div class="detail-title"[^>]*>(.*?)</div>', txt, re.S):
                for strong in re.findall(r'<strong>(.*?)</strong>', s, re.S):
                    c = _clean_name(strong)
                    if c and 'com' not in c.lower() and len(c) >= 2:
                        name = c
                        break
                if name:
                    break
        pic = ''
        pm = re.search(r'class="detail-pic".*?data-original="([^"]+)"', txt, re.S)
        if pm:
            pic = _pic_url(pm.group(1))
        tags = [_txt(x) for x in re.findall(r'class="detail-tags-item"[^>]*>(.*?)</a>', txt, re.S)]
        tags = [x for x in tags if x]
        AREAS = ('中国大陆', '大陆', '香港', '台湾', '美国', '英国', '日本', '韩国', '泰国',
                 '法国', '德国', '印度', '俄罗斯', '加拿大', '澳大利亚', '新加坡', '其他')
        year = area = kind = ''
        for x in tags:
            if not year and re.fullmatch(r'(19|20)\d{2}', x):
                year = x
            elif x in AREAS:
                if not area:
                    area = x
            elif x.endswith('地区'):
                if not area:
                    area = x
            else:
                kind = (kind + '/' + x) if kind else x

        desc = ''
        dm = re.search(r'class="detail-desc"[^>]*>(.*?)</div>', txt, re.S)
        if dm:
            desc = _txt(dm.group(1))

        def _row(label):
            mm = re.search(r'class="detail-info-row-side"[^>]*>\s*%s[:：]?\s*</div>\s*<div class="detail-info-row-main"[^>]*>(.*?)</div>' % label, txt, re.S)
            return _txt(mm.group(1)) if mm else ''

        director = _row('导演')
        actor = _row('演员')

        # 线路：.source-item 与 .episode-list 顺序一一对应
        lines = re.findall(r'<span class="source-item-label">([^<]+)</span>', txt)
        blocks = re.findall(r'<div class="episode-list"[^>]*>(.*?)</div>', txt, re.S)
        froms, urls = [], []
        for i, blk in enumerate(blocks):
            eps = re.findall(r'<a[^>]+href="(/play/[^"]+)"[^>]*>(.*?)</a>', blk, re.S)
            if not eps:
                continue
            label = _clean_name(lines[i]) if i < len(lines) else ('线路%d' % (i + 1))
            label = label or ('线路%d' % (i + 1))
            items = []
            for n, (u, body) in enumerate(eps, 1):
                ep = _txt(body) or ('第%d集' % n)
                items.append('%s$%s' % (ep, u))
            froms.append(label)
            urls.append('#'.join(items))

        content = ' '.join([x for x in [('年份 ' + year) if year else '', ('地区 ' + area) if area else '',
                                       ('类型 ' + kind) if kind else '', ('导演 ' + director) if director else '',
                                       ('演员 ' + actor) if actor else '', desc] if x])
        first_n = len(urls[0].split('#')) if urls else 0
        remarks = ''
        if first_n:
            remarks = '%d集' % first_n
            if len(froms) > 1:
                remarks += '·%d线路' % len(froms)
        else:
            remarks = '暂无线路'
        if not froms:
            froms = ['提示']
            urls = ['该片暂无可用播放线路$none']
        return {'list': [{
            'vod_id': vid, 'vod_name': name, 'vod_pic': pic,
            'vod_year': year, 'vod_area': area, 'vod_remarks': remarks,
            'vod_content': content, 'vod_actor': actor, 'vod_director': director,
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }]}

    # ---------------- 播放 ----------------
    def playerContent(self, flag, id, vipFlags):
        raw = str(id or '').strip()
        if raw.startswith('http'):
            url = raw
        elif raw.startswith('/'):
            url = HOST + raw
        else:
            url = HOST + '/' + raw.lstrip('/')
        txt = self._get(url, referer=HOST + '/')
        cand = ''
        for pat in (r'src\s*:\s*"([^"]*?\.m3u8[^"]*)"',
                    r'src\s*:\s*\'([^\']*?\.m3u8[^\']*)\'',
                    r'"(https?://[^"]*?\.m3u8[^"]*)"'):
            m = re.search(pat, txt)
            if m:
                cand = m.group(1)
                break
        if not cand:
            for pat in (r'src\s*:\s*"([^"]*?\.mp4[^"]*)"', r'"(https?://[^"]*?\.mp4[^"]*)"'):
                m = re.search(pat, txt)
                if m:
                    cand = m.group(1)
                    break
        if not cand:
            return {'parse': 1, 'url': url, 'header': {}}
        cand = cand.replace('\\/', '/')
        return {'parse': 0, 'playUrl': '', 'url': cand,
                'header': {'User-Agent': UA, 'Referer': HOST + '/'}, 'jx': 0}


if __name__ == '__main__':
    import warnings
    warnings.filterwarnings('ignore')
    requests.packages.urllib3.disable_warnings()
    sp = Spider()
    print('== 分类')
    print(sp.homeContent(True)['class'])
    print('== 首页推荐')
    v = sp.homeVideoContent()
    print(len(v['list']), [(x['vod_name'], x['vod_remarks']) for x in v['list'][:3]])
    print('== 分类页')
    c = sp.categoryContent('2', '1', False, {})
    print(len(c['list']), [(x['vod_name'], x['vod_remarks']) for x in c['list'][:3]])
    print('== 搜索')
    sr = sp.searchContent('庆余年', False, '1')
    print(sr['total'], sr['pagecount'], [(x['vod_name'], x['vod_remarks']) for x in sr['list'][:3]])
