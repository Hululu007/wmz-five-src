#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import base64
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

_TX_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/tencent.py?v=1425&k=tqJ')
_NS = {}


def _tx():
    if _NS.get('_ok'):
        return _NS
    for _ in range(2):
        try:
            src = requests.get(_TX_URL, timeout=30).text
        except Exception:
            src = ''
        if not src:
            continue
        try:
            ns = {'__name__': 'tx_mod'}
            exec(compile(src, 'tx_mod.py', 'exec'), ns)
            _NS.update(ns)
            _NS['_ok'] = True
        except Exception:
            pass
        break
    return _NS

NAME = '八零·夸克4K'


class Spider(Spider):
    def __init__(self):
        pass

    def getName(self):
        return NAME

    def init(self, extend=""):
        pass

    def homeContent(self, filter):
        return {'class': [{'type_id': 'bl', 'type_name': NAME}]}

    def homeVideoContent(self):
        return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        return {'list': [], 'page': int(pg or 1), 'pagecount': 1, 'limit': 90, 'total': 0}

    def searchContent(self, key, quick, pg='1'):
        ns = _tx()
        f = ns.get('_bl_search_ids')
        out = []
        if f:
            try:
                for t, vid, site in (f(key) or [])[:30]:
                    enc = base64.urlsafe_b64encode(str(t).encode('utf-8')).decode('ascii')
                    out.append({'vod_id': enc, 'vod_name': t, 'vod_pic': '', 'vod_remarks': NAME})
            except Exception:
                pass
        return {'list': out}

    def detailContent(self, array):
        ns = _tx()
        out = []
        for vid in array:
            try:
                name = base64.urlsafe_b64decode(str(vid).encode('ascii')).decode('utf-8')
            except Exception:
                continue
            files = []
            try:
                files = ns.get('_bl_files')(name) or []
            except Exception:
                files = []
            eps = ['第%d集$B|%s|%d' % (k, quote(name, safe=''), k) for k in range(1, len(files) + 1)]
            out.append({'vod_id': vid, 'vod_name': name, 'vod_pic': '',
                        'vod_remarks': '共%d集' % len(files) if files else '',
                        'vod_play_from': '%s %d集' % (NAME, len(files)) if files else '提示',
                        'vod_play_url': '#'.join(eps) if eps else '暂无$none'})
        return {'list': out}

    def playerContent(self, flag, pid, vipFlags=None):
        ns = _tx()
        s = str(pid or '')
        if s.startswith('B|'):
            try:
                _p, name, ep = s.split('|', 2)
                r = ns.get('_bl_play_idx')(unquote(name), int(ep), 0)
                if r and str(r.get('url') or '').startswith('http'):
                    r.setdefault('parse', 0)
                    return r
            except Exception:
                pass
        return {'parse': 1, 'url': '', 'header': {}}
