# coding=utf-8
# 小蜜蜂（Kishuto 聚合引擎）整站源：首页/分类/搜索/详情/播放 全部走小蜜蜂
import json
import time

_XMB_URL = 'https://gh-proxy.com/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/xmb.py'
_CACHE = {}


def _kv_get(k):
    try:
        return _CACHE.get(k)
    except Exception:
        return None


class Spider:
    def __init__(self):
        self._xf = None
        self._err = ''

    def init(self, extend=''):
        self.extend = extend or ''
        self._load()

    def _load(self):
        if self._xf is not None:
            return self._xf
        try:
            src = None
            try:
                src = self.getCache('xmb_src')
            except Exception:
                src = None
            if not isinstance(src, str) or len(src) < 100000:
                import requests
                src = requests.get(_XMB_URL, timeout=60,
                                   headers={'User-Agent': 'okhttp/4.12.0'}).text
                try:
                    self.setCache('xmb_src', src)
                except Exception:
                    pass
            if not isinstance(src, str) or len(src) < 100000:
                self._err = 'download'
                return None
            ns = {'__name__': 'xmb_emb'}
            exec(compile(src, 'xmb_emb.py', 'exec'), ns)
            cls = ns.get('Spider')
            if cls is None:
                self._err = 'noclass'
                return None
            m = cls()
            try:
                m.init(self.extend)
            except Exception:
                pass
            self._xf = getattr(m, '_xf', None)
            return self._xf
        except Exception as e:
            self._err = str(e)[:60]
            return None

    # ---------------- 入口 ----------------
    def homeContent(self, filter):
        xf = self._load()
        if not xf:
            return {'class': [], 'list': [], 'msg': self._err}
        try:
            return xf.homeContent(filter)
        except Exception as e:
            return {'class': [], 'list': [], 'msg': str(e)[:60]}

    def homeVideoContent(self):
        xf = self._load()
        if not xf:
            return []
        try:
            r = xf.homeContent(False) or {}
            return r.get('list') or []
        except Exception:
            return []

    def categoryContent(self, tid, pg, filter, extend):
        xf = self._load()
        if not xf:
            return {'list': []}
        try:
            return xf.categoryContent(tid, pg, filter, extend or {})
        except Exception:
            return {'list': []}

    def searchContent(self, key, quick=False, pg='1'):
        xf = self._load()
        if not xf:
            return {'list': []}
        try:
            return xf.searchContent(key, quick, pg)
        except Exception:
            return {'list': []}

    def detailContent(self, ids):
        xf = self._load()
        if not xf:
            return {'list': []}
        try:
            return xf.detailContent(ids)
        except Exception:
            return {'list': []}

    def playerContent(self, flag, id, vipFlags):
        xf = self._load()
        if not xf:
            return {'parse': 1, 'url': id, 'jx': 1}
        try:
            return xf.playerContent(flag, id, vipFlags)
        except Exception:
            return {'parse': 1, 'url': id, 'jx': 1}
