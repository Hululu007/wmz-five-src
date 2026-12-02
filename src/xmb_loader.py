# -*- coding: utf-8 -*-
# 小蜜蜂·壳入口：代码体放国内 CDN（先 aka，再 GitHub 兜底），只传 ~490KB 的 gz
# 改代码只需重推 xmb.py.gz 并改下面 _AKA 这一行
import gzip
import urllib.request

_AKA = 'https://aka.doubaocdn.com/s/XXxMisrkZd'
_RAW = 'https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/xmb.py.gz'
_FALLBACK = ('https://gh-proxy.com/', 'https://wget.la/', '')

_URLS = [_AKA]
for _m in _FALLBACK:
    _URLS.append((_m + _RAW if _m else _RAW) + '?f=xmb.py.gz&r=645&k=645j')

_CODE = ''
for _u in _URLS:
    try:
        _req = urllib.request.Request(_u, headers={'User-Agent': 'okhttp/3.12.0'})
        with urllib.request.urlopen(_req, timeout=12) as _r:
            _raw = _r.read()
        if _raw[:2] == b'\x1f\x8b':
            _raw = gzip.decompress(_raw)
        _txt = _raw.decode('utf-8', 'ignore')
        if 'class Spider' in _txt:
            _CODE = _txt
            break
    except Exception:
        continue

if _CODE:
    exec(compile(_CODE, 'xmb_remote.py', 'exec'), globals())
else:
    class Spider(object):
        def __init__(self, *a, **k):
            pass

        def init(self, extend=''):
            pass

        def getName(self):
            return '小蜜蜂·源加载失败'

        def homeContent(self, filter=True):
            return {'class': []}

        def homeVideoContent(self):
            return {'list': []}

        def categoryContent(self, tid, pg='1', filter=True, extend=None):
            return {'list': []}

        def searchContent(self, key, quick=True, pg='1'):
            return {'list': []}

        def detailContent(self, ids):
            return {'list': []}

        def playerContent(self, flag, pid, vipFlags=None):
            return {'parse': 0, 'jx': 0, 'url': ''}
