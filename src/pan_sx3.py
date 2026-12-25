# coding = utf-8
# 双星 · 剧透社（1.star2.cn）自己的片库，不再借腾讯/优酷
# 列表/搜索/详情：抓 1.star2.cn 的 HTML（分类 dj/ju/zy/mv/rh/ym/wj/dm）
# 播放：详情页「影片地址」里的 夸克网盘 / UC网盘 分享 → 网盘官方接口直取直链（parse=0）
import sys
import re
import base64
import json
import time
import html as _html_mod
from urllib.parse import quote, unquote

import requests

sys.path.append('..')
try:
    from base.spider import Spider
except Exception:
    class Spider(object):
        def init(self, extend=""):
            pass

BASE = 'https://1.star2.cn'
UA_PC = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
         '(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36')
UA_PAN = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) quark-cloud-drive/3.14.2 Chrome/112.0.0.0 Safari/537.36'

CATS = [('dj', '短剧'), ('ju', '国剧'), ('zy', '综艺'), ('mv', '电影'),
        ('rh', '韩日'), ('ym', '英美'), ('wj', '外剧'), ('dm', '动漫')]

PAN_MARKS = (('pan.quark.cn', '夸克网盘'), ('quark', '夸克网盘'),
             ('uc.cn', 'UC网盘'), ('pan.baidu.com', '百度网盘'),
             ('aliyundrive', '阿里云盘'), ('alipan', '阿里云盘'))
VIDEO_EXT = ('.mp4', '.mkv', '.m3u8', '.ts', '.avi', '.rmvb', '.mov', '.flv', '.wmv', '.m4v')


def _sess():
    s = requests.Session()
    s.headers.update({'User-Agent': UA_PC,
                      'Referer': BASE + '/',
                      'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
                      'Accept-Language': 'zh-CN,zh;q=0.9'})
    return s


def _get(s, url, timeout=12):
    for _ in range(2):
        try:
            r = s.get(url, timeout=timeout, allow_redirects=True)
            r.encoding = 'utf-8'
            if r.status_code == 200 and r.text:
                return r.text
        except Exception:
            time.sleep(0.4)
    return ''


def _txt(x):
    x = re.sub(r'<[^>]+>', '', x or '')
    x = _html_mod.unescape(x)
    return re.sub(r'\s+', ' ', x).strip()


# ---------------- 列表 / 搜索解析 ----------------
_RE_ITEM = re.compile(r'<li[^>]+class="[^"]*item[^"]*"[^>]*>(.*?)</li>', re.S)
_RE_A = re.compile(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_RE_IMG = re.compile(r'<img[^>]+(?:data-src|src)="([^"]+)"', re.I)
_RE_TIME = re.compile(r'<span[^>]+class="[^"]*(?:time|erx-num-font)[^"]*"[^>]*>(.*?)</span>', re.S)
_RE_SLUG = re.compile(r'/([a-z]{2})/(\d+)', re.I)


def _b64(u):
    return base64.urlsafe_b64encode(str(u).encode('utf-8')).decode('ascii').rstrip('=')


def _unb64(t):
    t = str(t) + '=' * (-len(str(t)) % 4)
    try:
        return base64.urlsafe_b64decode(t.encode('ascii')).decode('utf-8')
    except Exception:
        return ''


def _mk_id(url):
    """详情页 URL 直接用 base64 装进 vod_id，避免猜站点路由"""
    return 'b' + _b64(url or '')


def _id_url(vid):
    vid = str(vid or '')
    if vid.startswith('b') and len(vid) > 8:
        u = _unb64(vid[1:])
        if u.startswith('http'):
            return u
    m = re.match(r'^([a-z]{2})_(\d+)$', vid)
    if m:
        return '%s/%s/%s.html' % (BASE, m.group(1), m.group(2))
    if vid.startswith('http'):
        return vid
    return '%s/%s' % (BASE, vid.lstrip('/'))


def _parse_items(html, base=BASE):
    out = []
    for m in _RE_ITEM.finditer(html or ''):
        blk = m.group(1)
        a = _RE_A.search(blk)
        if not a:
            continue
        href = a.group(1)
        name = _txt(a.group(2))
        if not name or not href:
            continue
        if href.startswith('/'):
            href = base + href
        pic = ''
        im = _RE_IMG.search(blk)
        if im:
            pic = im.group(1)
            if pic.startswith('//'):
                pic = 'https:' + pic
            elif pic.startswith('/'):
                pic = base + pic
        rem = ''
        tm = _RE_TIME.search(blk)
        if tm:
            rem = _txt(tm.group(1))
        if rem and rem in name:
            name = name.replace(rem, '').strip()
        name = re.sub(r'^\d{4}-\d{2}-\d{2}\s*', '', name).strip()
        if not name:
            continue
        out.append({'vod_id': _mk_id(href), 'vod_name': name, 'vod_pic': pic,
                    'vod_remarks': rem, 'vod_play_from': '剧透社',
                    'vod_play_url': '', '_url': href})
    # 没命中 li.item 时兜底：整页 a 里挑带两位分类+数字的
    if not out:
        for a in _RE_A.finditer(html or ''):
            href, name = a.group(1), _txt(a.group(2))
            if not name or len(name) < 2 or len(name) > 40:
                continue
            if _RE_SLUG.search(href) and 'search' not in href:
                out.append({'vod_id': _mk_id(href), 'vod_name': name, 'vod_pic': '',
                            'vod_remarks': '', 'vod_play_from': '剧透社',
                            'vod_play_url': '', '_url': href})
    return out


def _parse_pages(html):
    """分页：取最大页码"""
    pg = 1
    for m in re.finditer(r'page/(\d+)', html or ''):
        try:
            pg = max(pg, int(m.group(1)))
        except Exception:
            pass
    return pg


# ---------------- 夸克 / UC 网盘直链 ----------------
class _Pan(object):
    APIS = {
        'quark': ('https://drive-pc.quark.cn/1/clouddrive', 'https://pan.quark.cn'),
        'uc': ('https://pc-api.uc.cn/1/clouddrive', 'https://drive.uc.cn'),
    }

    def __init__(self, kind):
        self.kind = kind
        self.api, self.ref = self.APIS[kind]
        self.s = requests.Session()
        self.s.headers.update({'User-Agent': UA_PAN, 'Referer': self.ref + '/',
                               'Content-Type': 'application/json'})

    @staticmethod
    def pwd_id(url):
        m = re.search(r'/(?:s|list/share)/([0-9A-Za-z_-]+)', url or '')
        if m:
            return m.group(1)
        m = re.search(r'[?&]pwd_id=([0-9A-Za-z_-]+)', url or '')
        return m.group(1) if m else ''

    @staticmethod
    def passcode(url):
        m = re.search(r'(?:pwd|passcode)=([0-9A-Za-z]{4})', url or '')
        return m.group(1) if m else ''

    def _post(self, path, body, timeout=15):
        try:
            r = self.s.post(self.api + path, data=json.dumps(body), timeout=timeout)
            return json.loads(r.text or '{}')
        except Exception:
            return {}

    def _get(self, path, timeout=15):
        try:
            r = self.s.get(self.api + path, timeout=timeout)
            return json.loads(r.text or '{}')
        except Exception:
            return {}

    def stoken(self, pwd_id, pc=''):
        j = self._post('/share/sharepage/token?pr=ucpro&fr=pc',
                       {'pwd_id': pwd_id, 'passcode': pc})
        d = j.get('data') or {}
        return d.get('stoken') or ''

    def list(self, pwd_id, stoken, pdir='0', page=1, size=200):
        q = ('/share/sharepage/detail?pr=ucpro&fr=pc&pwd_id=%s&stoken=%s&pdir_fid=%s'
             '&force=0&_page=%d&_size=%d&_fetch_banner=0&_fetch_share=0&_fetch_total=1'
             '&_sort=file_type:asc,file_name:asc') % (quote(pwd_id), quote(stoken), pdir, page, size)
        j = self._get(q)
        d = j.get('data') or {}
        return d.get('list') or []

    def walk(self, pwd_id, stoken, pdir='0', depth=0, out=None):
        if out is None:
            out = []
        if depth > 6:
            return out
        items = self.list(pwd_id, stoken, pdir)
        for it in items:
            name = it.get('file_name') or ''
            if it.get('dir'):
                self.walk(pwd_id, stoken, str(it.get('fid')), depth + 1, out)
            elif name.lower().endswith(VIDEO_EXT):
                out.append({'name': name, 'fid': str(it.get('fid')),
                            'token': it.get('share_fid_token') or it.get('fid_token') or '',
                            'size': it.get('size') or 0})
        return out

    def direct(self, pwd_id, stoken, fid, ftoken):
        j = self._post('/file/download?pr=ucpro&fr=pc',
                       {'fids': [fid], 'fids_token': [ftoken], 'pwd_id': pwd_id, 'stoken': stoken})
        arr = j.get('data') or []
        if not arr:
            return ''
        return arr[0].get('download_url') or ''


def _ep_sort(files):
    def key(f):
        n = f['name']
        m = re.search(r'(\d+)', n)
        return (int(m.group(1)) if m else 9999, n)
    return sorted(files, key=key)


def _pan_kind(url):
    u = (url or '').lower()
    if 'quark' in u:
        return 'quark', '夸克网盘'
    if 'uc.cn' in u:
        return 'uc', 'UC网盘'
    if 'baidu' in u:
        return 'baidu', '百度网盘'
    return '', ''


class Spider(Spider):

    def __init__(self):
        self.s = _sess()

    def getName(self):
        return '双星剧透社'

    def init(self, extend=''):
        try:
            super().init(extend)
        except Exception:
            pass

    def homeContent(self, filter=False):
        return {'class': [{'type_id': k, 'type_name': v} for k, v in CATS]}

    def homeVideoContent(self):
        return {'list': _parse_items(_get(self.s, BASE + '/'))}

    def categoryContent(self, tid, pg, filter=None, extend=None):
        tid = str(tid or 'dj')
        try:
            pg = int(str(pg))
        except Exception:
            pg = 1
        url = '%s/%s/' % (BASE, tid) if pg <= 1 else '%s/%s/page/%d/' % (BASE, tid, pg)
        html = _get(self.s, url)
        items = _parse_items(html, BASE)
        pages = _parse_pages(html)
        return {'page': pg, 'pagecount': max(pages, pg), 'limit': 20,
                'total': max(pages, pg) * 20, 'list': items}

    def searchContent(self, key, quick=False, pg='1'):
        kw = quote(str(key or '').strip())
        html = _get(self.s, '%s/search/?keyword=%s' % (BASE, kw))
        return {'list': _parse_items(html, BASE)}

    def detailContent(self, array):
        vid = array[0] if isinstance(array, (list, tuple)) and array else array
        vid = str(vid or '')
        url = _id_url(vid)
        html = _get(self.s, url)
        if not html:
            return {'list': [{'vod_id': vid, 'vod_name': vid, 'vod_play_from': '剧透社',
                              'vod_play_url': '暂无线路$'}]}
        name = ''
        m = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
        if m:
            name = _txt(m.group(1))
        if not name:
            m = re.search(r'<title>(.*?)</title>', html, re.S)
            name = _txt(m.group(1)).split('-')[0] if m else vid
        pic = ''
        mi = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', html, re.I)
        if mi:
            pic = mi.group(1)
        content = ''
        mc = re.search(r'(?:剧情简介|简介)[：:]\s*</?[^>]*>?\s*(.*?)<', html, re.S)
        if mc:
            content = _txt(mc.group(1))

        # 影片地址：夸克 / UC / 百度 三个按钮（class 含 dlipp-dl-btn）
        pans = []
        for m in re.finditer(r'<a[^>]*>', html):
            tag = m.group(0)
            h = re.search(r'href="([^"]+)"', tag)
            if not h:
                continue
            href = h.group(1)
            if href.startswith('//'):
                href = 'https:' + href
            kind, label = _pan_kind(href)
            if kind and href.startswith('http'):
                if all(href != p[1] for p in pans):
                    pans.append((label, href))
        if not pans:
            for m in re.finditer(r'https?://[^\s"\'<>]+', html):
                href = m.group(0)
                kind, label = _pan_kind(href)
                if kind and all(href != p[1] for p in pans):
                    pans.append((label, href))

        froms, urls = [], []
        for label, href in pans[:4]:
            kind, _ = _pan_kind(href)
            eps = []
            if kind in ('quark', 'uc'):
                try:
                    p = _Pan(kind)
                    pid = p.pwd_id(href)
                    if pid:
                        st = p.stoken(pid, p.passcode(href))
                        if st:
                            files = _ep_sort(p.walk(pid, st))
                            for i, f in enumerate(files, 1):
                                eps.append('第%d集$%s@@%s@@%s@@%s' % (i, kind, pid, f['fid'], f['token']))
                except Exception:
                    eps = []
            if not eps:
                # 百度盘（需登录）或展开失败：留一条，播放时给提示
                eps = ['%s$%s@@%s@@@@' % (label, kind or 'pan', href)]
            froms.append(label)
            urls.append('#'.join(eps))

        if not froms:
            froms = ['剧透社']
            urls = ['暂无线路$']

        vod = {'vod_id': vid, 'vod_name': name, 'vod_pic': pic, 'vod_content': content,
               'vod_remarks': '', 'vod_year': '',
               'vod_play_from': '$$$'.join(froms), 'vod_play_url': '$$$'.join(urls)}
        return {'list': [vod]}

    def playerContent(self, flag, pid, vipFlags=None):
        pid = unquote(str(pid or ''))
        parts = pid.split('@@')
        kind = parts[0] if parts else ''
        if kind in ('quark', 'uc') and len(parts) >= 4:
            _, pid2, fid, ftoken = parts[0], parts[1], parts[2], parts[3]
            try:
                p = _Pan(kind)
                st = p.stoken(pid2)
                if st:
                    dl = p.direct(pid2, st, fid, ftoken)
                    if dl:
                        return {'parse': 0, 'url': dl, 'playUrl': '',
                                'header': json.dumps({'User-Agent': UA_PAN, 'Referer': p.ref + '/'})}
            except Exception:
                pass
            return {'parse': 0, 'url': '', 'playUrl': '',
                    'header': '', 'msg': '网盘直链获取失败，请在手机网络下重试'}
        if kind == 'baidu':
            return {'parse': 0, 'url': '', 'playUrl': '',
                    'header': '', 'msg': '百度网盘需登录转存，暂不支持直取'}
        return {'parse': 0, 'url': '', 'playUrl': '', 'header': '', 'msg': '暂无可播放地址'}
