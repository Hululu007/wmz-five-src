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
            import typing as _ty
            for _a, _b in (('dict[', 'Dict['), ('list[', 'List['),
                           ('tuple[', 'Tuple['), ('set[', 'Set['),
                           ('type[', 'Type[')):
                src = src.replace(_a, _b)
            ns = {'__name__': 'xmb_emb', 'Dict': _ty.Dict, 'List': _ty.List,
                  'Tuple': _ty.Tuple, 'Set': _ty.Set, 'Type': _ty.Type,
                  'Optional': _ty.Optional, 'Any': _ty.Any}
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
            r = xf.detailContent(ids)
            v = ((r or {}).get('list') or [None])[0]
            if v:
                self._cur = v.get('vod_name') or ''
                try:
                    self.setCache('xmf_last', self._cur)
                except Exception:
                    pass
                # 线路只留一条，避免壳逐条预播放卡住
                f = [z for z in (v.get('vod_play_from') or '').split('$$$') if z]
                u = (v.get('vod_play_url') or '').split('$$$')
                if len(f) > 1:
                    pick = 0
                    for want in ('小山·蓝光4K【推荐】', '影探·移动云·4K', '小山·4K'):
                        if want in f:
                            pick = f.index(want)
                            break
                    v['vod_play_from'] = f[pick]
                    v['vod_play_url'] = u[pick] if pick < len(u) else ''
            return r
        except Exception:
            return {'list': []}

    # ---------------- 播放兜底：影探云盘直链 ----------------
    _YT_URL = 'https://gh-proxy.com/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/yt4k.py'

    def _yt(self):
        obj = getattr(self, '_yt_obj', None)
        if obj is not None:
            return obj or None
        self._yt_obj = False
        try:
            src = None
            try:
                src = self.getCache('yt_src')
            except Exception:
                src = None
            if not isinstance(src, str) or len(src) < 5000:
                import requests
                src = requests.get(self._YT_URL, timeout=30,
                                   headers={'User-Agent': 'okhttp/4.12.0'}).text
                try:
                    self.setCache('yt_src', src)
                except Exception:
                    pass
            ns = {'__name__': 'yt_emb'}
            exec(compile(src, 'yt_emb.py', 'exec'), ns)
            o = ns['Spider']()
            try:
                o.init('')
            except Exception:
                pass
            self._yt_obj = o
            return o
        except Exception:
            return None

    def _yt_play(self, name, ep):
        yt = self._yt()
        if not yt or not name:
            return ''
        try:
            r = yt.searchContent(name, False, '1') or {}
            best = None
            for it in (r.get('list') or [])[:5]:
                if (it.get('vod_name') or '').strip() == name:
                    best = it
                    break
            if best is None and (r.get('list') or []):
                best = r['list'][0]
            if not best:
                return ''
            d = yt.detailContent([best.get('vod_id')]) or {}
            v = (d.get('list') or [None])[0]
            if not v:
                return ''
            fs = [z for z in (v.get('vod_play_from') or '').split('$$$') if z]
            us = (v.get('vod_play_url') or '').split('$$$')
            for want in ('高码云', '联通云', '移动云'):
                if want in fs:
                    i = fs.index(want)
                    eps = [x for x in (us[i] or '').split('#') if x]
                    if eps:
                        pick = eps[min(max(int(ep) - 1, 0), len(eps) - 1)]
                        pr = yt.playerContent(want, pick.split('$', 1)[1], None) or {}
                        u = str(pr.get('url') or '')
                        if u.startswith('http') and 'ym4kjx.lyyytv.cn' not in u:
                            return u
        except Exception:
            pass
        return ''

    def playerContent(self, flag, id, vipFlags):
        xf = self._load()
        res = None
        if xf:
            try:
                res = xf.playerContent(flag, id, vipFlags)
            except Exception:
                res = None
        if res and str(res.get('url') or '').startswith('http'):
            return res
        # 小蜜蜂自己的播放链是残缺的，取不到流就用影探云盘顶上
        raw = str(id or '')
        ep = 1
        try:
            import re as _re
            _m = _re.search(r'(\d+)', raw.split('$')[0])
            if _m:
                ep = int(_m.group(1))
        except Exception:
            ep = 1
        name = getattr(self, '_cur', '') or ''
        if not name:
            try:
                name = self.getCache('xmf_last') or ''
            except Exception:
                name = ''
        u = ''
        try:
            u = self._yt_play(name, ep)
        except Exception:
            u = ''
        if u:
            return {'parse': 0, 'url': u, 'jx': 0, 'header': {'User-Agent': 'okhttp/4.12.0'}}
        return res or {'parse': 1, 'url': id, 'jx': 1}
