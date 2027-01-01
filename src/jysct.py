# -*- coding: utf-8 -*-
# Y5影院（www.jysct15.com）
# 前端 Next.js，业务全走 /api/mw-movie/anonymous/*，请求头需 client-type + t + sign + deviceId
# 签名算法（前端 sign/requestUseSign）：
#   raw = 按 key 升序拼接 "k=v&k=v" + "&key=<SIGN_KEY>&t=<毫秒时间戳>"
#   sign = sha1( md5(raw) )        # 内层 md5 取 hex 字符串，外层 sha1 再算
# 分类：/anonymous/video/list（type1=1电影 2电视剧 3综艺 4动漫 88短剧，可叠 v_class/year/area）
# 搜索：/anonymous/video/searchByWord?keyword=
# 详情：/anonymous/video/detail?id=  → episodeList[{nid,name,sort}]
# 播放：/anonymous/v2/video/episode/url?clientType=1&id=<vodId>&nid=<nid> → 1080/720 m3u8 直链
import sys
import re
import time
import json
import uuid
import hashlib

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

HOST = 'https://www.jysct15.com'
SIGN_KEY = 'cb808529bae6b6be45ecfab29a4889bc'
UA = 'Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36'

CATS = [
    ('1', '电影'),
    ('2', '电视剧'),
    ('3', '综艺'),
    ('4', '动漫'),
    ('88', '短剧'),
]

AREAS = ['中国大陆', '美国', '韩国', '日本', '中国香港', '中国台湾', '泰国', '英国', '法国', '其它']
YEARS = ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018']

HOME_ORDER = [
    'homeNewMoviePageData',
    'homeBroadcastPageData',
    'newestTvPageData',
    'newestVarietyPageData',
    'newestCartoonPageData',
    'newestShortTvPageData',
    'homeManagerPageData',
    'homeTrailerPageData',
]


def _txt(s):
    if not s:
        return ''
    s = re.sub(r'<br\s*/?>', '\n', str(s), flags=re.I)
    s = re.sub(r'</p>', '\n', s, flags=re.I)
    s = re.sub(r'<[^>]+>', '', s)
    s = s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"').replace('&#39;', "'")
    s = re.sub(r'[ \t\r\xa0]+', ' ', s)
    s = re.sub(r'\n{3,}', '\n\n', s)
    return s.strip()


class Spider(Spider):

    def init(self, extend=""):
        self.extend = extend or ''
        self.host = HOST
        ext = {}
        try:
            if isinstance(extend, str) and extend.strip().startswith('{'):
                ext = json.loads(extend)
        except Exception:
            ext = {}
        if isinstance(ext, dict) and ext.get('host'):
            self.host = str(ext['host']).rstrip('/')
        self.api = self.host + '/api/mw-movie'
        self.device = str(uuid.uuid4())
        self.plots = {}
        self.s = requests.Session()
        self.s.verify = False
        self.s.headers.update({
            'client-type': '3',
            'deviceId': self.device,
            'User-Agent': UA,
            'Referer': self.host + '/',
            'Origin': self.host,
            'Accept': 'application/json, text/plain, */*',
        })

    # ---------- 签名 / 请求 ----------
    def _hdr(self, params):
        p = {}
        for k, v in (params or {}).items():
            if v is None or v == '':
                continue
            p[k] = str(v)
        body = '&'.join('%s=%s' % (k, p[k]) for k in sorted(p))
        t = str(int(time.time() * 1000))
        raw = (body + '&' if body else '') + 'key=%s&t=%s' % (SIGN_KEY, t)
        sign = hashlib.sha1(hashlib.md5(raw.encode('utf-8')).hexdigest().encode('utf-8')).hexdigest()
        return p, {'t': t, 'sign': sign, 'authorization': '', 'deviceId': self.device}

    def _get(self, path, params=None, tries=3):
        for i in range(tries):
            p, hd = self._hdr(params)
            try:
                r = self.s.get(self.api + path, params=p, headers=hd, timeout=12)
                j = r.json()
                if isinstance(j, dict) and j.get('code') == 200:
                    return j.get('data')
                # 122001 签名失败（多为时间戳偏移/值含特殊字符）→ 重试
                if isinstance(j, dict) and j.get('code') == 122001 and i + 1 < tries:
                    time.sleep(0.3)
                    continue
                return None
            except Exception:
                if i + 1 < tries:
                    time.sleep(0.3)
                    continue
                return None

    # ---------- 字段组装 ----------
    def _vod(self, it):
        if not isinstance(it, dict):
            return None
        vid = it.get('vodId')
        if not vid:
            return None
        tot = it.get('vodTotal') or 0
        rem = (it.get('vodRemarks') or '').strip()
        if not rem and tot:
            rem = '共%s集' % tot
        if not rem:
            if str(it.get('typeId1')) == '1':
                rem = 'HD'
            else:
                rem = (it.get('vodClass') or '').split(',')[0].strip()
        return {
            'vod_id': str(vid),
            'vod_name': (it.get('vodName') or '').strip(),
            'vod_pic': it.get('vodPic') or '',
            'vod_remarks': rem,
            'vod_year': str(it.get('vodYear') or ''),
            'vod_area': it.get('vodArea') or '',
            'vod_type': it.get('typeName') or '',
            'vod_actor': it.get('vodActor') or '',
            'vod_director': it.get('vodDirector') or '',
        }

    def _plot_list(self, tid):
        if tid in self.plots:
            return self.plots[tid]
        arr = []
        d = self._get('/anonymous/get/filer/getClassByType', {'type1': tid})
        if isinstance(d, list):
            for it in d:
                if not isinstance(it, dict):
                    continue
                name = (it.get('itemText') or '').strip()
                if it.get('dictCode') == 'FILTER_PLOT' and name and name != '全部':
                    arr.append({'n': name, 'v': name})
        self.plots[tid] = arr[:18]
        return self.plots[tid]

    def _filters(self, tid):
        f = [{'key': 'plot', 'name': '题材',
              'value': [{'n': '全部', 'v': ''}] + self._plot_list(tid)}]
        f.append({'key': 'year', 'name': '年份',
                  'value': [{'n': '全部', 'v': ''}] + [{'n': y, 'v': y} for y in YEARS]})
        f.append({'key': 'area', 'name': '地区',
                  'value': [{'n': '全部', 'v': ''}] + [{'n': a, 'v': a} for a in AREAS]})
        return f

    # ---------- 首页 ----------
    def homeContent(self, filter):
        cats = [{'type_id': tid, 'type_name': name} for tid, name in CATS]
        filters = {}
        if filter:
            for tid, _ in CATS:
                filters[tid] = self._filters(tid)
        vs, seen = [], set()
        d = self._get('/anonymous/v1/home/all/list', {'clientType': 1, 'pageNum': 1})
        if isinstance(d, dict):
            for k in HOME_ORDER:
                blk = d.get(k) or {}
                for it in (blk.get('list') or []):
                    v = self._vod(it)
                    if v and v['vod_id'] not in seen and v['vod_name']:
                        seen.add(v['vod_id'])
                        vs.append(v)
        return {'class': cats, 'filters': filters, 'list': vs[:60]}

    def homeVideoContent(self):
        return {'list': self.homeContent(False).get('list', [])}

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        ext = extend or {}
        p = {'pageNum': pg, 'pageSize': 30, 'type1': tid}
        if ext.get('plot'):
            p['v_class'] = ext['plot']
        if ext.get('year'):
            p['year'] = ext['year']
        if ext.get('area'):
            p['area'] = ext['area']
        d = self._get('/anonymous/video/list', p)
        lst, total = [], 0
        if isinstance(d, dict):
            total = int(d.get('totalCount') or 0)
            for it in (d.get('list') or []):
                v = self._vod(it)
                if v and v['vod_name']:
                    lst.append(v)
        return {
            'list': lst,
            'page': pg,
            'pagecount': max(1, (total + 29) // 30) if total else 9999,
            'limit': 30,
            'total': total or len(lst),
        }

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        pg = int(pg or 1)
        d = self._get('/anonymous/video/searchByWord',
                      {'keyword': key, 'pageNum': pg, 'pageSize': 20})
        lst, seen = [], set()
        if isinstance(d, dict):
            for k in ('result', 'typeResult'):
                blk = d.get(k) or {}
                for it in (blk.get('list') or []):
                    v = self._vod(it)
                    if v and v['vod_name'] and v['vod_id'] not in seen:
                        seen.add(v['vod_id'])
                        lst.append(v)
        return {'list': lst, 'page': pg}

    # ---------- 详情 ----------
    def detailContent(self, ids):
        vid = str(ids[0]).strip()
        d = self._get('/anonymous/video/detail', {'id': vid})
        if not isinstance(d, dict):
            return {'list': []}
        eps = d.get('episodeList') or []
        eps = [e for e in eps if isinstance(e, dict)]
        eps.sort(key=lambda x: (x.get('sort') or 0))
        urls = []
        for i, e in enumerate(eps, 1):
            nm = str(e.get('name') or i).strip()
            if re.fullmatch(r'\d+(\.\d+)?', nm):
                nm = '第%s集' % nm
            urls.append('%s$%s|%s' % (nm, d.get('vodId') or vid, e.get('nid')))
        tot = d.get('vodTotal') or len(eps)
        rem = (d.get('vodRemarks') or '').strip() or ('更新至%s集' % tot if tot else '')
        vod = {
            'vod_id': str(d.get('vodId') or vid),
            'vod_name': (d.get('vodName') or '').strip(),
            'vod_pic': d.get('vodPic') or '',
            'type_name': d.get('typeName') or '',
            'vod_year': str(d.get('vodYear') or ''),
            'vod_area': d.get('vodArea') or '',
            'vod_lang': d.get('vodLang') or '',
            'vod_remarks': rem,
            'vod_actor': d.get('vodActor') or '',
            'vod_director': d.get('vodDirector') or '',
            'vod_score': str(d.get('vodScore') or ''),
            'vod_content': _txt(d.get('vodContent')),
            'vod_play_from': 'Y5影院',
            'vod_play_url': '#'.join(urls),
        }
        return {'list': [vod]}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags):
        parts = str(id).split('|')
        vid = parts[0]
        nid = parts[1] if len(parts) > 1 else ''
        d = self._get('/anonymous/v2/video/episode/url',
                      {'clientType': 1, 'id': vid, 'nid': nid})
        best, bestres = '', -1
        if isinstance(d, dict):
            for it in (d.get('list') or []):
                if not isinstance(it, dict):
                    continue
                u = it.get('url') or ''
                if not u.startswith('http'):
                    continue
                try:
                    rs = int(it.get('resolution') or 0)
                except Exception:
                    rs = 0
                if rs > bestres:
                    bestres, best = rs, u
        if not best:
            return {'parse': 0, 'jx': 0, 'url': '', 'header': {}}
        return {
            'parse': 0,
            'jx': 0,
            'url': best,
            'header': {'User-Agent': UA, 'Referer': self.host + '/'},
        }
