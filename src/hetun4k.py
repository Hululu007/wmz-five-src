# -*- coding: utf-8 -*-
"""河豚4K（河豚4K2 协议）独立客户端：protobuf + RSA + AES，纯标准库。
从 src/xmb.py 的 HT4KSpider 抽出来，供四平台/小蜜蜂详情页「河豚·蓝光4K」线路调用。
"""
import base64
import gzip
import json
import os
import random
import re
import socket
import ssl
import time
import urllib.error
import urllib.request
import uuid
import zlib

UA_WEB = ("Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36")


def http(url, method='GET', headers=None, data=None, timeout=15.0, retries=2):
    """返回 (status, body_bytes)，网络错误不抛异常。"""
    hdr = {"User-Agent": UA_WEB, "Accept": "*/*", "Accept-Encoding": "gzip"}
    hdr.update(headers or {})
    last = (0, b"")
    for i in range(max(1, int(retries))):
        if i:
            time.sleep(0.35 * i)
        try:
            req = urllib.request.Request(url, data=data, headers=hdr,
                                         method=method)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=timeout) as rsp:
                body = rsp.read()
                enc = (rsp.headers.get("Content-Encoding") or "").lower()
                if "gzip" in enc:
                    try:
                        body = gzip.decompress(body)
                    except Exception:
                        pass
                return (rsp.getcode(), body)
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
            except Exception:
                body = b""
            return (exc.code, body)
        except Exception:
            last = (0, b"")
    return last


_SBOX = None
_INV_SBOX = None
\
\
def _aes_tables():
    global _SBOX, _INV_SBOX
    if _SBOX is not None:
        return
    exp = [0] * 256
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x = _gmul(x, 0x03)
    sb = [0] * 256
    ib = [0] * 256
    for i in range(256):
        inv = 0 if i == 0 else exp[(255 - log[i]) % 255]
        t = inv
        s = inv
        for _ in range(4):
            s = ((s << 1) | (s >> 7)) & 0xFF
            t ^= s
        sb[i] = t ^ 0x63
        ib[sb[i]] = i
    _SBOX = bytes(sb)
    _INV_SBOX = bytes(ib)
def _expand_key(key):
    """支持 16(128)/24(192)/32(256) 字节密钥，返回轮密钥列表。"""
    _aes_tables()
    nk = len(key) // 4
    if nk not in (4, 6, 8):
        raise ValueError('bad aes key length')
    total = 4 * (nk + 7)
    w = [list(key[i * 4:i * 4 + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, total):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= rcon
            rcon = _xtime(rcon)
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return [sum(w[i:i + 4], []) for i in range(0, total, 4)]
def _shift_rows(state, encrypt):
    out = [0] * 16
    for r in range(4):
        for c in range(4):
            out[r + 4 * c] = state[r + 4 * ((c + (r if encrypt else -r)) % 4)]
    return out
def _mix_columns(state):
    out = state[:]
    for c in range(4):
        a = out[0 + 4 * c]
        b = out[1 + 4 * c]
        d = out[2 + 4 * c]
        e = out[3 + 4 * c]
        t = a ^ b ^ d ^ e
        out[0 + 4 * c] = a ^ t ^ _xtime(a ^ b)
        out[1 + 4 * c] = b ^ t ^ _xtime(b ^ d)
        out[2 + 4 * c] = d ^ t ^ _xtime(d ^ e)
        out[3 + 4 * c] = e ^ t ^ _xtime(e ^ a)
    return out
def _mul9(x):
    return _xtime(_xtime(_xtime(x))) ^ x
def _mul11(x):
    return _xtime(_xtime(_xtime(x))) ^ _xtime(x) ^ x
def _mul13(x):
    return _xtime(_xtime(_xtime(x))) ^ _xtime(_xtime(x)) ^ x
def _mul14(x):
    return _xtime(_xtime(_xtime(x))) ^ _xtime(_xtime(x)) ^ _xtime(x)
def _inv_mix_columns(state):
    out = state[:]
    for c in range(4):
        a = out[0 + 4 * c]
        b = out[1 + 4 * c]
        d = out[2 + 4 * c]
        e = out[3 + 4 * c]
        out[0 + 4 * c] = _mul14(a) ^ _mul11(b) ^ _mul13(d) ^ _mul9(e)
        out[1 + 4 * c] = _mul9(a) ^ _mul14(b) ^ _mul11(d) ^ _mul13(e)
        out[2 + 4 * c] = _mul13(a) ^ _mul9(b) ^ _mul14(d) ^ _mul11(e)
        out[3 + 4 * c] = _mul11(a) ^ _mul13(b) ^ _mul9(d) ^ _mul14(e)
    return out
def _enc_block(block, rk):
    nr = len(rk) - 1
    st = [s ^ k for s, k in zip(block, rk[0])]
    for r in range(1, nr):
        st = [_SBOX[b] for b in st]
        st = _shift_rows(st, True)
        st = _mix_columns(st)
        st = [s ^ k for s, k in zip(st, rk[r])]
    st = [_SBOX[b] for b in st]
    st = _shift_rows(st, True)
    return bytes([s ^ k for s, k in zip(st, rk[nr])])
def _dec_block(block, rk):
    nr = len(rk) - 1
    st = [s ^ k for s, k in zip(block, rk[nr])]
    for r in range(nr - 1, 0, -1):
        st = _shift_rows(st, False)
        st = [_INV_SBOX[b] for b in st]
        st = [s ^ k for s, k in zip(st, rk[r])]
        st = _inv_mix_columns(st)
    st = _shift_rows(st, False)
    st = [_INV_SBOX[b] for b in st]
    return bytes([s ^ k for s, k in zip(st, rk[0])])
def cbc_encrypt(key, iv, data, pad=True):
    rk = _expand_key(key)
    if pad:
        n = 16 - len(data) % 16
        data = data + bytes([n]) * n
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(a ^ b for a, b in zip(data[i:i + 16], prev))
        prev = _enc_block(blk, rk)
        out += prev
    return bytes(out)
def cbc_decrypt(key, iv, data, unpad=False):
    rk = _expand_key(key)
    out = bytearray()
    prev = iv
    end = len(data) - len(data) % 16
    for i in range(0, end, 16):
        blk = data[i:i + 16]
        out += bytes(a ^ b for a, b in zip(_dec_block(blk, rk), prev))
        prev = blk
    res = bytes(out)
    if unpad and res:
        n = res[-1]
        if 1 <= n <= 16 and res[-n:] == bytes([n]) * n:
            res = res[:-n]
    return res
def _xtime(a):
    a <<= 1
    return (a ^ 0x1B) & 0xFF if a & 0x100 else a
def _gmul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return r
def page_of(value):
    m = re.match(r'\s*[+-]?\d+', '' if value is None else str(value))
    n = int(m.group(0)) if m else 0
    return max(1, n) if n else 1


class _BaseSpider(object):
    def init(self, extend=""):
        pass


class HT4KSpider(_BaseSpider):
    """河豚4K 专用实现（河豚4K2 协议）：protobuf + RSA + AES，纯标准库。"""
    NAME = '河豚4K'
    CFG = {\
        'app_name': '河豚',\
        'public_key': (\
            'MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCr8SzZhjYy+rsya1K09t8d2K50'\
            'pWFoBkgUqMpKOiW+3IEVKd4eTdvg9RSOjQ82kypL6R9BnsmrS1V8s4PVDwjQbUtY'\
            'hTPPC9Hz16qY7rpD6m0d2vr09/UpWQ5uOy9PR0QTrsioveZ+DIe9jc3C+zBCu/kZ'\
            'SY/R8stwJoiitki3gwIDAQAB'),\
        'safe_code': 'V04XQZNYRWN6T0JODZFIAG5CTZB3PT0=',\
        'data_iv': 'OC1A06E197EF10CF3F6058CA7A803B5E',\
        'pkg': 'com.djlxxl.xcydzkj',\
        'boot': 'https://az1-1456692500.cos.ap-guangzhou.myqcloud.com/az1.txt',\
        'v_name': '7.0.0.2',\
        'device_key': 'ed5fdsgucxumegqa',\
    }
    UA = 'okhttp/3.12.1'
    MEDIA_RE = re.compile(\
        r'\.(?:mp4|m3u8|flv|mkv|avi|ts|mov|mpd|m4a|wmv)(?:\?.*)?$', re.I)
    _shared = {'host': '', 'key': '', 'ts': 0}
    \
    def __init__(self):
        self._host = ''
        self._dyn_key = ''
    def getName(self):
        return self.NAME
    def init(self, extend=''):
        self._host = ''
        self._dyn_key = ''
    def destroy(self):
        pass
    def isVideoFormat(self, url):
        return bool(self.MEDIA_RE.search(str(url or '')))
    def manualVideoCheck(self):
        return False
    def localProxy(self, param):
        return None
    @staticmethod
    def _varint(n):
        out = bytearray()
        n = int(n)
        while True:
            b = n & 0x7F
            n >>= 7
            out.append((b | 0x80) if n else b)
            if not n:
                return bytes(out)
    def _p_int(self, field, value):
        return self._varint(field << 3) + self._varint(value)
    def _p_bytes(self, field, value):
        if isinstance(value, str):
            value = value.encode('utf-8')
        return self._varint((field << 3) | 2) + self._varint(len(value)) + value
    @staticmethod
    def _read_varint(buf, pos):
        n = shift = 0
        while pos < len(buf):
            b = buf[pos]
            pos += 1
            n |= (b & 0x7F) << shift
            if not (b & 0x80):
                return n, pos
            shift += 7
        raise ValueError('bad varint')
    def _pb(self, buf):
        out, pos, n = {}, 0, len(buf or b'')
        while pos < n:
            tag, pos = self._read_varint(buf, pos)
            field, wire = tag >> 3, tag & 7
            if wire == 0:
                val, pos = self._read_varint(buf, pos)
            elif wire == 2:
                ln, pos = self._read_varint(buf, pos)
                val = buf[pos:pos + ln]
                pos += ln
            elif wire == 1:
                val = buf[pos:pos + 8]
                pos += 8
            elif wire == 5:
                val = buf[pos:pos + 4]
                pos += 4
            else:
                break
            out.setdefault(field, []).append(val)
        return out
    @staticmethod
    def _one(fields, num, default=None):
        v = fields.get(num)
        return v[0] if v else default
    @staticmethod
    def _s(value, default=''):
        if value is None:
            return default
        if isinstance(value, bytes):
            return value.decode('utf-8', 'ignore')
        return str(value)
    @staticmethod
    def _text(value):
        """简介里带 <p>/<br> 与实体，直接丢给壳会显示成一堆标签。"""
        txt = HT4KSpider._s(value)
        if not txt:
            return ''
        txt = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', '', txt)
        txt = re.sub(r'(?i)<br\s*/?>|</p>|</div>', '\n', txt)
        txt = re.sub(r'<[^>]+>', '', txt)
        txt = (txt.replace('&nbsp;', ' ').replace('&amp;', '&')\
                  .replace('&lt;', '<').replace('&gt;', '>')\
                  .replace('&quot;', '"').replace('&#39;', "'"))
        return re.sub(r'[ \t]+', ' ', txt).strip()
    @staticmethod
    def _rand(n):
        raw = re.sub(r'[^A-Za-z0-9]', '', base64.b64encode(os.urandom(n)).decode())
        return (raw + 'A' * n)[:max(1, n - 1)] + '='
    def _bin(self, url, method='GET', body=None, headers=None, timeout=15):
        hdr = {'User-Agent': self.UA}
        if headers:
            hdr.update(headers)
        _st, data = http(url, method, hdr, body, timeout=timeout, retries=2)
        return data or b''
    def _rsa(self, text, pub_b64):
        try:
            der = base64.b64decode(pub_b64)
            \
            def tlv(buf, pos):
                tag = buf[pos]
                pos += 1
                ln = buf[pos]
                pos += 1
                if ln & 0x80:
                    cnt = ln & 0x7F
                    ln = int.from_bytes(buf[pos:pos + cnt], 'big')
                    pos += cnt
                return tag, buf[pos:pos + ln], pos + ln
            _, body, _ = tlv(der, 0)
            _, _, p = tlv(body, 0)
            _, bitstr, _ = tlv(body, p)
            _, rsa_seq, _ = tlv(bitstr[1:], 0)
            _, n_raw, p2 = tlv(rsa_seq, 0)
            _, e_raw, _ = tlv(rsa_seq, p2)
            n = int.from_bytes(n_raw, 'big')
            e = int.from_bytes(e_raw, 'big')
            k = (n.bit_length() + 7) // 8
            msg = text.encode('utf-8')
            if len(msg) > k - 11:
                return ''
            ps = bytearray()
            while len(ps) < k - 3 - len(msg):
                chunk = os.urandom(k - 3 - len(msg) - len(ps))
                ps += bytes(b for b in chunk if b)
            block = b'\x00\x02' + bytes(ps) + b'\x00' + msg
            return base64.b64encode(\
                pow(int.from_bytes(block, 'big'), e, n).to_bytes(k, 'big')).decode()
        except Exception:
            return ''
    def _aes_ecb(self, data, key):
        \
\
        try:
            key_b = key if isinstance(key, (bytes, bytearray)) else str(key).encode('ascii')
            if len(key_b) not in (16, 24, 32):
                key_b = (key_b[:16] if len(key_b) >= 16 else key_b.ljust(16, b'\0'))
            rk = _expand_key(key_b)
            n = 16 - len(data) % 16
            data = data + bytes([n]) * n
            out = bytearray()
            for i in range(0, len(data), 16):
                out += _enc_block(list(data[i:i + 16]), rk)
            return bytes(out)
        except Exception:
            return b''
    def _aes_cbc_hex(self, data, key):
        try:
            key_b = key if isinstance(key, (bytes, bytearray)) else str(key).encode('ascii')
            if len(key_b) not in (16, 24, 32):
                key_b = (key_b[:16] if len(key_b) >= 16 else key_b.ljust(16, b'\0'))
            return cbc_encrypt(key_b, key_b[:16], data, pad=True).hex()
        except Exception:
            return ''
    def _ensure(self):
        if self._host:
            return True
        cache = HT4KSpider._shared
        if cache['host'] and time.time() - cache['ts'] < 600:
            self._host = cache['host']
            self._dyn_key = cache['key']
            return True
        raw = self._bin(self.CFG['boot'], timeout=10)
        try:
            host = self._s(json.loads(raw.decode('utf-8')).get('domain')).rstrip('/')
        except Exception:
            host = ''
        if not host:
            return False
        self._host = host
        try:
            ts = int(time.time() * 1000)
            r = self._rand(16)
            body = (self._p_int(1, ts)\
                    + self._p_bytes(2, self._rsa(str(ts) + r, self.CFG['public_key']))\
                    + self._p_bytes(3, self._rand(16))\
                    + self._p_bytes(4, r)\
                    + self._p_bytes(5, self._rand(16)))
            resp = self._bin(self._host + '/api/v5/find/app/zone', 'POST', body,\
                             self._headers(True, True), 12)
            zone = self._pb(self._one(self._pb(resp), 3, b'') or b'')
            self._dyn_key = ''.join(self._s(self._one(zone, i)) for i in (2, 3, 4, 5))
        except Exception:
            self._dyn_key = ''
        cache.update({'host': self._host, 'key': self._dyn_key, 'ts': time.time()})
        return True
    def _headers(self, protobuf=True, no_sig=False):
        ts = int(time.time() * 1000)
        r = self._rand(16)
        uid = uuid.uuid4().hex.upper()
        vapp = self.CFG['v_name'].replace('.', '')
        device = {\
            'country': 'CN', 'vName': self.CFG['v_name'], 'cpuId': 'MT6893Z%2FCZA',\
            'young': 0, 'facturer': 'Xiaomi', 'pkg': self.CFG['pkg'], 'uuid': uid,\
            'resolution': '1080x2272', 'mac': '02%3A00%3A00%3A00%3A00%3A00',\
            'abid': '397', 'model': 'M2012K11AC', 'plat': 'android', 'udid': uid,\
            'dpi': '440', 'net': '1', 'lang': 'zh', 'brand': 'Xiaomi',\
            'density': '2.75', 'appName': self.CFG['app_name'], 'cpu': 'arm64-v8a',\
            'chid': '10000', 'carrier': '%E8%81%94%E9%80%9A', '_vOsCode': 30,\
            'vOs': '11', 'v': 1, 'tenantId': '', 'vApp': vapp, 'device': 0,\
            'androidID': uid.lower()[:16],\
        }
        pk = self.CFG['public_key'] if no_sig else (self._dyn_key or self.CFG['public_key'])
        device['sig'] = self._rsa(str(ts) + r + vapp, pk)
        device['random_str'] = r
        device['timestamp'] = ts
        sig = base64.b64encode(self._aes_ecb(\
            (str(ts) + r).encode('utf-8'), self.CFG['data_iv'].encode('ascii'))).decode()
        device['sig2'], device['sig3'] = sig[:8], sig[8:]
        params = self._aes_cbc_hex(\
            json.dumps(device, separators=(',', ':')).encode('utf-8'),\
            self.CFG['device_key'])
        return {\
            'User-Agent': self.UA,\
            'Accept': 'application/x-protobuf' if protobuf else 'application/json',\
            'Content-Type': (\
                'application/x-protobuf' if protobuf\
                else 'application/json; charset=utf-8'),\
            'publicParams': '{"paramsData":"%s"}' % params,\
        }
    def _secure(self, params):
        ts = int(time.time() * 1000)
        r = self._rand(8)
        fake = self._rand(20)
        query = '&'.join(\
            '%s=%s' % (k, v) for k, v in params.items()\
            if v is not None and str(v) != '')
        enc = r + base64.b64encode(self._aes_ecb(\
            (query + str(ts)).encode('utf-8'),\
            self.CFG['safe_code'].encode('ascii'))).decode()
        return (self._p_bytes(1, enc[:20]) + self._p_bytes(2, enc[20:])\
                + self._p_bytes(3, fake) + self._p_int(4, ts) + self._p_bytes(5, r))
    def _api(self, path, params, retry=True):
        if not self._ensure():
            return {}
        try:
            outer = self._pb(self._bin(\
                self._host + path, 'POST', self._secure(params),\
                self._headers(True), 15))
            msg = self._s(self._one(outer, 2))
            data = self._pb(self._one(outer, 3, b'') or b'')
            if data:
                return data
            if retry and any(x in msg for x in ('RSA', '签名', '过期')):
                HT4KSpider._shared.update({'host': '', 'key': '', 'ts': 0})
                self._host = self._dyn_key = ''
                return self._api(path, params, False)
            return data
        except Exception:
            return {}
    def _json(self, path):
        if not self._ensure():
            return {}
        try:
            raw = self._bin(self._host + path, 'GET', None, self._headers(False), 12)
            return json.loads(raw.decode('utf-8', 'ignore'))
        except Exception:
            return {}
    def _cover(self, raw):
        if not isinstance(raw, bytes) or not raw:
            return ''
        try:
            f = self._pb(raw)
        except Exception:
            return ''
        for num in (2, 1):
            url = self._s(self._one(f, num))
            if url.startswith('http') and '$' not in url and len(url) < 300:
                if re.search(r'\.(?:jpe?g|png|webp|gif|bmp|avif)(?:\?|$)', url, re.I) or 'img' in url:
                    return url
        return ''
    def _vod(self, raw):
        f = self._pb(raw)
        name = self._s(self._one(f, 5))
        if not name:
            return None
        kind = self._s(self._one(f, 15)).split(',')[-1].strip()
        return {\
            'vod_id': self._s(self._one(f, 3)),\
            'vod_name': name,\
            'vod_pic': self._cover(self._one(f, 2)),\
            'vod_remarks': self._s(self._one(f, 13)),\
            'vod_year': self._s(self._one(f, 14)),\
            'vod_area': self._s(self._one(f, 1)),\
            'type_name': kind,\
        }
    def _list(self, fields):
        out, seen = [], set()
        for raw in fields.get(1, []) or []:
            try:
                item = self._vod(raw)
            except Exception:
                continue
            if not item or not item['vod_id'] or item['vod_id'] in seen:
                continue
            seen.add(item['vod_id'])
            out.append(item)
        return out
    def homeContent(self, filter):
        try:
            cats = []
            data = self._json('/api/v3/drama/getCategory?orderBy=type_id')
            for item in as_list(data.get('data')):
                if not item.get('id') or item.get('name') == '公告':
                    continue
                cats.append({\
                    'type_id': self._s(item.get('id')),\
                    'type_name': self._s(item.get('name')),\
                })
            if not cats:
                cats = [\
                    {'type_id': '21', 'type_name': '电影'},\
                    {'type_id': '22', 'type_name': '剧集'},\
                    {'type_id': '25', 'type_name': '动漫'},\
                    {'type_id': '26', 'type_name': '综艺'},\
                    {'type_id': '27', 'type_name': '短剧'},\
                    {'type_id': '28', 'type_name': '漫剧'},\
                    {'type_id': '29', 'type_name': '直播'},\
                    {'type_id': '30', 'type_name': '纪录片'},\
                ]
            return {'class': cats, 'filters': self._filters(cats)}
        except Exception:
            return {'class': [], 'filters': {}}
    @staticmethod
    def _opt(name, values):
        return {'key': name, 'name': name,\
                'value': [{'n': '全部', 'v': ''}] +\
                         [{'n': v, 'v': v} for v in values]}
    def _filters(self, cats):
        """站点的筛选维度是固定的几组中文取值，原样回传即可被 _secure 拼进查询。"""
        order = self._opt('排序', ['最新', '最热', '评分'])
        cls = self._opt('类型', ['动作', '喜剧', '爱情', '科幻', '恐怖', '剧情', '战争',\
                                '犯罪', '悬疑', '动画', '纪录片', '伦理', '冒险', '奇幻'])
        area = self._opt('地区', ['内地', '香港', '台湾', '美国', '韩国', '日本', '泰国',\
                                 '印度', '法国', '英国', '德国', '其他'])
        year = self._opt('年份', [str(y) for y in range(2026, 2014, -1)])
        lang = self._opt('语言', ['国语', '英语', '日语', '韩语', '粤语', '法语'])
        out = {}
        for c in cats:
            tid = c['type_id']
            if tid == '29':                              
                out[tid] = []
            elif tid in ('27', '28'):                              
                out[tid] = [cls, area, year, order]
            else:
                out[tid] = [cls, area, year, lang, order]
        return out
    def homeVideoContent(self):
        try:
            f = self._api('/api/proto/v5/drama/category', {\
                'pagesize': '21', 'typeId1': '21', 'page': '1',\
                'vodOrderBy': '最热', 'vodArea': '', 'vodLang': '',\
                'vodClass': '', 'vodYear': '',\
            })
            return {'list': self._list(f)}
        except Exception:
            return {'list': []}
    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = page_of(pg)
            ext = extend if isinstance(extend, dict) else {}
            items = self._list(self._api('/api/proto/v5/drama/category', {\
                'pagesize': '21', 'typeId1': self._s(tid), 'page': str(page),\
                'vodOrderBy': self._s(ext.get('排序')) or '最新',\
                'vodArea': self._s(ext.get('地区')),\
                'vodLang': self._s(ext.get('语言')),\
                'vodClass': self._s(ext.get('类型')),\
                'vodYear': self._s(ext.get('年份')),\
            }))
            pagecount = page + 1 if len(items) >= 21 else page
            return {\
                'list': items, 'page': page, 'pagecount': pagecount,\
                'limit': 21, 'total': pagecount * 21 if items else 0,\
            }
        except Exception:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 21, 'total': 0}
    def detailContent(self, ids):
        try:
            vid = self._s(ids[0] if isinstance(ids, (list, tuple)) else ids).strip()
            f = self._api('/api/proto/v5/drama/getDetail', {'id': vid})
            if not f:
                return {'list': []}
            groups, order = {}, []
            for raw in f.get(29, []) or []:
                try:
                    ep = self._pb(raw)
                except Exception:
                    continue
                path = self._s(self._one(ep, 4))
                if not path:
                    continue
                title = (self._s(self._one(ep, 3)) or self._s(self._one(ep, 2)) or '第1集')
                source = self._s(self._one(ep, 9))
                quality = self._s(self._one(ep, 10)) or source or '未知'
                name = ('%s (%s)' % (quality, source)\
                        if source and quality != source else quality)
                name = name.replace('$', '').replace('#', '')
                title = title.replace('$', '').replace('#', '')
                if self.MEDIA_RE.search(path):
                    token = path
                else:
                    token = base64.urlsafe_b64encode(\
                        ('%s\n%s' % (source, path)).encode('utf-8')).decode().rstrip('=')
                if name not in groups:
                    groups[name] = []
                    order.append(name)
                groups[name].append('%s$%s' % (title, token))
            def rank(nm):
                low = nm.lower()
                if '4k' in low:
                    return 0
                if '蓝光' in nm:
                    return 1
                if '超清' in nm or '高清' in nm:
                    return 2
                return 3
            names = sorted(order, key=lambda x: (rank(x), order.index(x))) if groups else []
            return {'list': [{\
                'vod_id': vid,\
                'vod_name': self._s(self._one(f, 9)),\
                'vod_pic': self._cover(self._one(f, 2)),\
                'vod_actor': self._s(self._one(f, 25)),\
                'vod_director': self._s(self._one(f, 12)),\
                'vod_area': self._s(self._one(f, 1)),\
                'vod_year': self._s(self._one(f, 18)),\
                'vod_remarks': self._s(self._one(f, 26)),\
                'vod_content': self._text(self._one(f, 6)),\
                'vod_play_from': '$$$'.join(names),\
                'vod_play_url': '$$$'.join('#'.join(groups[n]) for n in names),\
            }]}
        except Exception:
            return {'list': []}
    def searchContent(self, key, quick=False, pg='1'):
        try:
            page = page_of(pg)
            items = self._list(self._api('/api/proto/v5/drama/search', {\
                'searchKeys': self._s(key), 'page': str(page), 'pagesize': '21',\
            }))
            return {\
                'list': items, 'page': page,\
                'pagecount': page + 1 if len(items) >= 21 else page,\
            }
        except Exception:
            return {'list': [], 'page': 1, 'pagecount': 1}
    def playerContent(self, flag, id, vipFlags=None):
        try:
            vid = self._s(id).strip()
            if self.MEDIA_RE.search(vid):
                return {'parse': 0, 'url': vid, 'header': {'User-Agent': self.UA}}
            raw, pad = vid, '=' * (-len(vid) % 4)
            try:
                plain = base64.urlsafe_b64decode(raw + pad).decode('utf-8', 'ignore')
            except Exception:
                try:
                    plain = base64.b64decode(raw + pad).decode('utf-8', 'ignore')
                except Exception:
                    return {'parse': 1, 'url': vid, 'header': {'User-Agent': self.UA}}
            if '\n' not in plain:
                return {'parse': 1, 'url': vid, 'header': {'User-Agent': self.UA}}
            source, path = plain.split('\n', 1)
            f = self._api('/api/proto/v5/videoUsableUrl', {\
                'vodPlayFrom': source, 'playUrl': path,\
            })
            url = self._s(self._one(f, 1))
            if not url:
                return {'parse': 1, 'url': vid, 'header': {'User-Agent': self.UA}}
            header = {'User-Agent': self.UA}
            for raw_h in f.get(6, []) or []:
                try:
                    h = self._pb(raw_h)
                except Exception:
                    continue
                k, v = self._s(self._one(h, 1)), self._s(self._one(h, 2))
                if k and k.lower() not in (\
                        'user-agent', 'host', 'content-length', 'accept-encoding'):
                    header[k] = v
            return {'parse': 0, 'url': url, 'header': header}
        except Exception:
            return {'parse': 1, 'url': self._s(id), 'header': {'User-Agent': self.UA}}

_NOISE = re.compile(r"[\u300a\u300b()\uff08\uff09\\[\\]\u3010\u3011:\uff1a\u00b7,\uff0c\u3001!\uff01?\uff1f'\"\s]")


def _norm(text):
    return _NOISE.sub("", str(text or "")).lower()


class Hetun(object):
    """对外只暴露 search / lines / play，够详情页挂线用。"""

    def __init__(self):
        self.sp = HT4KSpider()
        try:
            self.sp.init("")
        except Exception:
            pass

    def _fetch(self, url, ranged=True, timeout=10):
        head = {"User-Agent": self.sp.UA, "Accept": "*/*", "Connection": "close"}
        if ranged:
            head["Range"] = "bytes=0-2047"
        st, body = http(url, "GET", head, None, timeout, 1)
        return body or b""

    def _abs(self, base, uri):
        uri = str(uri or "").strip()
        if uri.startswith("http"):
            return uri
        root = base.split("?")[0]
        if uri.startswith("/"):
            return "/".join(root.split("/")[:3]) + uri
        return root.rsplit("/", 1)[0] + "/" + uri

    def probe(self, url):
        if not str(url or "").startswith("http"):
            return False
        head = self._fetch(url, True)
        if not head:
            return False
        low = head[:400].lstrip()
        if low.startswith(b"#EXTM3U"):
            text = self._fetch(url, False).decode("utf-8", "replace")
            segs = []
            for line in text.split("\n"):
                line = line.strip()
                if line and not line.startswith("#"):
                    segs.append(self._abs(url, line))
            if len(segs) < 2:
                return False
            for seg in (segs[0], segs[len(segs) // 2], segs[-1]):
                if len(self._fetch(seg, True, timeout=8)) < 64:
                    return False
            return True
        if low.startswith(b"<") or low.startswith(b"{"):
            return False
        return len(head) >= 32

    def play_ok(self, flag, eps, idx=0):
        eps = [e for e in eps or [] if e and e[1]]
        if not eps:
            return None
        k = min(max(int(idx), 0), len(eps) - 1)
        try:
            r = self.play(flag, eps[k][1])
        except Exception:
            r = None
        if not r or not self.probe(r.get("url")):
            return None
        return r

    def best(self, name):
        """搜索同名片 -> 只留真能拉流的 4K/蓝光线路 -> (flag, eps)。"""
        hits = self.search(name)
        if not hits:
            return None
        target = _norm(name)
        vid, score0 = "", 0.0
        for v, title in hits:
            other = _norm(title)
            if not other:
                continue
            if other == target:
                vid = v
                break
            if target and (target in other or other in target):
                hit = min(len(target), len(other)) / float(max(len(target), len(other)))
                if hit >= 0.82 and hit > score0:
                    vid, score0 = v, hit
        if not vid:
            return None
        lines = [kv for kv in self.lines(vid)
                 if any(k in str(kv[0]).lower() for k in ("4k", "2160", "\u84dd\u5149", "hdr"))]
        for flag, eps in lines[:4]:
            if self.play_ok(flag, eps, 0):
                return (flag, eps)
        return None

    def search(self, keyword):
        d = self.sp.searchContent(str(keyword or ""), quick=True, pg="1") or {}
        out = []
        for it in d.get("list") or []:
            vid, name = it.get("vod_id"), it.get("vod_name")
            if vid and name:
                out.append((str(vid), str(name)))
        return out

    def lines(self, vid):
        d = self.sp.detailContent([str(vid)]) or {}
        it = (d.get("list") or [{}])[0]
        froms = str(it.get("vod_play_from") or "").split("$$$")
        urls = str(it.get("vod_play_url") or "").split("$$$")
        out = []
        for flag, body in zip(froms, urls):
            if not flag or not body:
                continue
            eps = []
            for seg in [x for x in body.split("#") if x]:
                name = seg.split("$")[0] if "$" in seg else ""
                tok = seg.split("$", 1)[-1]
                if tok:
                    eps.append((name or "正片", tok))
            if eps:
                out.append((flag, eps))
        return out

    def play(self, flag, token):
        r = self.sp.playerContent(flag, token, None) or {}
        url = str(r.get("url") or "")
        if not url.startswith("http"):
            return None
        res = {"parse": int(r.get("parse") or 0), "url": url, "jx": 0}
        header = r.get("header")
        res["header"] = header if isinstance(header, dict) else {"User-Agent": self.sp.UA}
        return res
