# 咖啡4K 独立源（GuluSpiderV2 同源客户端）：搜索/详情/播放，只挂「咖啡4K」这一条线
# 站点名固定「咖啡4K」，不显示咕噜；详情页里其它线路（咕噜4K/鲸宝4K/玫瑰4K…）全部不要
import os, sys, io, re, json, time, uuid, gzip, struct, socket, subprocess, tempfile
import secrets, base64, hashlib, hmac, random, threading, zlib, functools, itertools, collections, datetime
import urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor


class _BaseSpider(object):
    def init(self, extend=''):
        pass


BASE = "http://103.45.132.22:19987/app/bn"
_gl2_UA = "Dalvik/2.1.0 (Linux; U; Android 11; Pixel 4)"
\
\
\
\
\
\
\
\
\
\
\
_GLVER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),\
                           '.yingtan4k_glver.json') if '__file__' in globals() else ''
_FAKE_NAMES = ('x', 'gl', 'tv', 'v2', 'yy', 'gulu', 'gg')
_REAL_NAMES = ('2.3.0', '2.4.0', '2.8.0', '2.6.0', '2.7.0', '2.9.0', '3.1.0', '2.2.5')
APP_VERSIONS = [(n, '212') for n in _FAKE_NAMES] + [(n, '212') for n in _REAL_NAMES]
\
\
def _glver_load():
    try:
        if _GLVER_FILE and os.path.isfile(_GLVER_FILE):
            with open(_GLVER_FILE, encoding='utf-8') as _f:
                _d = json.load(_f)
            _v = _d.get('ver') if isinstance(_d, dict) else None
            if isinstance(_v, (list, tuple)) and len(_v) == 2 and _v[0]:
                return (str(_v[0]), str(_v[1]))
    except Exception:
        pass
    return None
def _glver_save(vn, vc):
    try:
        if _GLVER_FILE:
            _tmp = _GLVER_FILE + '.tmp'
            with open(_tmp, 'w', encoding='utf-8') as _f:
                json.dump({'ver': [vn, vc]}, _f)
            os.replace(_tmp, _GLVER_FILE)
    except Exception:
        pass
_APP_VERSION = _glver_load()                                      
\
\
_BACKEND = None
try:
    from Crypto.Cipher import AES as _PAES
    _BACKEND = "pycryptodome"
except ImportError:
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        _BACKEND = "cryptography"
    except ImportError:
        _BACKEND = "pure"
if _BACKEND == "pure":
    _SBOX = None
    def _init_sbox():
        global _SBOX, _INV_SBOX, _MUL2, _MUL3, _MUL9, _MUL11, _MUL13, _MUL14
        if _SBOX is not None: return
        p = q = 1
        sb = [0]*256
        while True:
            p = (p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0))
            q ^= q << 1; q ^= q << 2; q ^= q << 4
            q &= 0xFF
            if q & 0x80: q ^= 0x09
            x = q ^ ((q << 1) | (q >> 7)) ^ ((q << 2) | (q >> 6)) ^ ((q << 3) | (q >> 5)) ^ ((q << 4) | (q >> 4))
            sb[p] = x & 0xFF ^ 0x63
            if p == 1: break
        sb[0] = 0x63
        _SBOX = sb
        _INV_SBOX = [0]*256
        for i in range(256): _INV_SBOX[sb[i]] = i
        def xt(a):
            a <<= 1
            return (a ^ 0x1B) & 0xFF if a & 0x100 else a
        _MUL2 = [xt(i) for i in range(256)]
        _MUL3 = [_MUL2[i] ^ i for i in range(256)]
        _MUL9 = [0]*256; _MUL11 = [0]*256; _MUL13 = [0]*256; _MUL14 = [0]*256
        for i in range(256):
            m2 = _MUL2[i]; m4 = _MUL2[m2]; m8 = _MUL2[m4]
            _MUL9[i] = m8 ^ i; _MUL11[i] = m8 ^ m2 ^ i
            _MUL13[i] = m8 ^ m4 ^ i; _MUL14[i] = m8 ^ m4 ^ m2
    def _xtime(a):
        a <<= 1
        return (a ^ 0x1B) & 0xFF if a & 0x100 else a
    _RCON = [0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1B,0x36,0x6C,0xD8,0xAB,0x4D]
    \
    def _aes128_key_expand(key):
        _init_sbox()
        w = [list(key[i*4:i*4+4]) for i in range(4)]
        for i in range(4, 44):
            t = list(w[i-1])
            if i % 4 == 0:
                t = t[1:] + t[:1]
                t = [_SBOX[b] for b in t]
                t[0] ^= _RCON[i//4-1]
            w.append([w[i-4][j] ^ t[j] for j in range(4)])
        return w
    def _aes256_key_expand(key):
        _init_sbox()
        w = [list(key[i*4:i*4+4]) for i in range(8)]
        for i in range(8, 60):
            t = list(w[i-1])
            if i % 8 == 0:
                t = t[1:] + t[:1]
                t = [_SBOX[b] for b in t]
                t[0] ^= _RCON[i//8-1]
            elif i % 8 == 4:
                t = [_SBOX[b] for b in t]
            w.append([w[i-8][j] ^ t[j] for j in range(4)])
        return w
    def _aes_encrypt_block(w, block):
        s = [[block[r + 4*c] for c in range(4)] for r in range(4)]
        def add_round_key(rnd):
            for c in range(4):
                for r in range(4):
                    s[r][c] ^= w[rnd*4 + c][r]
        def sub_shift():
            for r in range(4):
                row = [_SBOX[s[r][(c + r) % 4]] for c in range(4)]
                for c in range(4): s[r][c] = row[c]
        def mix():
            for c in range(4):
                a = [s[r][c] for r in range(4)]
                s[0][c] = _MUL2[a[0]] ^ _MUL3[a[1]] ^ a[2] ^ a[3]
                s[1][c] = a[0] ^ _MUL2[a[1]] ^ _MUL3[a[2]] ^ a[3]
                s[2][c] = a[0] ^ a[1] ^ _MUL2[a[2]] ^ _MUL3[a[3]]
                s[3][c] = _MUL3[a[0]] ^ a[1] ^ a[2] ^ _MUL2[a[3]]
        nr = len(w)//4 - 1
        add_round_key(0)
        for rnd in range(1, nr):
            sub_shift(); mix(); add_round_key(rnd)
        sub_shift(); add_round_key(nr)
        out = bytearray(16)
        for c in range(4):
            for r in range(4): out[r + 4*c] = s[r][c]
        return bytes(out)
    def _aes_ecb_encrypt(w, data):
        return b"".join(_aes_encrypt_block(w, data[i:i+16]) for i in range(0, len(data), 16))
    def _pkcs7_pad(d):
        n = 16 - len(d) % 16
        return d + bytes([n])*n
    def _pkcs7_unpad(d):
        return d[:-d[-1]] if d and 1 <= d[-1] <= 16 else d
    def _cbc_encrypt(key, iv, data):
        w = _aes128_key_expand(key) if len(key) == 16 else _aes256_key_expand(key)
        data = _pkcs7_pad(data)
        out = bytearray(); prev = iv
        for i in range(0, len(data), 16):
            blk = bytes(a ^ b for a, b in zip(data[i:i+16], prev))
            prev = _aes_ecb_encrypt(w, blk)
            out += prev
        return bytes(out)
    def _cbc_decrypt(key, iv, data):
        _init_sbox()
        \
        w = _aes128_key_expand(key) if len(key) == 16 else _aes256_key_expand(key)
        nr = len(w)//4 - 1
        inv_sbox = _INV_SBOX
        def dec_block(blk):
            \
            s = [[blk[r + 4*c] for c in range(4)] for r in range(4)]
            def inv_shift():
                for r in range(4):
                    row = [s[r][(c - r) % 4] for c in range(4)]
                    for c in range(4): s[r][c] = row[c]
            def add_rk(rnd):
                for c in range(4):
                    for r in range(4): s[r][c] ^= w[rnd*4 + c][r]
            def inv_sub():
                for r in range(4):
                    for c in range(4): s[r][c] = inv_sbox[s[r][c]]
            def inv_mix():
                for c in range(4):
                    a = [s[r][c] for r in range(4)]
                    s[0][c] = _MUL14[a[0]] ^ _MUL11[a[1]] ^ _MUL13[a[2]] ^ _MUL9[a[3]]
                    s[1][c] = _MUL9[a[0]] ^ _MUL14[a[1]] ^ _MUL11[a[2]] ^ _MUL13[a[3]]
                    s[2][c] = _MUL13[a[0]] ^ _MUL9[a[1]] ^ _MUL14[a[2]] ^ _MUL11[a[3]]
                    s[3][c] = _MUL11[a[0]] ^ _MUL13[a[1]] ^ _MUL9[a[2]] ^ _MUL14[a[3]]
            add_rk(nr)
            for rnd in range(nr-1, 0, -1):
                inv_shift(); inv_sub(); add_rk(rnd); inv_mix()
            inv_shift(); inv_sub(); add_rk(0)
            out = bytearray(16)
            for c in range(4):
                for r in range(4): out[r + 4*c] = s[r][c]
            return bytes(out)
        out = bytearray(); prev = iv
        for i in range(0, len(data), 16):
            blk = data[i:i+16]
            out += bytes(a ^ b for a, b in zip(dec_block(blk), prev))
            prev = blk
        return bytes(out)
    def _ghash(h, data):
        \
        def gmul(a, b):
            \
            r = 0; v = b
            for i in range(127, -1, -1):
                if (a >> i) & 1: r ^= v
                v = (v >> 1) ^ (0xE1 << 120 if v & 1 else 0)
            return r
        def b2i(b): return int.from_bytes(b, "big")
        def i2b(i): return i.to_bytes(16, "big")
        y = 0
        for i in range(0, len(data), 16):
            blk = data[i:i+16]
            if len(blk) < 16: blk = blk + b"\x00" * (16 - len(blk))
            y = gmul(y ^ b2i(blk), b2i(h))
        return i2b(y)
    def _gcm_encrypt(key, nonce, plain):
        w = _aes256_key_expand(key)
        h = _aes_ecb_encrypt(w, b"\x00"*16)
        j0 = nonce + b"\x00\x00\x00\x01"                
        \
        ct = bytearray(); counter = 2
        for i in range(0, len(plain), 16):
            ctr_blk = nonce + counter.to_bytes(4, "big")
            ks = _aes_ecb_encrypt(w, ctr_blk)
            blk = plain[i:i+16]
            ct += bytes(a ^ b for a, b in zip(blk, ks[:len(blk)]))
            counter += 1
        pad_ct = ct + b"\x00" * ((16 - len(ct) % 16) % 16)
        lenblk = (0).to_bytes(8, "big") + (len(plain) * 8).to_bytes(8, "big")
        s = _ghash(h, pad_ct + lenblk)
        ekj0 = _aes_ecb_encrypt(w, j0)
        tag = bytes(a ^ b for a, b in zip(s, ekj0))
        return bytes(ct), tag
    def _gcm_decrypt(key, nonce, ct_tag):
        \
        nonce = ct_tag[:12] if nonce is None else nonce
        w = _aes256_key_expand(key)
        ct = ct_tag[:-16] if len(ct_tag) > 16 else ct_tag
        pt = bytearray(); counter = 2
        for i in range(0, len(ct), 16):
            ctr_blk = nonce + counter.to_bytes(4, "big")
            ks = _aes_ecb_encrypt(w, ctr_blk)
            blk = ct[i:i+16]
            pt += bytes(a ^ b for a, b in zip(blk, ks[:len(blk)]))
            counter += 1
        return bytes(pt)
def aes_cbc_encrypt(key, iv, data):
    if _BACKEND == "pycryptodome":
        return _PAES.new(key, _PAES.MODE_CBC, iv).encrypt(\
            data + bytes([16 - len(data) % 16]) * (16 - len(data) % 16))
    if _BACKEND == "cryptography":
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        pad = 16 - len(data) % 16
        return enc.update(data + bytes([pad])*pad) + enc.finalize()
    return _cbc_encrypt(key, iv, data)
def aes_cbc_decrypt(key, iv, data):
    if _BACKEND == "pycryptodome":
        return _PAES.new(key, _PAES.MODE_CBC, iv).decrypt(data)
    if _BACKEND == "cryptography":
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        return dec.update(data) + dec.finalize()
    return _cbc_decrypt(key, iv, data)
def pkcs7_unpad(d):
    return d[:-d[-1]] if d and 1 <= d[-1] <= 16 else d
def aes_gcm_encrypt(key, nonce, data):
    """返回 nonce+ct+tag"""
    if _BACKEND == "pycryptodome":
        ci = _PAES.new(key, _PAES.MODE_GCM, nonce, mac_len=16)
        ct = ci.encrypt(data)
        return nonce + ct + ci.digest()
    if _BACKEND == "cryptography":
        ct = AESGCM(key).encrypt(nonce, data, None)
        return nonce + ct
    ct, tag = _gcm_encrypt(key, nonce, data)
    return nonce + ct + tag
def aes_gcm_decrypt(key, nonce, ct):
    """ct 含尾部 16B tag (忽略校验)"""
    if _BACKEND == "pycryptodome":
        return _PAES.new(key, _PAES.MODE_GCM, nonce, mac_len=16).decrypt(ct)
    if _BACKEND == "cryptography":
        return AESGCM(key).decrypt(nonce, ct, None)
    return _gcm_decrypt(key, nonce, ct)
_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_A = P_A = _P - 3
_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
\
def _pt_add(p1, p2):
    if p1 is None: return p2
    if p2 is None: return p1
    x1, y1 = p1; x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % _P == 0: return None
        lam = (3 * x1 * x1 + _A) * pow(2 * y1, _P - 2, _P) % _P
    else:
        lam = (y2 - y1) * pow((x2 - x1) % _P, _P - 2, _P) % _P
    x3 = (lam * lam - x1 - x2) % _P
    y3 = (lam * (x1 - x3) - y1) % _P
    return (x3, y3)
def _pt_mul(k, pt):
    r = None
    while k:
        if k & 1: r = _pt_add(r, pt)
        pt = _pt_add(pt, pt)
        k >>= 1
    return r
def ecdh_keypair():
    priv = secrets.randbelow(_N - 1) + 1
    pub = _pt_mul(priv, (_GX, _GY))
    pub65 = b"\x04" + pub[0].to_bytes(32, "big") + pub[1].to_bytes(32, "big")
    return priv, pub65
def ecdh_shared(priv, server_pub65):
    sx = int.from_bytes(server_pub65[1:33], "big")
    sy = int.from_bytes(server_pub65[33:65], "big")
    shared = _pt_mul(priv, (sx, sy))
    return shared[0].to_bytes(32, "big")
def pb_varint(n):
    out = b""
    while True:
        b = n & 0x7F; n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n: return out
def pb_read_varint(data, i):
    r, s = 0, 0
    while True:
        b = data[i]; i += 1
        r |= (b & 0x7F) << s
        if not (b & 0x80): return r, i
        s += 7
def pb_field(fnum, wire, payload):
    tag = pb_varint((fnum << 3) | wire)
    if wire == 0: return tag + pb_varint(payload)
    if wire == 2: return tag + pb_varint(len(payload)) + payload
    raise ValueError("wire")
def pb_var(fnum, val):  return pb_field(fnum, 0, val)
def pb_bytes(fnum, b):  return pb_field(fnum, 2, b)
def pb_str(fnum, s):    return pb_field(fnum, 2, s.encode("utf-8") if isinstance(s, str) else s)
\
def pb_decode(data):
    out, i, n = [], 0, len(data)
    while i < n:
        try:
            tag, i = pb_read_varint(data, i)
            fnum, wire = tag >> 3, tag & 7
            if wire == 0:
                val, i = pb_read_varint(data, i)
                out.append((fnum, 0, val))
            elif wire == 2:
                ln, i = pb_read_varint(data, i)
                out.append((fnum, 2, data[i:i+ln])); i += ln
            elif wire == 1:
                out.append((fnum, 1, data[i:i+8])); i += 8
            elif wire == 5:
                out.append((fnum, 5, data[i:i+4])); i += 4
            else:
                break
        except (IndexError, ValueError):
            break
    return out
def deflate_raw(data, level=6):
    c = zlib.compressobj(level, zlib.DEFLATED, -15)
    return c.compress(data) + c.flush()
def inflate_raw(data):
    return zlib.decompressobj(-15).decompress(data)
class GuluClient:
    def __init__(self):
        self.session_id = None
        self.key = None
        self.android_id = secrets.token_hex(8).encode()              
        self._booted = False
        self._last_search = 0
        self._last_m61 = 0                                
        self.parse_apis = {}                                   
        self.parse_api_ids = {}                                           
        self.app_ver = _APP_VERSION                                       
    def _post(self, body, session_id="", handshake_key=""):
        req = urllib.request.Request(BASE + "/v2", data=body, method="POST")
        req.add_header("Content-Type", "application/x-protobuf")
        req.add_header("User-Agent", _gl2_UA)
        req.add_header("X-Player-Page-Protection", "1")
        if session_id: req.add_header("X-Session-Id", session_id)
        if handshake_key: req.add_header("X-Handshake-Key", handshake_key)
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.read()
    def ensure(self):
        """握手 + boot (含设备指纹, 是解锁播放的关键)"""
        if self.key is not None and self._booted:
            return True
        if not self.handshake():
            return False
        return self.boot()
    def handshake(self):
        priv, pub65 = ecdh_keypair()
        inner = pb_var(1, 1) + pb_var(2, 1) + pb_var(3, 1)
        outer = pb_bytes(1, pub65) + pb_str(2, "1.0.0") + pb_bytes(3, inner)
        hex_key = secrets.token_hex(16)                             
        iv = os.urandom(16)
        ct = aes_cbc_encrypt(hex_key.encode(), iv, zlib.compress(outer, 5))
        body = base64.b64encode(iv + ct)
        try:
            resp = self._post(body, handshake_key=hex_key)
        except Exception:
            return False
        raw = base64.b64decode(resp)
        plain = pkcs7_unpad(aes_cbc_decrypt(hex_key.encode(), raw[:16], raw[16:]))
        data = zlib.decompress(plain)
        fields = {}
        for f, w, v in pb_decode(data):
            fields.setdefault(f, v)
        if 1 not in fields or 2 not in fields: return False
        self.session_id = fields[1].decode()
        spub = fields[2]
        shared = ecdh_shared(priv, spub)
        \
        prk = hmac.new(self.session_id.encode(), shared, hashlib.sha256).digest()
        okm = b""; t = b""; i = 1
        while len(okm) < 32:
            t = hmac.new(prk, t + b"v2-session" + bytes([i]), hashlib.sha256).digest()
            okm += t; i += 1
        self.key = okm[:32]
        return True
    def boot(self):
        """选出一个服务端认可的客户端版本并完成 boot (失败则换下一个候选版本)"""
        return self._select_version()
    def _version_ok(self):
        """版本闸门探针: m=66 feed48 能拿到列表才算这个版本没过期"""
        try:
            r = self.api(3, 66, _m66_body(48, 1))
            p = (r or {}).get("payload") or b""
            return len(p) > 100
        except Exception:
            return False
    def _select_version(self):
        global _APP_VERSION
        cands = []
        for _c in (_APP_VERSION,) + tuple(APP_VERSIONS):
            if _c and _c not in cands:
                cands.append(_c)
        for vn, vc in cands:
            self.app_ver = (vn, vc)
            self._booted = False
            try:
                if not self._do_boot():
                    continue
                if self._version_ok():
                    _APP_VERSION = (vn, vc)
                    _glver_save(vn, vc)
                    return True
            except Exception:
                continue
        return False
    def _do_boot(self):
        """AppBoot — 三层嵌套设备信息; 不带版本号服务器返回 500 getAppVersion() on null"""
        aid = self.android_id.decode()
        vn, vc = self.app_ver
        device_info = pb_str(1, "咕噜咕噜") + pb_str(2, vn) \
                    + pb_str(3, "com.jymqfh.xee") + pb_str(4, aid) + pb_str(5, vc)
        device_state = pb_str(1, aid) + pb_var(2, 0) + pb_str(3, "11") \
                     + pb_str(4, "Pixel 4") + pb_str(5, "google/redfin/redfin:11/RQ3A.211001.001") \
                     + pb_str(6, "google") + pb_str(7, "redfin") + pb_var(8, 0) \
                     + pb_str(9, "unknown") + pb_str(10, "unknown") + pb_var(11, 0) \
                     + pb_var(12, 30)
        boot_body = pb_str(1, "v1") + pb_str(2, "Android 11") + pb_str(3, "gulu") \
                  + pb_bytes(4, device_info) + pb_bytes(5, device_state)
        r = self.api(1, 0, boot_body)
        self._booted = r is not None
        \
        if r and r.get("payload"):
            try:
                self.parse_apis = {}
                self.parse_api_ids = {}
                for f, w, v in pb_decode(r["payload"]):
                    if f == 7 and w == 2:
                        aid = name = url = None
                        for sf, sw, sv in pb_decode(v):
                            if sf == 1 and sw == 0: aid = sv
                            elif sf == 2 and sw == 2: name = _safe_str(sv)
                            elif sf == 3 and sw == 2: url = _safe_str(sv)
                        if name and url:
                            self.parse_apis[name] = url
                            if aid is not None:
                                self.parse_api_ids[name] = aid
            except Exception:
                pass
        return self._booted
    def api(self, service, method, body=b""):
        if self.key is None: return None
        \
\
        if method == 61:
            wait = 2.8 - (time.time() - self._last_m61)
            if wait > 0 and self._last_m61 > 0:
                time.sleep(wait)
            self._last_m61 = time.time()
        req_id = int(time.time() * 1000)
        ts = req_id
        inner = pb_var(1, req_id) + pb_var(2, service) + pb_var(3, method) \
              + pb_bytes(4, self.android_id) + pb_bytes(5, b"") \
              + pb_bytes(6, body) + pb_var(7, ts)
        compressed = deflate_raw(inner, 6)
        blob = aes_gcm_encrypt(self.key, os.urandom(12), compressed)
        outer = pb_var(1, ts) + pb_bytes(2, blob)
        try:
            resp = self._post(outer, session_id=self.session_id)
        except Exception:
            return None
        fields = pb_decode(resp)
        enc = next((v for f, w, v in fields if f == 2 and w == 2), None)
        if enc is None or len(enc) < 28: return None
        plain = aes_gcm_decrypt(self.key, enc[:12], enc[12:])
        try:
            data = inflate_raw(plain)
        except Exception:
            return None
        out = pb_decode(data)
        code = next((v for f, w, v in out if f == 2 and w == 0), None)
        \
        msg = next((v for f, w, v in out if f == 3 and w == 2), None)
        payload = next((v for f, w, v in out if f == 4 and w == 2), None)
        return {"code": code, "msg": msg, "payload": payload}
CATEGORIES = [\
    {"type_id": "1", "type_name": "推荐"},\
    {"type_id": "2", "type_name": "电影"},\
    {"type_id": "3", "type_name": "剧集"},\
    {"type_id": "5", "type_name": "短剧"},\
    {"type_id": "6", "type_name": "动漫"},\
    {"type_id": "7", "type_name": "综艺"},\
]
\
\
\
\
CHANNEL_CONF = {\
    "1": ("48", [("48", "今日最受欢迎")]),\
    "2": ("2",  [("2", "全部"), ("50", "今日热门"),\
                 ("79", "海外上升榜"), ("65", "豆瓣Top250")]),\
    "3": ("3",  [("3", "全部"), ("55", "今日热门"), ("67", "美剧人气榜"),\
                 ("68", "韩剧热播榜"), ("69", "日剧热度榜")]),\
    "5": ("61", [("61", "今日热门")]),\
    "6": ("59", [("59", "今日热门"), ("72", "日漫人气榜"), ("73", "少儿必看榜")]),\
    "7": ("57", [("57", "今日热门"), ("75", "海外综艺榜")]),\
}
\
_LEGACY_MAP = {\
    "movie": "2", "tv": "3", "variety": "7", "anime": "6", "short": "5",\
    "doc": "6", "cn": "3", "hk": "3", "tw": "3", "us": "3", "kr": "3",\
    "jp": "3", "th": "3", "uk": "3", "ru": "3",\
    "c1": "2", "c2": "3", "c3": "7", "c4": "6", "c5": "5",\
}
\
def _m66_body(cat_id, page, year="", sort=""):
    """m=66 VodChannelPage 请求体
    f1=varint频道/板块ID; f2=varint页码 (plain varint, wrapped 编码会被忽略!)
    f3年份/f5排序: 服务器实测无效 (APP 分类页无筛选UI), 保留参数仅为兼容"""
    body = pb_var(1, cat_id) + pb_var(2, page if page > 0 else 1)
    return body
LINE_NAMES = {"dyttm3u8": "电影天堂", "bfzym3u8": "暴风资源",\
              "lzm3u8": "量子资源", "ffm3u8": "非凡资源",\
              "qq": "腾讯视频", "qiyi": "爱奇艺", "youku": "优酷",\
              "mgtv": "芒果TV",\
              "newxfyun": "咕噜4K", "xfyun": "咕噜4K二线",\
              "CO4K": "咖啡4K超清", "jplink": "金牌极速",\
              "rose": "玫瑰4K", "NBY": "蚂蚁资源",\
              "qsvip": "旋风VIP", "qingshan": "青山资源",\
              "JD4K": "鲸宝4K", "iyf4k": "爱壹帆4K",\
              "pylg": "片源LG", "covip": "咖啡VIP", "bilibili": "哔哩哔哩"}
\
\
\
\
CIPHER_API = {\
    "CO4K_":     "咖啡4K",\
    "rose_":     "咖啡4K",\
    "NBY-":      "蚂蚁",\
    "qsvip-":    "熊出没",\
    "qingshan-": "熊出没",\
    "JP-":       "旋风金牌",\
    "xfy-":      "新咕噜4K",\
    "JD-":       "鲸澜解析",\
}
\
\
\
FLAG_API = {\
    "咕噜4K":     "新咕噜4K",\
    "咕噜4K二线": "咕噜4K总接口",\
    "玫瑰4K":     "咖啡4K",\
    "咖啡4K":     "咖啡4K",\
    "金牌极速":   "旋风金牌",\
    "蚂蚁资源":   "蚂蚁",\
    "旋风VIP":    "熊出没",\
    "青山资源":   "熊出没",\
    "鲸宝4K":     "鲸澜解析",\
}
\
API_FALLBACK = {\
    "咖啡4K":   "https://co4k.1ljx.com:32010/api/?key=6db7285d-c228-4cee-918e-67a01ef7c3f8&url=",\
    "蚂蚁":     "https://api.nbyjson.top:7788/api/?key=8LJohkjTZHC2F9ct48&url=",\
    "熊出没":   "https://jf.hxx2023.cc/api?key=Uw5rZokFSAywqcLN&url=",\
    "旋风金牌": "http://111.170.58.215:4470/api.php?id=",\
    "咕噜金牌": "http://111.170.58.215:4470/api.php?id=",\
    "鲸澜解析": "https://jiexi.jdyx.pro/api/?key=8a94da668d980bae94fbc8dd3fd115ce&url=",\
    "咕噜4K总接口": "https://xfyvideochandi.online/p.php?id=",\
    "新咕噜4K": "http://172.247.189.48:7788/dsxt/api.php?user=xt&key=969632c8da19b3ef8c56e5b51011d5e0&j=19227eae77225a30&url=",\
    "咕噜4K":   "http://172.247.189.48:7788/dsxt/api.php?user=xt&key=e1234a9df0358c6d78f20721a1b7b055&j=b8582063bca37121&url=",\
}
\
def _cipher_prefix(url):
    """密文前缀识别: xfy-xxx / CO4K_xxx / NBY-xxx ..."""
    for p in CIPHER_API:
        if url.startswith(p):
            return p
    return None
_UNK_LINE_STATE = {}                       
\
def _ssl_ctx():
    """忽略证书校验的 SSL 上下文 (播放探测用)"""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx
def _quick_playable(url, timeout=7):
    """快速可播性校验: 前16字节为 m3u8/ftyp 或 HTTP 200"""
    try:
        rq = urllib.request.Request(url)
        rq.add_header("User-Agent", _gl2_UA)
        with urllib.request.urlopen(rq, timeout=timeout, context=_ssl_ctx()) as r:
            head = r.read(16)
            if head.startswith(b"#EXTM3U") or head[4:8] == b"ftyp":
                return True
            return r.status == 200
    except Exception:
        return False
def _server_parse(cid, timeout_note=""):
    """m=69 服务器代理解析: 请求 {f1:接口id, f2:密文}, 走咖啡4K 万能受理口"""
    c = _get(None)
    if not c:
        return ""
    for name, hard_id in (("咖啡4K", 23), ("咖啡", 22)):
        aid = (getattr(c, "parse_api_ids", None) or {}).get(name, hard_id)
        try:
            r = c.api(3, 69, pb_var(1, aid) + pb_str(2, cid))
            p = (r or {}).get("payload") or b""
            if p:
                url = next((v.decode("utf-8", "replace")\
                            for f, w, v in pb_decode(p) if f == 2 and w == 2), "")
                url = url.replace("\\/", "/")
                if url.startswith("http"):
                    return url
        except Exception:
            continue
    return ""
def _unknown_line_alive(line_name, sample_url):
    """未知前缀线路存活探测 (缓存2h): 解析出可播真链才算活"""
    now = time.time()
    st = _UNK_LINE_STATE.get(line_name)
    if st and now - st[0] < 7200:
        return st[1]
    ok = False
    try:
        url = _server_parse(sample_url)
        ok = bool(url) and _quick_playable(url)
    except Exception:
        ok = False
    _UNK_LINE_STATE[line_name] = (now, ok)
    return ok
def _get(client):
    """获取(或重建)客户端单例"""
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = GuluClient()
    if not _CLIENT.ensure():
        _CLIENT = GuluClient()
        if not _CLIENT.ensure():
            return None
    return _CLIENT
_CLIENT = None
_search_cache = {}                               
\
def _safe_str(b):
    try:
        return b.decode("utf-8")
    except Exception:
        return ""
def _parse_vod_item(item_bytes):
    """搜索/榜单 里的视频条目 -> dict"""
    fields = pb_decode(item_bytes)
    d = {}
    for f, w, v in fields:
        if w == 0:
            if f == 1: d["id"] = v
            elif f == 2: d["year"] = v
            elif f == 4: d["type"] = v
        elif w == 2:
            if f == 3: d["name"] = _safe_str(v)
            elif f == 6: d["pic"] = _safe_str(v)
            elif f == 9: d["remark_alt"] = _safe_str(v)
            elif f == 11: d["remark"] = _safe_str(v)
    return d
def _rank_modules(payload):
    """解析 VodRankPage 响应为模块列表 [(模块名, 分类名, [video,...]), ...]"""
    mods = []
    if not payload: return mods
    for f, w, v in pb_decode(payload):
        if w != 2 or len(v) < 100: continue
        try:
            sub = pb_decode(v)
        except Exception:
            continue
        f66s = [vv for ff, ww, vv in sub if ff == 66 and ww == 2]
        if not f66s: continue
        name = ""
        cat = ""
        for ff, ww, vv in sub:
            if ff == 3 and ww == 2: name = _safe_str(vv)
            elif ff == 7 and ww == 2: cat = _safe_str(vv)
        vids = []
        for vv in f66s:
            d = _parse_vod_item(vv)
            if d.get("id") and d.get("name"):
                vids.append(d)
        if vids:
            mods.append((name, cat, vids))
    return mods
def _vod_list_from_payload(payload):
    """从 API payload 提取视频列表 (兼容三种结构)
    1. VodRankPage: payload {f1: 模块{f66: [video]}} → 展开所有模块
    2. 包装器: {f1: id, f2: name(str), f3: video}
    3. 直接视频: {f1: vod_id(int), f2: year(int), f3: title}
    """
    if not payload: return []
    items = []
    for f, w, v in pb_decode(payload):
        if w != 2 or len(v) < 30: continue
        try:
            sub = pb_decode(v)
        except Exception:
            continue
        f66s = [vv for ff, ww, vv in sub if ff == 66 and ww == 2]
        if f66s:
            for vv in f66s:
                d = _parse_vod_item(vv)
                if d.get("id") and d.get("name"):
                    items.append(d)
            continue
        f2_is_int = any(ff == 2 and ww == 0 for ff, ww, _ in sub)
        if f2_is_int:
            d = _parse_vod_item(v)
            if d.get("id") and d.get("name"):
                items.append(d)
        else:
            for ff, ww, vv in sub:
                if ff == 3 and ww == 2 and len(vv) > 30:
                    d = _parse_vod_item(vv)
                    if d.get("id") and d.get("name"):
                        items.append(d)
    return items
class GuluSpiderV2Base(_BaseSpider):
    HOST = "http://103.45.132.22:22670"
    \
    def getName(self):
        return "咖啡4K"
    def init(self, extend=""):
        pass
    def isVideoFormat(self, url):
        return False
    def manualVideoCheck(self):
        return False
    def _build_filters(self):
        """分类筛选器: 榜单板块选择 (对齐 APP 分类页的榜单堆叠布局)"""
        filters = {}
        for cat in CATEGORIES:
            tid = cat["type_id"]
            conf = CHANNEL_CONF.get(tid)
            if not conf:
                continue
            mods = conf[1]
            \
            if len(mods) <= 1:
                continue
            filters[tid] = [\
                {"key": "by", "name": "榜单",\
                 "value": [{"n": n, "v": v} for v, n in mods]},\
            ]
        return filters
    def homeContent(self, filter=1):
        c = _get(None)
        result = {"class": [], "list": []}
        \
        for cat in CATEGORIES:
            result["class"].append({"type_id": cat["type_id"],\
                                    "type_name": cat["type_name"]})
        if filter:
            result["filters"] = self._build_filters()
        try:
            r = c.api(3, 66, _m66_body(48, 1))
            if r and r.get("payload"):
                for d in _vod_list_from_payload(r["payload"])[:24]:
                    result["list"].append(self._item_to_home(d))
        except Exception:
            pass
        return result
    def homeVideoContent(self):
        c = _get(None)
        try:
            r = c.api(3, 66, _m66_body(48, 1))
            if r and r.get("payload"):
                lst = [self._item_to_home(d) for d in _vod_list_from_payload(r["payload"])[:24]]
                return {"list": lst}
        except Exception:
            pass
        return {}
    def _item_to_home(self, d):
        return {\
            "vod_id": str(d["id"]),\
            "vod_name": d.get("name", ""),\
            "vod_pic": d.get("pic", ""),\
            "vod_remark": d.get("remark") or d.get("remark_alt") or "",\
        }
    def categoryContent(self, tid, pg=1, filter=1, extend=None):
        """分类页 (对齐 APP): 频道默认feed 或 筛选选中的榜单板块
        tid: 频道id("1".."7") / 板块id(如"50") / 旧版type_id(自动映射)
        extend["by"]: 榜单板块id (筛选器选择结果)
        分页: m=66 f2=plain varint; 响应 f65={f1:页码,f2:每页,f3:总页数,f4:总条数}"""
        c = _get(None)
        try:
            page = int(pg) if pg else 1
        except (ValueError, TypeError):
            page = 1
        ext = extend or {}
        if isinstance(ext, str):
            try:
                ext = json.loads(ext)
            except Exception:
                ext = {}
        if not isinstance(ext, dict):
            ext = {}
        tid = str(tid)
        conf = CHANNEL_CONF.get(tid)
        if conf:
            feed = ext.get("by") or ext.get("sort") or ""
            if feed and any(v == str(feed) for v, _ in conf[1]):
                feed_id = int(feed)                   
            else:
                feed_id = int(conf[0])                  
        else:
            mapped = _LEGACY_MAP.get(tid)
            if mapped:
                feed_id = int(CHANNEL_CONF[mapped][0])                
            else:
                try:
                    feed_id = int(tid)                       
                except (ValueError, TypeError):
                    return {"list": []}
        body = _m66_body(feed_id, page)
        \
        items = []
        payload = b""
        for attempt in range(2):
            r = c.api(3, 66, body)
            payload = (r or {}).get("payload") or b""
            if payload and len(payload) > 100:
                items = [self._item_to_home(d)\
                         for d in _vod_list_from_payload(payload)]
                break
            if attempt == 0:
                time.sleep(1.5)
        per = pagecount = total = 0
        try:
            for f, w, v in pb_decode(payload):
                if f == 65 and w == 2:
                    meta = {sf: sv for sf, sw, sv in pb_decode(v) if sw == 0}
                    per = int(meta.get(2) or 0)
                    pagecount = int(meta.get(3) or 0)              
                    total = int(meta.get(4) or 0)                 
                    break
        except Exception:
            pass
        if pagecount > 0:
            hasmore = 1 if page < pagecount else 0
        else:
            \
            pagecount = page + 1 if len(items) >= 2 else page
            hasmore = 1 if len(items) >= 2 else 0
        return {"list": items, "page": page,\
                "pagecount": pagecount,\
                "limit": per or max(len(items), 1), "total": total or len(items),\
                "hasmore": hasmore}
    def detailContent(self, ids=None):
        c = _get(None)
        if not ids:
            return {}
        try:
            vid = int(str(ids[0]).strip())
        except (ValueError, TypeError, IndexError):
            return {}
        body = pb_var(1, vid) + pb_str(4, "APP_PLATFORM_ANDROID_TV") + pb_var(5, 0)
        r = c.api(3, 62, body)
        if not r or not r.get("payload"):
            return {}
        detail = pb_decode(r["payload"])
        vod = {\
            "vod_id": str(vid),\
            "vod_name": "", "vod_pic": "", "vod_actor": "",\
            "vod_director": "", "vod_area": "", "vod_year": "",\
            "vod_content": "", "vod_remarks": "", "type_name": "",\
        }
        genres, actors, directors = [], [], []
        sources = []                                         
        for f, w, v in detail:
            if w == 0: continue
            if f == 5: vod["vod_name"] = _safe_str(v)
            elif f == 13: vod["vod_pic"] = _safe_str(v)
            elif f == 17: actors.append(_safe_str(v))
            elif f == 18: directors.append(_safe_str(v))
            elif f == 12: genres.append(_safe_str(v))
            elif f == 21: vod["vod_content"] = _safe_str(v)
            elif f == 22: vod["vod_remarks"] = _safe_str(v)
            elif f == 28: vod["vod_area"] = _safe_str(v)
            elif f == 30: vod["vod_year"] = _safe_str(v)
            elif f == 75 and w == 2:
                src = pb_decode(v)
                src_name = ""
                eps = []
                for sf, sw, sv in src:
                    if sf == 1 and sw == 2:
                        src_name = _safe_str(sv)
                    elif sf == 2 and sw == 2 and len(sv) > 10:
                        ep = pb_decode(sv)
                        ep_idx = next((x for ef, ew, x in ep if ef == 1 and ew == 0), None)
                        ep_url = next((x for ef, ew, x in ep if ef == 3 and ew == 2), b"")
                        ep_name = next((x for ef, ew, x in ep if ef == 4 and ew == 2), None)
                        if ep_url:
                            url = _safe_str(ep_url)
                            nm = _safe_str(ep_name) if ep_name else (f"第{ep_idx}集" if ep_idx is not None else "")
                            eps.append((nm, url))
                if eps:
                    sources.append((src_name, eps))
        vod["vod_actor"] = "、".join(actors[:12])
        vod["vod_director"] = "、".join(directors)
        vod["type_name"] = "/".join([g for g in genres if g][:4])
        \
\
\
\
        flags = []
        seen = set()
        for src_name, eps in sources:
            keep = []
            unknown_cipher = None
            for nm, url in eps:
                if url.startswith("http"):
                    keep.append((nm, url))                 
                elif _cipher_prefix(url):
                    keep.append((nm, url))                     
                else:
                    unknown_cipher = url                        
            if not keep and unknown_cipher:
                \
                if _unknown_line_alive(src_name, unknown_cipher):
                    keep = eps
            if not keep:
                continue
            fname = LINE_NAMES.get(src_name, src_name)
            if fname in seen: fname += "2"
            seen.add(fname)
            pairs = [f"{nm}${u}" for nm, u in keep]
            flags.append((fname, "#".join(pairs)))
        # 只留咖啡4K：优先「咖啡4K超清/咖啡4K/玫瑰4K」，没有就走第一条 4K
        _kf = [x for x in flags if x[0] in ('咖啡4K超清', '咖啡4K', '玫瑰4K')]
        if not _kf:
            _kf = [x for x in flags if '4K' in x[0]][:1]
        if not _kf:
            _kf = flags[:1]
        flags = [('咖啡4K', u) for _, u in _kf]
        if not flags:
            return {"list": [vod]}
        vod["vod_play_from"] = "$$$".join(f for f, _ in flags)
        vod["vod_play_url"] = "$$$".join(u for _, u in flags)
        return {"list": [vod]}
    def searchContent(self, key, quick=None, pg=None):
        """TVBox 兼容签名: 1参/2参/3参调用全支持 (部分内核传 pg 翻页参数)"""
        c = _get(None)
        if not key or not str(key).strip():
            return {}
        key = str(key).strip()
        try:
            page = int(pg) if pg else 1
        except (ValueError, TypeError):
            page = 1
        ckey = f"{key}|{page}"
        cached = _search_cache.get(ckey)
        if cached and time.time() - cached[0] < 600:
            return cached[1]
        sort = pb_var(1, 1)
        body = pb_str(1, key) + pb_var(2, page) + pb_bytes(5, sort)
        r = c.api(3, 61, body)
        payload = (r or {}).get("payload") or b""
        if len(payload) < 200:
            time.sleep(5.5)
            r = c.api(3, 61, body)
            payload = (r or {}).get("payload") or b""
        if len(payload) < 200:
            return {}
        lst = _vod_list_from_payload(payload)
        items = [self._item_to_home(d) for d in lst if d.get("name")]
        \
        per = pagecount = total = 0
        try:
            for f, w, v in pb_decode(payload):
                if f == 2 and w == 2:
                    meta = {sf: sv for sf, sw, sv in pb_decode(v) if sw == 0}
                    per = int(meta.get(2) or 0)
                    pagecount = int(meta.get(3) or 0)
                    total = int(meta.get(4) or 0)
                    break
        except Exception:
            pass
        if pagecount > 0:
            hasmore = 1 if page < pagecount else 0
        else:
            pagecount = page + 1 if len(items) >= 20 else page
            hasmore = 1 if len(items) >= 20 else 0
        result = {"list": items, "page": page,\
                  "pagecount": pagecount,\
                  "limit": per or max(len(items), 20), "total": total or len(items),\
                  "hasmore": hasmore}
        if items:
            if len(_search_cache) > 50:
                _search_cache.clear()
            _search_cache[ckey] = (time.time(), result)
        return result
    def searchContentPage(self, key, quick=None, pg=None):
        """部分 TVBox 内核用 searchContentPage 做分页搜索"""
        return self.searchContent(key, quick, pg)
    def playerContent(self, flag, id, vipFlags=None):
        """id 三种形态:
        1. http://...m3u8 / m.php — 明文直链, 直接播
        2. http://v.qq.com 等 — 官网页, 交给 TVBox 网页嗅探
        3. 密文 (xfy-/CO4K_/NBY-/qsvip-/qingshan-/JP-/rose_/JD-) — 调解析接口换直链
        4. 未知密文 (iyf4k- 等) — 服务器代理解析(m=69)兜底
        """
        if not id:
            return {"parse": 0, "url": "", "header": {"User-Agent": _gl2_UA}}
        if id.startswith("http"):
            is_stream = (".m3u8" in id) or ("m.php" in id)
            return {"parse": 0 if is_stream else 1,\
                    "url": id, "header": {"User-Agent": _gl2_UA}}
        cid = id
        \
        if cid.startswith(("CO4K_", "rose_")) and "+" in cid and "%2B" not in cid:
            cid = cid.replace(" ", "+")
            cid = urllib.parse.quote(cid, safe=":,_-")
        api_name = (FLAG_API.get(flag)\
                    or CIPHER_API.get(_cipher_prefix(cid)))
        c = _get(None)
        tmpl = (c.parse_apis.get(api_name) if c else None) or API_FALLBACK.get(api_name)
        if not tmpl:
            \
            try:
                u = _server_parse(cid)
                if u and _quick_playable(u):
                    return {"parse": 0, "url": u, "header": {"User-Agent": _gl2_UA}}
            except Exception:
                pass
            return {"parse": 0, "url": "", "header": {"User-Agent": _gl2_UA}}
        for _attempt in range(2):
            try:
                api_url = tmpl + urllib.parse.quote(cid, safe="")
                req = urllib.request.Request(api_url)
                req.add_header("User-Agent", _gl2_UA)
                with urllib.request.urlopen(req, timeout=20) as r:
                    txt = r.read(4096).decode("utf-8", errors="replace")
                got = ""
                try:
                    j = json.loads(txt)
                    got = (j.get("url") or "").strip()
                except Exception:
                    m = re.search(r'"url"\s*:\s*"([^"]+)"', txt)
                    got = m.group(1) if m else ""
                if got:
                    got = got.replace("\\/", "/")
                    \
                    return {"parse": 0, "url": got,\
                            "header": {"User-Agent": _gl2_UA}}
            except Exception:
                pass
            time.sleep(0.6)
        return {"parse": 0, "url": "", "header": {"User-Agent": _gl2_UA}}
    def localProxy(self, param):
        return {"list": [], "parse": 0, "url": ""}
    def liveContent(self, url):
        return {"list": []}
class GuluSpiderV2(GuluSpiderV2Base):
    def _ensure_boot(self):
        try:
            _get(None)
        except Exception:
            pass
    def searchContent(self, key, quick=None, pg=None):
        r = GuluSpiderV2Base.searchContent(self, key, quick, pg) or {}
        for c in r.get('list') or []:
            if isinstance(c, dict) and 'vod_remarks' not in c and 'vod_remark' in c:
                c['vod_remarks'] = c['vod_remark']
        return r
    def playerContent(self, flag, id, vipFlags=None):
        if isinstance(id, (list, tuple)):
            id = id[0] if id else ''
        f = flag
        _glp_pre = globals().get('GL_LABEL_PREFIX') or 'glv2·'
        if isinstance(f, str) and f.startswith(_glp_pre):
            f = f[len(_glp_pre):]
        return GuluSpiderV2Base.playerContent(self, f, id, vipFlags)
GG_ID_PREFIX = 'gg@'                                    


Spider = GuluSpiderV2
