# -*- coding: utf-8 -*-
# 小蜜蜂·壳入口（远端 gz 包）：网络拉 GitHub 卡的时候，只传 ~490KB 压缩体再本地解压
# 真正代码在 src/xmb.py.gz，改代码只推那个，这个壳基本不用动
import gzip
import urllib.request

_RAW = 'https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/xmb.py.gz'
_MIRRORS = ('https://gh-proxy.com/', 'https://wget.la/', '')
_Q = '?f=xmb.py.gz&r=644&k=644i'

_CODE = ''
for _m in _MIRRORS:
    _u = (_m + _RAW if _m else _RAW) + _Q
    try:
        _req = urllib.request.Request(_u, headers={'User-Agent': 'okhttp/3.12.0'})
        with urllib.request.urlopen(_req, timeout=14) as _r:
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
