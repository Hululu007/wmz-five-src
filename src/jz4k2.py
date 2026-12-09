# ==================== 橘汁新网关线路源 jn BEGIN ====================
# -*- coding: utf-8 -*-
# 橘汁视频 · 新网关版 TVBox / AVBox spider（Python / drpy）
# ============================================================================
# 【这是全新写的一份，不是对旧文件的修补】
#
# 旧版「橘汁视频（新）.py」走的是 https://gdsaj.hzhcbkj.cn（旧网关）。
# 旧网关的 JD4K 解析通道已经失效，videoUsableUrl 会返回
#   「解析视频地址失败 / 你触发了防盗」，导致 JD4K 线路播不了。
# 本文件改走 sun.json 里「橘汁 • APP」(csp_AppDrama) 配置指向的新网关
#   http://juziapp.hzhcbkj.cn
# 并按该插件的协议重新实现：publicParams 走 AES-CBC 加密成 paramsData、
# 参数走 dataKey 的 AES-ECB、签名用 zone 下发的二级公钥。
#
# 实测（2026-11-08）：新网关下 4 条 4K 线路全部可兑换出播放直链，包括
#   JD4K-可下载 / VIP4K / 自建4K-3 / 自建4K-4
#
# 用法：直接当普通 py 源导入 TVBox / AVBox 即可，无需其它文件。
#   - init(extend) 可传 JSON 覆盖配置，例如：
#       {"host":"http://juziapp.hzhcbkj.cn", "only4k":true}
#   - 类常量 ONLY_4K = True 时，详情页只保留线路名含 4K 的线路。
#   - 默认 host 会先尝试从 site 拉取最新 domain，失败则用内置值。
#
# 依赖：零第三方库。有 pycryptodome 时自动使用，没有则用内置纯 Python
#       AES / RSA 实现（首页推荐需要 AES 解密，已一并实现）。
#
# 说明：仅做协议兼容性实现，用于让已有本地配置正常工作；不涉及
#       学习进度、鉴权绕过或任何平台检测逻辑。请遵守平台规则合规使用。
# ============================================================================

import json
import re
import ssl
import time
import base64
import string
import random
import uuid
import os
import threading
import urllib.request
import urllib.parse

import collections
try:
    from base.spider import Spider as jzn__Base
except Exception:
    class jzn__Base:
        pass

# ---------------------------------------------------------------- 加密层
# AVBox 1.3.0 的 pip 只带 lxml/requests/pyquery，没有 pycryptodome。
# 原文件在模块顶层 `from Crypto...` 直接把整个源卡在导入阶段。
# 现在：能用 Crypto 就用（行为与原来完全一致），没有就用内置纯 Python 实现。
try:
    from Crypto.PublicKey import RSA as jzn__CryptoRSA
    from Crypto.Cipher import jzn_PKCS1_v1_5 as jzn__CryptoPKCS1
    from Crypto.Cipher import jzn_AES as jzn__CryptoAES
    jzn__HAVE_CRYPTO = True
except Exception:
    jzn__HAVE_CRYPTO = False


def jzn__pad(data, block=16):
    """PKCS#7 填充（与 Crypto.Util.Padding.pad 一致）"""
    n = block - (len(data) % block)
    return data + bytes([n]) * n


def jzn__unpad(data, block=16):
    n = data[-1]
    if 0 < n <= block and len(data) >= n:
        return data[:-n]
    return data


def jzn__gf_tables():
    alog = [0] * 256
    log = [0] * 256
    x = 1
    for i in range(255):
        alog[i] = x
        log[x] = i
        h = ((x << 1) ^ (0x1B if (x & 0x80) else 0)) & 0xFF
        x = h ^ x
    return alog, log


def jzn__mk_sbox():
    alog, log = jzn__gf_tables()
    sbox = [0] * 256
    for i in range(256):
        if i == 0:
            s = 0
        else:
            s = alog[(255 - log[i]) % 255]
        r = s
        for _ in range(4):
            s = ((s << 1) | (s >> 7)) & 0xFF
            r ^= s
        sbox[i] = r ^ 0x63
    return sbox


jzn__SBOX = jzn__mk_sbox()


def jzn__xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1) & 0xFF


def jzn__mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = jzn__xtime(a)
        b >>= 1
    return r


def jzn__key_expansion(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [jzn__SBOX[b] for b in t]
            t[0] ^= rcon
            rcon = jzn__xtime(rcon)
        elif nk > 6 and i % nk == 4:
            t = [jzn__SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def jzn__add_round_key(state, w, rnd):
    for c in range(4):
        kw = w[4 * rnd + c]
        for r in range(4):
            state[r + 4 * c] ^= kw[r]


def jzn__sub_bytes(state):
    for i in range(16):
        state[i] = jzn__SBOX[state[i]]


def jzn__shift_rows(state):
    # AES 行移位：第 r 行循环左移 r 位（state 为列主序 flat 索引 r + 4c）
    for r in range(1, 4):
        row = [state[r + 4 * c] for c in range(4)]
        for c in range(4):
            state[r + 4 * c] = row[(c + r) % 4]


def jzn__mix_columns(state):
    for c in range(4):
        a = [state[r + 4 * c] for r in range(4)]
        state[0 + 4 * c] = jzn__mul(a[0], 2) ^ jzn__mul(a[1], 3) ^ a[2] ^ a[3]
        state[1 + 4 * c] = a[0] ^ jzn__mul(a[1], 2) ^ jzn__mul(a[2], 3) ^ a[3]
        state[2 + 4 * c] = a[0] ^ a[1] ^ jzn__mul(a[2], 2) ^ jzn__mul(a[3], 3)
        state[3 + 4 * c] = jzn__mul(a[0], 3) ^ a[1] ^ a[2] ^ jzn__mul(a[3], 2)


def jzn__aes_encrypt_block(block, w, nr):
    state = list(block)
    jzn__add_round_key(state, w, 0)
    for rnd in range(1, nr):
        jzn__sub_bytes(state)
        jzn__shift_rows(state)
        jzn__mix_columns(state)
        jzn__add_round_key(state, w, rnd)
    jzn__sub_bytes(state)
    jzn__shift_rows(state)
    jzn__add_round_key(state, w, nr)
    return bytes(state)


class jzn__PureAES:
    MODE_ECB = 1
    MODE_CBC = 2

    @classmethod
    def new(cls, key, mode, iv=None):
        return cls(key, mode, iv)

    def __init__(self, key, mode, iv=None):
        if len(key) not in (16, 24, 32):
            raise ValueError('invalid AES key size')
        self.key = bytes(key)
        self.mode = mode
        self.iv = bytes(iv) if iv else b'\x00' * 16
        self._w, self._nr = jzn__key_expansion(self.key)

    def encrypt(self, data):
        out = bytearray()
        prev = self.iv
        for i in range(0, len(data), 16):
            blk = data[i:i + 16]
            if self.mode == jzn__PureAES.MODE_CBC:
                blk = bytes(a ^ b for a, b in zip(blk, prev))
            enc = jzn__aes_encrypt_block(blk, self._w, self._nr)
            out += enc
            prev = enc
        return bytes(out)


def jzn__der_read(buf, i):
    tag = buf[i]
    i += 1
    ln = buf[i]
    i += 1
    if ln & 0x80:
        n = ln & 0x7F
        ln = int.from_bytes(buf[i:i + n], 'big')
        i += n
    return tag, buf[i:i + ln], i + ln


def jzn__rsa_pub_from_der(der):
    """解析 DER：支持 SubjectPublicKeyInfo 与裸 RSAPublicKey"""
    tag, seq, _ = jzn__der_read(der, 0)
    if tag != 0x30:
        raise ValueError('bad rsa key')
    i = 0
    t1, first, i = jzn__der_read(seq, i)
    if i >= len(seq):
        raise ValueError('bad rsa key')
    t2, second, _ = jzn__der_read(seq, i)
    if t2 == 0x03:
        inner = second[1:]
        _, rs, _ = jzn__der_read(inner, 0)
    elif t2 == 0x30:
        rs = second
    else:
        raise ValueError('bad rsa key')
    j = 0
    _, nb, j = jzn__der_read(rs, j)
    _, eb, _ = jzn__der_read(rs, j)
    return int.from_bytes(nb, 'big'), int.from_bytes(eb, 'big')


class jzn__PurePKCS1:
    def __init__(self, key):
        self.n, self.e = key

    def encrypt(self, msg):
        k = (self.n.bit_length() + 7) // 8
        if len(msg) > k - 11:
            raise ValueError('data too long for RSA')
        ps = bytearray()
        while len(ps) < k - len(msg) - 3:
            b = os.urandom(1)
            if b != b'\x00':
                ps += b
        em = b'\x00\x02' + bytes(ps) + b'\x00' + msg
        c = pow(int.from_bytes(em, 'big'), self.e, self.n)
        return c.to_bytes(k, 'big')


if jzn__HAVE_CRYPTO:
    jzn_AES = jzn__CryptoAES
    jzn_PKCS1_v1_5 = jzn__CryptoPKCS1

    def jzn__rsa_public(der_b64):
        return jzn__CryptoPKCS1.new(jzn__CryptoRSA.import_key(base64.b64decode(der_b64)))
else:
    jzn_AES = jzn__PureAES
    jzn_PKCS1_v1_5 = jzn__PurePKCS1

    def jzn__rsa_public(der_b64):
        return jzn__PurePKCS1(jzn__rsa_pub_from_der(base64.b64decode(der_b64)))

# ---------------------------------------------------------------- AES 解密补充
# 内置的纯 Python AES 只有 encrypt；首页推荐数据(tag/list)是双层 AES-ECB
# 加密，这里补上逆变换，保证无 pycryptodome 的环境也能出首页。
jzn__INV_SBOX = [0] * 256
for _i, _v in enumerate(jzn__SBOX):
    jzn__INV_SBOX[_v] = _i


def jzn__inv_sub_bytes(state):
    for i in range(16):
        state[i] = jzn__INV_SBOX[state[i]]


def jzn__inv_shift_rows(state):
    for r in range(1, 4):
        row = [state[r + 4 * c] for c in range(4)]
        for c in range(4):
            state[r + 4 * c] = row[(c - r) % 4]


def jzn__inv_mix_columns(state):
    for c in range(4):
        a = [state[r + 4 * c] for r in range(4)]
        state[0 + 4 * c] = jzn__mul(a[0], 14) ^ jzn__mul(a[1], 11) ^ jzn__mul(a[2], 13) ^ jzn__mul(a[3], 9)
        state[1 + 4 * c] = jzn__mul(a[0], 9) ^ jzn__mul(a[1], 14) ^ jzn__mul(a[2], 11) ^ jzn__mul(a[3], 13)
        state[2 + 4 * c] = jzn__mul(a[0], 13) ^ jzn__mul(a[1], 9) ^ jzn__mul(a[2], 14) ^ jzn__mul(a[3], 11)
        state[3 + 4 * c] = jzn__mul(a[0], 11) ^ jzn__mul(a[1], 13) ^ jzn__mul(a[2], 9) ^ jzn__mul(a[3], 14)


def jzn__aes_decrypt_block(block, w, nr):
    state = list(block)
    jzn__add_round_key(state, w, nr)
    for rnd in range(nr - 1, 0, -1):
        jzn__inv_shift_rows(state)
        jzn__inv_sub_bytes(state)
        jzn__add_round_key(state, w, rnd)
        jzn__inv_mix_columns(state)
    jzn__inv_shift_rows(state)
    jzn__inv_sub_bytes(state)
    jzn__add_round_key(state, w, 0)
    return bytes(state)


def jzn__pureaes_decrypt(self, data):
    out = bytearray()
    prev = self.iv
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        dec = jzn__aes_decrypt_block(blk, self._w, self._nr)
        if self.mode == jzn__PureAES.MODE_CBC:
            dec = bytes(a ^ b for a, b in zip(dec, prev))
            prev = blk
        out += dec
    return bytes(out)


jzn__PureAES.decrypt = jzn__pureaes_decrypt


# ---------------------------------------------------------------- 新协议常量
jzn_UA = 'okhttp/3.12.1'
jzn_NATIVE_K = 'ed5fdsgucxumegqa'   # publicParams 的 AES-CBC key / iv

jzn_PUB_DEFAULT = ('MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCr8SzZhjYy+rsya1K09t8d2K50pWFoBkgUqMpKOiW'
               '+3IEVKd4eTdvg9RSOjQ82kypL6R9BnsmrS1V8s4PVDwjQbUtYhTPPC9Hz16qY7rpD6m0d2vr09/UpW'
               'Q5uOy9PR0QTrsioveZ+DIe9jc3C+zBCu/kZSY/R8stwJoiitki3gwIDAQAB')

jzn_VIDEO_RE = re.compile(r'(?i)\.(mp4|m3u8|flv|mkv|avi|ts|mov|mpd|m4a|wmv)(\?.*)?$')


def jzn__key_bytes(k):
    return k.encode() if isinstance(k, str) else k


def jzn__ecb_enc(s, key):
    return base64.b64encode(
        jzn_AES.new(jzn__key_bytes(key), jzn_AES.MODE_ECB).encrypt(jzn__pad(s.encode(), 16))).decode()


def jzn__ecb_dec(s, key):
    ct = base64.b64decode(s)
    if jzn__HAVE_CRYPTO:
        plain = jzn_AES.new(jzn__key_bytes(key), jzn_AES.MODE_ECB).decrypt(ct)
    else:
        plain = jzn__PureAES(jzn__key_bytes(key), jzn__PureAES.MODE_ECB).decrypt(ct)
    return jzn__unpad(plain).decode('utf-8', 'replace')


def jzn__cbc_enc(s, key, iv=None):
    iv = jzn__key_bytes(iv or key)
    return jzn_AES.new(jzn__key_bytes(key), jzn_AES.MODE_CBC, iv).encrypt(
        jzn__pad(s.encode(), 16)).hex()


def jzn__rsa_sign(data, pub):
    return base64.b64encode(jzn__rsa_public(pub).encrypt(data.encode())).decode()


def jzn__pb_data(raw):
    """取 ApiResult.data (field 3)"""
    for fn, wt, v in jzn__pb(raw):
        if fn == 3 and wt == 2:
            return v
    return b''


def jzn__pb_code(raw):
    for fn, wt, v in jzn__pb(raw):
        if fn == 1 and wt == 0:
            return v
    return -1

# ---------------------------------------------------------------- protobuf 工具
def jzn__varint(n):
    b = b''
    while True:
        x = n & 0x7f
        n >>= 7
        if n:
            b += bytes([x | 0x80])
        else:
            return b + bytes([x])


def jzn__f(num, wire, payload):
    t = jzn__varint((num << 3) | wire)
    if wire == 2:
        return t + jzn__varint(len(payload)) + payload
    return t + payload


def jzn__pb(buf):
    # 正确的 protobuf 解析：字段号 > 15 时 tag 是多字节 varint，
    # 只读一个字节会造成整体错位（老版本源文件就是因此只能按原始字节扫描）
    out = []
    i = 0
    n = len(buf)
    while i < n:
        tag = 0
        sh = 0
        while i < n:
            x = buf[i]; i += 1
            tag |= (x & 0x7f) << sh; sh += 7
            if not x & 0x80:
                break
        fn, wt = tag >> 3, tag & 7
        if fn == 0:
            break
        if wt == 0:
            v = 0; sh = 0
            while i < n:
                x = buf[i]; i += 1
                v |= (x & 0x7f) << sh; sh += 7
                if not x & 0x80:
                    break
            out.append((fn, wt, v))
        elif wt == 2:
            ln = 0; sh = 0
            while i < n:
                x = buf[i]; i += 1
                ln |= (x & 0x7f) << sh; sh += 7
                if not x & 0x80:
                    break
            out.append((fn, wt, buf[i:i + ln])); i += ln
        elif wt == 5:
            out.append((fn, wt, buf[i:i + 4])); i += 4
        elif wt == 1:
            out.append((fn, wt, buf[i:i + 8])); i += 8
        else:
            i += 1
    return out


def jzn__rnd(k):
    CH = string.ascii_letters + string.digits
    return ''.join(random.sample(list(CH), k - 1)) + '='

# ---------------------------------------------------------------- 内置分类兜底
# 新网关不提供 /api/v3/drama/getCategory（返回 400 No static resource），
# 与官方插件一致：接口拿不到时使用内置分类表。
jzn_CATEGORIES = [{'id': 20, 'name': '电影', 'converUrl': '{"class":"喜剧,爱情,恐怖,动作,科幻,剧情,战争,警匪,犯罪,动画,奇幻,武侠,冒险,枪战,恐怖,悬疑,惊悚,经典,青春,文艺,微电影,古装,历史,运动,农村,儿童,网络电影","area":"大陆,香港,台湾,美国,法国,英国,日本,韩国,德国,泰国,印度,意大利,西班牙,加拿大,其他","lang":"国语,英语,粤语,闽南语,韩语,日语,法语,德语,其它","year":"2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016,2015,2014,2013,2012,2011,2010","extend_sort":"最新,最热,好评"}', 'typeMid': 1, 'typeSort': 2, 'typePid': 0}, {'id': 21, 'name': '剧集', 'converUrl': '{"class":"古装,战争,青春,偶像,喜剧,家庭,犯罪,动作,奇幻,剧情,历史,经典,乡村,情景,商战,网剧,其他","area":"内地,韩国,香港,台湾,日本,美国,泰国,英国,新加坡,其他","lang":"国语,英语,粤语,闽南语,韩语,日语,其它","year":"2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016,2015,2014,2013,2012,2011,2010,2009,2008,2007,2006,2005,2004,2003,2002,2001,2000","extend_sort":"最新,最热,好评"}', 'typeMid': 1, 'typeSort': 1, 'typePid': 0}, {'id': 22, 'name': '综艺', 'converUrl': '{"class":"选秀,情感,访谈,播报,旅游,音乐,美食,纪实,曲艺,生活,游戏互动,财经,求职","area":"内地,港台,日韩,欧美","lang":"国语,英语,粤语,闽南语,韩语,日语,其它","year":"2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016,2015,2014,2013,2012,2011,2010","extend_sort":"最新,最热,好评"}', 'typeMid': 1, 'typeSort': 3, 'typePid': 0}, {'id': 23, 'name': '动漫', 'converUrl': '{"year":"2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016","extend_sort":"最新,最热,好评"}', 'typeMid': 1, 'typeSort': 6, 'typePid': 0}, {'id': 24, 'name': '短剧', 'converUrl': '{"class":"重生民国,穿越年代,现代言情,反转爽文,女恋总裁,闪婚离婚,都市脑洞,古装仙侠,其它","year":"2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016","extend_sort":"最新,最热,好评"}', 'typeMid': 1, 'typeSort': 4, 'typePid': 0}, {'id': 26, 'name': '漫剧', 'converUrl': '{}', 'typeMid': 1, 'typeSort': 5, 'typePid': 0}]


# ---------------------------------------------------------------- Spider
class JZNewRaw(jzn__Base):
    HOST_NAME = '橘汁-新网关'

    # 默认配置：来自 sun.json 里「橘汁 • APP」(csp_AppDrama) 的 ext
    DEFAULT = {
        # [FIX 2026-11-28] 原 host juziapp.hzhcbkj.cn 已 DNS 失效；原 site
        # 的 COS 桶返回 451。改用官方新配置地址，域名由配置动态下发。
        'host': 'http://vip1.hzhcbkj.cn',
        'site': 'https://1848463092.cdn.123clouddisk.com/1848463092/cct/az.txt',
        'publicKey': jzn_PUB_DEFAULT,
        'dataKey': 'ZU1DSFFWNENKMDYXVUQRN0ZJDUC4PQ==',
        'dataIv': 'OC1A06E197EF10CF3F6058CA7A803B5E',
        'pkg': 'com.asjdhjhd.mgd.p3',
        'appName': '橘汁',
        'version': '3.0.7.0',
        'decrypt': '1',
    }

    ONLY_4K = False        # True = 详情页只保留线路名含 4K 的线路
    TIMEOUT = 15
    CACHE_LIMIT = 128

    # ------------------------------------------------------------ 生命周期
    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.cfg = dict(self.DEFAULT)
        self.host = self.cfg['host']
        self.udid = uuid.uuid4().hex.upper()
        self.sec = ''              # zone 下发的二级公钥
        self._ready = False
        self._site_done = False
        self._cats = None
        self._detail_cache = {}
        self._home_cache = None      # (timestamp, list)，纯 Python 解密较慢，缓存 60s
        self._lock = threading.Lock()

    def getName(self):
        return self.HOST_NAME

    def init(self, extend=""):
        # 不联网：AVBox 在导入阶段可能调用 init，网络失败会卡住整个源
        try:
            if isinstance(extend, str) and extend.strip().startswith('{'):
                ext = json.loads(extend)
                if isinstance(ext, dict):
                    for k, v in ext.items():
                        if k in self.DEFAULT and v not in (None, ''):
                            self.cfg[k] = str(v)
                    if ext.get('host'):
                        self.host = self.cfg['host'].rstrip('/')
                        self._site_done = True   # 手动指定就不再拉 site
                    if str(ext.get('only4k', '')).lower() in ('1', 'true', 'yes'):
                        self.ONLY_4K = True
        except Exception:
            pass
        self._ready = False
        self.sec = ''
        self._site_done = bool(self.cfg.get('host')) and self._site_done
        try:
            self._detail_cache.clear()
            self._home_cache = None
        except Exception:
            pass

    def destroy(self):
        try:
            self._detail_cache.clear()
            self._home_cache = None
        except Exception:
            pass

    # ------------------------------------------------------------ 会话 / 网络
    def _http(self, url, data=None, headers=None, timeout=None):
        req = urllib.request.Request(url, data=data, headers=headers or {})
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout or self.TIMEOUT, context=ctx) as r:
            return r.read()

    def _get(self, path, headers, timeout=None):
        try:
            return self._http(self.host + path, None, headers, timeout)
        except Exception:
            return b''

    def _ensure(self):
        """懒加载：拉最新 domain + 取二级公钥，失败可重试"""
        if self._ready:
            return True
        with self._lock:
            if self._ready:
                return True
            if not self._site_done:
                self._site_done = True
                site = self.cfg.get('site', '')
                if site:
                    try:
                        raw = self._http(site, None, {'User-Agent': jzn_UA}, 8)
                        domain = (json.loads(raw.decode('utf-8', 'ignore')) or {}).get('domain', '')
                        if domain.startswith('http'):
                            self.host = domain.rstrip('/')
                    except Exception:
                        pass
            sec = self._zone()
            if sec:
                self.sec = sec
                self._ready = True
        return self._ready

    def _zone(self):
        ts = int(time.time() * 1000)
        r = jzn__rnd(16)
        sign = jzn__rsa_sign(str(ts) + r, self.cfg['publicKey'])
        # 关键：field 3 与 field 4 必须是同一个随机串，服务端拿 field 4
        # 参与 RSA 校验；field 2 是 sign，field 5 是干扰串。
        body = (jzn__f(1, 0, jzn__varint(ts)) + jzn__f(2, 2, sign.encode()) +
                jzn__f(3, 2, r.encode()) + jzn__f(4, 2, r.encode()) +
                jzn__f(5, 2, jzn__rnd(16).encode()))
        try:
            raw = self._http(self.host + '/api/v5/find/app/zone', body,
                             self._c_head(self.cfg['publicKey']))
        except Exception:
            return ''
        data = jzn__pb_data(raw)
        if not data:
            return ''
        strs = {fn: v.decode('utf-8', 'replace') for fn, wt, v in jzn__pb(data) if wt == 2}
        # 公钥分片在 field 2/3/4/5，field 1 是干扰串
        return ''.join(strs.get(k, '') for k in (2, 3, 4, 5))

    # ------------------------------------------------------------ 请求构造
    def _d_obj(self):
        return {"country": "CN", "vName": self.cfg['version'],
                "cpuId": "MT6893Z%2FCZA", "young": 0, "facturer": "OnePlus",
                "pkg": self.cfg['pkg'], "uuid": self.udid,
                "resolution": "1080x2272", "mac": "02%3A00%3A00%3A00%3A00%3A00",
                "abid": "397", "model": "PJX110", "plat": "android",
                "udid": self.udid, "dpi": "440", "net": "1", "lang": "zh",
                "brand": "OnePlus", "density": "2.75",
                "appName": self.cfg['appName'], "cpu": "arm64-v8a",
                "chid": "10000", "carrier": "%E8%81%94%E9%80%9A",
                "_vOsCode": "36", "vOs": "16", "v": 1, "tenantId": "",
                "vApp": self.cfg['version'].replace('.', ''),
                "device": 0, "androidID": self.udid}

    def _c_head(self, sec):
        """protobuf 接口头：publicParams 为 AES-CBC 加密后的 paramsData"""
        d = self._d_obj()
        ts = int(time.time() * 1000)
        f = jzn__rnd(16)
        d['sig'] = jzn__rsa_sign(str(ts) + f + d['vApp'], sec)
        b = jzn__ecb_enc(str(ts) + f, self.cfg['dataIv'])
        d.update({'random_str': f, 'timestamp': ts, 'sig2': b[:8], 'sig3': b[8:]})
        p = jzn__cbc_enc(json.dumps(d, separators=(',', ':'), ensure_ascii=False), jzn_NATIVE_K)
        return {'User-Agent': jzn_UA, 'Accept': 'application/x-protobuf',
                'Content-Type': 'application/x-protobuf',
                'Cache-Control': 'no-cache',
                'publicParams': json.dumps({'paramsData': p}, separators=(',', ':'))}

    def _e_head(self):
        """JSON 接口头：只加密 d()，不带 sig"""
        p = jzn__cbc_enc(json.dumps(self._d_obj(), separators=(',', ':'),
                                ensure_ascii=False), jzn_NATIVE_K)
        return {'User-Agent': jzn_UA, 'Accept': 'application/json',
                'Content-Type': 'application/json; charset=utf-8',
                'publicParams': json.dumps({'paramsData': p}, separators=(',', ':'))}

    def _g_body(self, mp):
        """SecureRequest：参数按 dataKey 做 AES-ECB 后分片"""
        ts = int(time.time() * 1000)
        f8, f20 = jzn__rnd(8), jzn__rnd(20)
        sb = '&'.join('%s=%s' % (k, v) for k, v in mp.items() if v not in (None, ''))
        s3 = f8 + jzn__ecb_enc(sb + str(ts), self.cfg['dataKey'])
        return (jzn__f(1, 2, s3[:20].encode()) + jzn__f(2, 2, s3[20:].encode()) +
                jzn__f(3, 2, f20.encode()) + jzn__f(4, 0, jzn__varint(ts)) +
                jzn__f(5, 2, f8.encode()))

    def _post(self, path, mp):
        if not self._ensure():
            return b''
        for attempt in (0, 1):
            try:
                raw = self._http(self.host + path, self._g_body(mp),
                                 self._c_head(self.sec or self.cfg['publicKey']))
            except Exception:
                return b''
            code = jzn__pb_code(raw)
            if code == 200:
                return jzn__pb_data(raw)
            if code in (100001, 100002, 100003) and attempt == 0:
                self._ready, self.sec = False, ''
                if not self._ensure():
                    return b''
                continue
            return b''
        return b''

    # ------------------------------------------------------------ 列表解析
    @staticmethod
    def _pic(cov):
        if not cov:
            return ''
        m = re.search(r'https?://[^\x00-\x20"\\]+', cov)
        return m.group(0) if m else ''

    @classmethod
    def _parse_list(cls, data):
        out = []
        if not data:
            return out
        for fn, wt, v in jzn__pb(data):
            if fn != 1 or wt != 2 or not isinstance(v, bytes) or len(v) < 8:
                continue
            d = {}
            for f2, w2, x in jzn__pb(v):
                if w2 == 2 and isinstance(x, bytes):
                    d[f2] = x.decode('utf-8', 'replace')
                elif w2 == 0:
                    d[f2] = x
            if not isinstance(d.get(3), int) or not d.get(5):
                continue
            out.append({'vod_id': str(d[3]), 'vod_name': d.get(5, ''),
                        'vod_pic': cls._pic(d.get(2, '')),
                        'vod_remarks': d.get(13, '') or ''})
        return out

    def _cache_put(self, cache, key, value):
        try:
            if len(cache) >= self.CACHE_LIMIT:
                cache.clear()
            cache[key] = value
        except Exception:
            pass

    # ------------------------------------------------------------ 首页 / 分类
    def _categories(self):
        if self._cats:
            return self._cats
        raw = self._get('/api/v3/drama/getCategory?orderBy=type_id', self._e_head())
        try:
            d = (json.loads(raw.decode('utf-8', 'ignore')) or {}).get('data')
            if isinstance(d, list) and d:
                self._cats = d
                return d
        except Exception:
            pass
        self._cats = jzn_CATEGORIES
        return self._cats

    def homeContent(self, filter):
        try:
            cats = self._categories()
            classes = [{'type_id': str(c['id']), 'type_name': c['name']}
                       for c in cats if c.get('name') != '公告']
            labels = [('class', '类型'), ('area', '地区'), ('lang', '语言'),
                      ('year', '年份'), ('extend_sort', '排序')]
            filters = {}
            for c in cats:
                try:
                    cv = json.loads(c.get('converUrl') or '{}')
                except Exception:
                    cv = {}
                fl = []
                for k, label in labels:
                    v = cv.get(k)
                    if v:
                        fl.append({'key': k, 'name': label,
                                   'value': [{'n': x, 'v': x} for x in v.split(',') if x]})
                if fl:
                    filters[str(c['id'])] = fl
            return {'class': classes, 'filters': filters}
        except Exception:
            return {'class': [], 'filters': {}}

    def homeVideoContent(self):
        if self._home_cache and time.time() - self._home_cache[0] < 60:
            return {'list': self._home_cache[1]}
        try:
            raw = self._get('/api/ex/v3/security/tag/list', self._e_head())
            j = json.loads(raw.decode('utf-8', 'ignore'))
            ds = j.get('data') or ''
            if self.cfg.get('decrypt', '1') != '0' and ds:
                ds = jzn__ecb_dec(ds, self.cfg['dataKey'])
                ds = jzn__ecb_dec(ds, self.cfg['dataIv'])
            arr = json.loads(ds) if ds else []
            seen, out = set(), []
            for block in arr:
                for sec in (block.get('sections') or []):
                    for v in (sec.get('vodList') or []):
                        vid = str(v.get('id', ''))
                        if not vid or vid in seen:
                            continue
                        seen.add(vid)
                        out.append({'vod_id': vid, 'vod_name': v.get('name', ''),
                                    'vod_pic': (v.get('coverImage') or {}).get('path', '') or '',
                                    'vod_remarks': v.get('remark', '') or ''})
            self._home_cache = (time.time(), out)
            return {'list': out}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            mp = {'pagesize': '21', 'typeId1': str(tid), 'page': str(pg or 1),
                  'vodOrderBy': '最新'}
            ext = extend if isinstance(extend, dict) else {}
            for k, dst in (('extend_sort', 'vodOrderBy'), ('area', 'vodArea'),
                           ('lang', 'vodLang'), ('class', 'vodClass'),
                           ('year', 'vodYear')):
                if ext.get(k):
                    mp[dst] = str(ext[k])
            lst = self._parse_list(self._post('/api/proto/v5/drama/category', mp))
            page = int(pg or 1)
            return {'list': lst, 'page': page,
                    'pagecount': page + 1 if len(lst) >= 21 else page,
                    'limit': 21, 'total': len(lst)}
        except Exception:
            return {'list': []}

    def searchContent(self, key, quick, pg="1"):
        try:
            data = self._post('/api/proto/v5/drama/search',
                              {'searchKeys': str(key), 'page': str(pg or 1),
                               'pagesize': '21'})
            return {'list': self._parse_list(data)}
        except Exception:
            return {'list': []}

    # ------------------------------------------------------------ 详情
    def detailContent(self, ids):
        try:
            raw = ids[0] if isinstance(ids, (list, tuple)) and ids else str(ids)
            vid = str(raw).strip().strip('/')
            if vid in self._detail_cache:
                return {'list': [self._detail_cache[vid]]}
            data = self._post('/api/proto/v5/drama/getDetail', {'id': vid})
            if not data:
                return {'list': []}
            dd = jzn__pb(data)
            meta = {}
            for fn, wt, v in dd:
                if wt == 2 and isinstance(v, bytes):
                    meta[fn] = v.decode('utf-8', 'replace')
                elif wt == 0:
                    meta[fn] = v

            lines = collections.OrderedDict()
            for fn, wt, v in dd:
                if fn != 29 or wt != 2:
                    continue
                e = {}
                for f2, w2, x in jzn__pb(v):
                    if w2 == 2 and isinstance(x, bytes):
                        e[f2] = x.decode('utf-8', 'replace')
                    elif w2 == 0:
                        e[f2] = x
                cn = e.get(10) or e.get(9) or '橘汁'
                src, path = e.get(9, ''), e.get(4, '')
                title = e.get(3) or e.get(2) or '正片'
                if not path:
                    continue
                if not jzn_VIDEO_RE.search(path):
                    path = base64.b64encode(json.dumps(
                        {'vodPlayFrom': src, 'playUrl': path},
                        separators=(',', ':'), ensure_ascii=False).encode()).decode()
                lines.setdefault(cn, []).append(title + '$' + path)

            if self.ONLY_4K:
                k4 = [k for k in lines if '4K' in k.upper()]
                if k4:
                    lines = collections.OrderedDict((k, lines[k]) for k in k4)

            intro = re.sub(r'<[^>]+>', '', meta.get(6) or meta.get(7) or '').strip()
            vod = {
                'vod_id': vid,
                'vod_name': meta.get(9, '') or '',
                'vod_pic': self._pic(meta.get(2, '')),
                'vod_remarks': meta.get(26, '') or '',
                'vod_year': str(meta.get(18, '') or ''),
                'vod_area': meta.get(1, '') or '',
                'vod_actor': meta.get(25, '') or '',
                'vod_director': meta.get(12, '') or '',
                'vod_content': intro,
                'vod_play_from': '$$$'.join(lines.keys()),
                'vod_play_url': '$$$'.join('#'.join(v) for v in lines.values()),
            }
            self._cache_put(self._detail_cache, vid, vod)
            return {'list': [vod]}
        except Exception:
            return {'list': []}

    # ------------------------------------------------------------ 播放
    def playerContent(self, flag, id, vipFlags=None):
        try:
            pid = str(id).strip()
            if jzn_VIDEO_RE.search(pid):
                return {'parse': 0, 'url': pid, 'header': {}}
            try:
                j = json.loads(base64.b64decode(pid).decode('utf-8', 'replace'))
            except Exception:
                return {'parse': 0, 'url': pid, 'header': {}}
            mp = {'vodPlayFrom': j.get('vodPlayFrom', ''),
                  'playUrl': j.get('playUrl', '')}
            data = self._post('/api/proto/v5/videoUsableUrl', mp)
            url = ''
            if data:
                for fn, wt, v in jzn__pb(data):
                    if fn == 1 and wt == 2:
                        url = v.decode('utf-8', 'replace')
                        break
            if not url.startswith('http'):
                return {'parse': 0, 'url': '', 'header': {}}
            return {'parse': 0, 'url': url, 'header': {}}
        except Exception:
            return {'parse': 0, 'url': '', 'header': {}}

    def liveContent(self, params):
        return {'list': []}

# ---- 门面适配 jn：新网关源只挂线路，不建独立站点 ----
class JZNewSpider(object):
    NAME = '橘汁新网关'

    def __init__(self):
        self.ob = None

    def init(self, extend=''):
        if self.ob is None:
            self.ob = JZNewRaw()
        try:
            self.ob.init('')
        except Exception:
            pass
        return None

    def destroy(self):
        try:
            self.ob.destroy()
        except Exception:
            pass

    @staticmethod
    def _quick(fn, wait, fallback):
        box = {}

        def run():
            try:
                box['r'] = fn()
            except Exception:
                box['r'] = fallback
        th = threading.Thread(target=run, daemon=True)
        th.start()
        th.join(wait)
        return box.get('r', fallback)

    def _catalog(self):
        """[FIX] 网关不可达时用内置分类表顶上，首页筛选栏不再全空。"""
        classes, filters = [], {}
        labels = (('class', '类型'), ('area', '地区'), ('lang', '语言'),
                  ('year', '年份'), ('extend_sort', '排序'))
        for c in jzn_CATEGORIES:
            tid = str(c.get('id') or '')
            if not tid:
                continue
            classes.append({'type_id': tid, 'type_name': str(c.get('name') or tid)})
            try:
                cv = json.loads(c.get('converUrl') or '{}')
            except Exception:
                cv = {}
            groups = []
            for key, label in labels:
                vals = [v for v in str(cv.get(key) or '').split(',') if v]
                if vals:
                    groups.append({'key': key, 'name': label,
                                   'value': [{'n': v, 'v': v} for v in vals]})
            if groups:
                filters[tid] = groups
        return {'class': classes, 'filters': filters, 'list': []}

    def homeContent(self, filter=True):
        if self.ob is None:
            self.init('')
        got = self._quick(lambda: self.ob.homeContent(filter), 4.0, {})
        if isinstance(got, dict) and got.get('class'):
            return got
        return self._catalog()

    def categoryContent(self, tid, pg='1', filter=True, extend=None):
        if self.ob is None:
            self.init('')
        got = self._quick(lambda: self.ob.categoryContent(tid, pg, filter, extend),
                          5.0, {})
        return got if isinstance(got, dict) else {'list': []}

    def searchContent(self, key, quick=False, pg='1'):
        kw = str(key or '').strip()
        if not kw:
            return {'list': []}
        got = self._quick(
            lambda: self.ob.searchContent(kw, quick, str(pg or 1)),
            3.2, {'list': []})
        return got if isinstance(got, dict) else {'list': []}

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        got = self._quick(lambda: self.ob.detailContent([str(vid)]), 3.2,
                          {'list': []})
        v = ((got or {}).get('list') or [{}])[0] if isinstance(got, dict) else {}
        if not isinstance(v, dict) or not str(v.get('vod_play_from') or ''):
            return {'list': []}
        return {'list': [dict(v)]}

    def playerContent(self, flag, id, vipFlags=None):
        got = self._quick(lambda: self.ob.playerContent(flag, id, vipFlags),
                          8.0, {'parse': 0, 'url': '', 'header': {}})
        return got if isinstance(got, dict) else {
            'parse': 0, 'url': '', 'header': {}}
# ==================== 橘汁新网关线路源 jn END ====================

Spider = JZNewSpider
