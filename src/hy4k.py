# -*- coding: utf-8 -*-
"""华谊影视（HyProto）最小客户端。
app 专用 protobuf 接口：握手（RSA 换公钥）+ AES 加密 publicParams/protobuf body。
供详情页「华谊·蓝光4K」线路借用：search -> detail -> play。
"""
import base64
import hashlib
import json
import random
import re
import string
import time
import urllib.request
from urllib.parse import quote

UA = "okhttp/3.12.1"
AGG_UA = UA
HOSTS = ["http://43.240.158.154:18004", "http://43.240.158.156:8002"]
HY_PUB1 = "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCr8SzZhjYy+rsya1K09t8d2K50pWFoBkgUqMpKOiW+3IEVKd4eTdvg9RSOjQ82kypL6R9BnsmrS1V8s4PVDwjQbUtYhTPPC9Hz16qY7rpD6m0d2vr09/UpWQ5uOy9PR0QTrsioveZ+DIe9jc3C+zBCu/kZSY/R8stwJoiitki3gwIDAQAB"
HY_NATIVE_K = b"ed5fdsgucxumegqa"
HY_SAFE = b"OC1A06E197EF10CF3F6058CA7A803B5E"
HY_PW_SAFE = b"11GK2we32144LO&hilUITB)FMd1khdaF"
HY_CERT_MD5 = "089C68CF7E7F6A5A29790CC656EB7126"
HY_CERT_SHA1 = "7E1141ECF197A3A7FD9A41900F8C638A12BA102F"
HY_PKG = "com.lxf.sncgtzxyx"
HY_VC = "6001"

_HOST_STATE = {"cur": 0, "down": {}}


def _http_bytes(url, data=None, headers=None, timeout=15):
    head = {"User-Agent": UA}
    head.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=head,
                                 method="POST" if data is not None else "GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as resp:
        return resp.read()


def _rank(name):
    low = str(name or "").lower()
    if "4k" in low or "2160" in low or "杜比" in low:
        return 10
    if "蓝光" in low:
        return 20
    if "超清" in low or "hdr" in low:
        return 30
    return 50

_SBOX = (
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
)


def _mul(a, b):
    """GF(2^8) 乘法（不可约多项式 0x11B）。"""
    out = 0
    a &= 0xFF
    b &= 0xFF
    while b:
        if b & 1:
            out ^= a
        a = _aes_xtime(a)
        b >>= 1
    return out & 0xFF


def _add_key(state, words, rnd):
    """AddRoundKey：state 是列主序 16 字节。"""
    base = 4 * rnd
    for i in range(16):
        col, row = i // 4, i % 4
        state[i] ^= words[base + col][row]


def _aes_xtime(a):
    a <<= 1
    return (a ^ 0x11B) & 0xFF if a & 0x100 else a & 0xFF


def _aes_words(key):
    nk = len(key) // 4
    nr = nk + 6
    words = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (nr + 1)):
        temp = list(words[i - 1])
        if i % nk == 0:
            temp = temp[1:] + temp[:1]
            temp = [_SBOX[b] for b in temp]
            temp[0] ^= rcon
            rcon = _aes_xtime(rcon)
        elif nk > 6 and i % nk == 4:
            temp = [_SBOX[b] for b in temp]
        words.append([words[i - nk][j] ^ temp[j] for j in range(4)])
    return words, nr


def _aes_shift(state):
    origin = list(state)
    for row in range(1, 4):
        for column in range(4):
            state[row + 4 * column] = origin[row + 4 * ((column + row) % 4)]


def _aes_mix(state):
    for column in range(4):
        a0, a1, a2, a3 = state[4 * column:4 * column + 4]
        state[4 * column] = _mul(a0, 2) ^ _mul(a1, 3) ^ a2 ^ a3
        state[4 * column + 1] = a0 ^ _mul(a1, 2) ^ _mul(a2, 3) ^ a3
        state[4 * column + 2] = a0 ^ a1 ^ _mul(a2, 2) ^ _mul(a3, 3)
        state[4 * column + 3] = _mul(a0, 3) ^ a1 ^ a2 ^ _mul(a3, 2)


def _aes_encrypt_block(block, words, rounds):
    state = list(block)
    _add_key(state, words, 0)
    for round_index in range(1, rounds):
        for index in range(16):
            state[index] = _SBOX[state[index]]
        _aes_shift(state)
        _aes_mix(state)
        _add_key(state, words, round_index)
    for index in range(16):
        state[index] = _SBOX[state[index]]
    _aes_shift(state)
    _add_key(state, words, rounds)
    return state


def _pure_ecb_encrypt(key, data):
    words, rounds = _aes_words(key)
    out = bytearray()
    for offset in range(0, len(data), 16):
        out.extend(_aes_encrypt_block(list(data[offset:offset + 16]), words, rounds))
    return bytes(out)


def _pure_cbc_encrypt(key, iv, data):
    words, rounds = _aes_words(key)
    out = bytearray()
    prev = list(iv)
    for offset in range(0, len(data), 16):
        block = [data[offset + i] ^ prev[i] for i in range(16)]
        cipher = _aes_encrypt_block(block, words, rounds)
        out.extend(cipher)
        prev = cipher
    return bytes(out)


def _pad(data):
    n = 16 - len(data) % 16
    return data + bytes([n]) * n


def _aes_ecb_encrypt(key, data):
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_ECB).encrypt(data)
    except Exception:
        pass
    return _pure_ecb_encrypt(key, data)


def _aes_cbc_encrypt(key, iv, data):
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_CBC, iv).encrypt(data)
    except Exception:
        pass
    return _pure_cbc_encrypt(key, iv, data)


# ---------------- RSA（PKCS#1 v1.5，华谊握手用） ----------------
def _asn1_item(data, pos=0):
    tag = data[pos]
    length = data[pos + 1]
    pos += 2
    if length & 0x80:
        n = length & 0x7F
        length = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    return tag, data[pos:pos + length], pos + length


def _rsa_public_key(pub_b64):
    """兼容 SPKI（X.509）与 PKCS#1 RSAPublicKey 两种 DER。"""
    try:
        der = base64.b64decode(pub_b64)
    except Exception:
        der = _agg_b64_url(pub_b64)
    tag, body, _ = _asn1_item(der, 0)
    pos = 0
    tag, first, pos = _asn1_item(body, pos)
    if tag == 0x02:
        tag, exp, _ = _asn1_item(body, pos)
        return int.from_bytes(first, "big"), int.from_bytes(exp, "big")
    tag, bitstr, _ = _asn1_item(body, pos)
    tag, keyseq, _ = _asn1_item(bitstr[1:], 0)
    pos = 0
    tag, mod, pos = _asn1_item(keyseq, pos)
    tag, exp, pos = _asn1_item(keyseq, pos)
    return int.from_bytes(mod, "big"), int.from_bytes(exp, "big")


def _rsa_encrypt(pub_b64, message):
    modulus, exponent = _rsa_public_key(pub_b64)
    size = (modulus.bit_length() + 7) // 8
    msg = message if isinstance(message, bytes) else str(message).encode("utf-8")
    if len(msg) > size - 11:
        raise ValueError("RSA 明文过长")
    padding = bytearray()
    while len(padding) < size - len(msg) - 3:
        padding.append(random.randint(1, 255))
    block = b"\x00\x02" + bytes(padding) + b"\x00" + msg
    return pow(int.from_bytes(block, "big"), exponent, modulus).to_bytes(size, "big")


# ---------------- protobuf ----------------
def _varint_encode(value):
    value = int(value)
    out = b""
    while True:
        piece = value & 0x7F
        value >>= 7
        if value:
            out += bytes([piece | 0x80])
        else:
            return out + bytes([piece])


def _fld(num, wire, payload):
    tag = _varint_encode((num << 3) | wire)
    if wire == 2:
        return tag + _varint_encode(len(payload)) + payload
    return tag + payload


def _pb_fields(buf):
    out = []
    i, n = 0, len(buf)
    while i < n:
        head = buf[i]
        field, wire = head >> 3, head & 7
        i += 1
        if wire == 0:
            value = 0
            shift = 0
            while i < n:
                piece = buf[i]
                i += 1
                value |= (piece & 0x7F) << shift
                shift += 7
                if not piece & 0x80:
                    break
            out.append((field, wire, value))
        elif wire == 2:
            length = 0
            shift = 0
            while i < n:
                piece = buf[i]
                i += 1
                length |= (piece & 0x7F) << shift
                shift += 7
                if not piece & 0x80:
                    break
            out.append((field, wire, buf[i:i + length]))
            i += length
        elif wire == 5:
            out.append((field, wire, buf[i:i + 4]))
            i += 4
        elif wire == 1:
            out.append((field, wire, buf[i:i + 8]))
            i += 8
        else:
            i += 1
    return out


_AGG_CHARS = string.ascii_letters + string.digits


def _agg_rnd(size):
    return "".join(random.sample(list(_AGG_CHARS), int(size) - 1)) + "="


class Hy(object):
    def __init__(self):
        self.udid = hashlib.md5(str(time.time()).encode()).hexdigest()[:16].upper()
        self.token = ""
        self.rsa2 = ""
        blob = _pad((HY_CERT_MD5 + "######" + HY_CERT_SHA1 + "~~~~~~" + HY_PKG + ">>>+++" + HY_VC).encode())
        text = base64.b64encode(_aes_ecb_encrypt(HY_PW_SAFE, blob)).decode()
        text = base64.b64encode(text.encode()).decode()
        self.safecode = (text[:16] + text[-16:]).upper().encode()

    def _call(self, path, body=None, headers=None, timeout=20):
        last = None
        order = [i for i in range(len(HOSTS)) if _HOST_STATE["down"].get(i, 0) < time.time()]
        cur = _HOST_STATE["cur"]
        if cur in order:
            order.remove(cur)
            order.insert(0, cur)
        order += [i for i in range(len(HOSTS)) if i not in order and i != cur]
        for i in order:
            try:
                raw = _http_bytes(HOSTS[i] + path, body, headers, timeout)
                _HOST_STATE["cur"] = i
                _HOST_STATE["down"].pop(i, None)
                return raw
            except Exception as exc:
                last = exc
                if "503" in str(exc) or "timed out" in str(exc) or "Connect" in str(exc):
                    _HOST_STATE["down"][i] = time.time() + 600
                continue
        raise last or RuntimeError("华谊不可达")

    def lines(self, vid):
        """按播放来源分组：[(来源名, [(集名, path, src)])]，4K/蓝光排前面。"""
        name, eps = self.detail(vid)
        groups = {}
        for ep in eps:
            key = ep.get("src_name") or ep.get("src") or "正片"
            groups.setdefault(key, []).append(ep)
        out = []
        for key, items in groups.items():
            out.append((key, [(it.get("name") or "正片", it.get("path") or "", it.get("src") or "") for it in items]))
        out.sort(key=lambda kv: _rank(kv[0]))
        return out

    def login(self):
        body = json.dumps({"username": "tv_%s" % self.udid[:10].lower(),
                           "password": hashlib.md5(("tv" + self.udid).encode()).hexdigest(),
                           "udid": self.udid}).encode()
        headers = {"User-Agent": AGG_UA, "Content-Type": "application/json"}
        try:
            self._call("/api/ex/v3/user/register", body, headers)
        except Exception:
            pass
        data = json.loads(self._call("/api/ex/v3/user/login", body, headers).decode("utf-8", "replace"))
        payload = data.get("data") or {}
        self.token = payload.get("token") or (payload.get("user") or {}).get("token") or ""

    def zone(self):
        stamp = int(time.time() * 1000)
        nonce = _agg_rnd(16)
        sign = base64.b64encode(_rsa_encrypt(HY_PUB1, str(stamp) + nonce)).decode()
        body = (_fld(1, 0, _varint_encode(stamp)) + _fld(2, 2, sign.encode()) +
                _fld(3, 2, nonce.encode()) + _fld(4, 2, nonce.encode()) + _fld(5, 2, nonce.encode()))
        params = {"plat": "android", "vOs": "16", "_vOsCode": "36", "vApp": "6001",
                  "vName": "6.0.0.1", "pkg": HY_PKG,
                  "appName": "%E5%8D%8E%E8%B0%8A%E5%BD%B1%E8%A7%86", "udid": self.udid,
                  "uuid": self.udid, "chid": "10000", "androidID": self.udid, "net": "1",
                  "young": 0, "tenantId": "", "v": 1, "device": 0, "lang": "zh",
                  "country": "CN", "cpu": "arm64-v8a"}
        raw = self._call("/api/v5/find/app/zone", body,
                         {"User-Agent": AGG_UA, "Content-Type": "application/x-protobuf",
                          "Accept": "application/x-protobuf", "Cache-Control": "no-cache",
                          "publicParams": json.dumps(params, separators=(",", ":"))})
        inner = [value for field, wire, value in _pb_fields(raw) if field == 3 and wire == 2]
        if not inner:
            raise RuntimeError("华谊握手失败")
        parts = {field: value for field, wire, value in _pb_fields(inner[0]) if wire == 2}
        self.rsa2 = (parts[2] + parts[3] + parts[4] + parts[5]).decode()

    def ensure(self):
        if not self.rsa2:
            self.login()
            self.zone()

    def headers(self):
        stamp = int(time.time() * 1000)
        nonce = _agg_rnd(16)
        sign = base64.b64encode(_rsa_encrypt(self.rsa2, str(stamp) + nonce + HY_VC)).decode()
        wrap = base64.b64encode(_aes_ecb_encrypt(HY_SAFE, _pad((str(stamp) + nonce).encode()))).decode()
        blob = {"country": "CN", "vName": "6.0.0.1", "cpuId": "", "young": 0,
                "facturer": "OnePlus", "pkg": HY_PKG, "uuid": self.udid,
                "resolution": "1080x2256", "mac": "02%3A00%3A00%3A00%3A00%3A00",
                "sig": sign, "abid": "3884", "model": "PJX110", "plat": "android",
                "udid": self.udid, "dpi": "480", "net": "1", "lang": "zh",
                "random_str": nonce, "brand": "OnePlus", "timestamp": stamp, "density": "3.0",
                "appName": "%E5%8D%8E%E8%B0%8A%E5%BD%B1%E8%A7%86", "cpu": "arm64-v8a",
                "chid": "10000", "carrier": "%E8%81%94%E9%80%9A", "sig2": wrap[:8],
                "v": 1, "sig3": wrap[8:], "tenantId": "", "_vOsCode": "36", "vOs": "16",
                "vApp": HY_VC, "device": 0, "androidID": self.udid}
        data = json.dumps(blob, separators=(",", ":"), ensure_ascii=False).encode()
        params_data = _aes_cbc_encrypt(HY_NATIVE_K, HY_NATIVE_K, _pad(data)).hex()
        headers = {"User-Agent": AGG_UA, "Accept": "application/json",
                   "Cache-Control": "no-cache",
                   "publicParams": json.dumps({"paramsData": params_data}, separators=(",", ":"))}
        if self.token:
            headers["token"] = self.token
        return headers

    def secure(self, query):
        stamp = int(time.time() * 1000)
        prefix = _agg_rnd(8)
        cipher = base64.b64encode(
            _aes_ecb_encrypt(self.safecode, _pad((query + str(stamp)).encode()))).decode()
        return (_fld(1, 2, (prefix + cipher[:12]).encode()) + _fld(2, 2, cipher[12:].encode()) +
                _fld(3, 2, _agg_rnd(20).encode()) + _fld(4, 0, _varint_encode(stamp)) +
                _fld(5, 2, prefix.encode()))

    def proto(self, path, query):
        self.ensure()
        headers = self.headers()
        headers["Content-Type"] = "application/x-protobuf"
        headers["Accept"] = "application/x-protobuf"
        return _pb_fields(self._call(path, self.secure(query), headers))

    def search(self, keyword):
        top = self.proto("/api/proto/v5/drama/search", "page=1&pagesize=24&searchKeys=" + str(keyword))
        codes = [value for field, wire, value in top if field == 1 and wire == 0]
        if (codes[0] if codes else 0) != 200:
            return []
        data = [value for field, wire, value in top if field == 3 and wire == 2]
        if not data:
            return []
        hits = []
        for field, wire, value in _pb_fields(data[0]):
            if field != 1 or wire != 2:
                continue
            vid = name = ""
            for sub_field, sub_wire, sub_value in _pb_fields(value):
                if sub_field == 3 and sub_wire == 0:
                    vid = str(sub_value)
                elif sub_field == 5 and sub_wire == 2:
                    name = sub_value.decode("utf-8", "replace")
            if vid and name:
                hits.append((vid, name))
        return hits

    def detail(self, vid):
        top = self.proto("/api/proto/v5/drama/getDetail", "id=" + str(vid))
        data = [value for field, wire, value in top if field == 3 and wire == 2]
        if not data:
            return "", []
        blob = data[0]
        name = ""
        for field, wire, value in _pb_fields(blob):
            if field == 9 and wire == 2 and not name:
                name = value.decode("utf-8", "replace")
        eps = []
        pos, total = 0, len(blob)
        while True:
            start = blob.find(b"\xea\x01", pos)
            if start < 0:
                break
            cursor = start + 2
            length = 0
            shift = 0
            while cursor < total and blob[cursor] & 0x80:
                length |= (blob[cursor] & 0x7F) << shift
                shift += 7
                cursor += 1
            if cursor >= total:
                break
            length |= (blob[cursor] & 0x7F) << shift
            cursor += 1
            if length <= 0 or cursor + length > total:
                pos = start + 1
                continue
            entry = blob[cursor:cursor + length]
            pos = cursor + length
            title = path = src = src_name = ""
            for field, wire, value in _pb_fields(entry):
                if wire != 2:
                    continue
                if field in (2, 3):
                    title = value.decode("utf-8", "replace")
                elif field == 4:
                    path = value.decode("utf-8", "replace")
                elif field == 9:
                    src = value.decode("utf-8", "replace")
                elif field == 10:
                    src_name = value.decode("utf-8", "replace")
            if path:
                eps.append({"name": title, "path": path, "src": src, "src_name": src_name})
        return name, eps

    def play(self, source, path):
        """签名会过期：一次拉不到就重置会话再试一轮。"""
        try:
            return self._play_once(source, path)
        except Exception:
            self.token = ""
            self.rsa2 = ""
            return self._play_once(source, path)

    def play_ok(self, source, path):
        """拿到直链后当场试流：m3u8 连第一个分片一起验，拉不动就当这条线不可用。"""
        try:
            url = str(self.play(source, path) or "")
        except Exception:
            return ""
        if not url.startswith("http") or "***" in url:
            return ""
        return url if self.probe(url) else ""

    def _fetch(self, url, ranged=True, timeout=10):
        head = {"User-Agent": UA, "Accept": "*/*", "Connection": "close"}
        if ranged:
            head["Range"] = "bytes=0-2047"
        req = urllib.request.Request(url, headers=head)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            return resp.read(65536 if not ranged else 2048)

    def _abs(self, base, uri):
        uri = str(uri or "").strip()
        if uri.startswith("http"):
            return uri
        root = base.split("?")[0]
        if uri.startswith("/"):
            parts = root.split("/")
            return "/".join(parts[:3]) + uri
        return root.rsplit("/", 1)[0] + "/" + uri

    def probe(self, url):
        """真试流：直链看首字节；m3u8 看清单 + 首/中/尾分片 + 加密 key 是否可取。"""
        if not str(url or "").startswith("http"):
            return False
        try:
            head = self._fetch(url, ranged=True)
        except Exception:
            return False
        if not head:
            return False
        low = head[:400].lstrip()
        if low.startswith(b"#EXTM3U"):
            try:
                text = self._fetch(url, ranged=False).decode("utf-8", "replace")
            except Exception:
                return False
            keys, segs = [], []
            for line in text.split("\n"):
                line = line.strip()
                if not line:
                    continue
                if line.startswith("#EXT-X-KEY"):
                    m = re.search(r'URI="([^"]+)"', line)
                    if m:
                        keys.append(self._abs(url, m.group(1)))
                    elif "NONE" not in line.upper():
                        return False
                elif not line.startswith("#"):
                    segs.append(self._abs(url, line))
            if not segs:
                return False
            if len(segs) < 2:
                return False
            for key in keys[:1]:
                try:
                    blob = self._fetch(key, ranged=False, timeout=8)
                except Exception:
                    return False
                if len(blob) < 8:
                    return False
            picks = [segs[0], segs[len(segs) // 2], segs[-1]]
            for seg in picks:
                try:
                    if len(self._fetch(seg, ranged=True, timeout=8)) < 64:
                        return False
                except Exception:
                    return False
            return True
        if low.startswith(b"<") or low.startswith(b"{"):
            return False
        return len(head) >= 32

    def _play_once(self, source, path):
        top = self.proto("/api/proto/v5/videoUsableUrl",
                         "vodPlayFrom=%s&playUrl=%s" % (quote(source, safe=""), quote(path, safe="")))
        codes = [value for field, wire, value in top if field == 1 and wire == 0]
        if (codes[0] if codes else 0) != 200:
            raise RuntimeError("华谊未返回播放地址")
        data = [value for field, wire, value in top if field == 3 and wire == 2]
        if data:
            match = re.search(rb"https?://[\x21-\x7e]+", data[0])
            if match:
                return match.group(0).decode("utf-8", "replace")
        raise RuntimeError("华谊播放地址为空")
