# -*- coding: utf-8 -*-
import base64, hashlib, json, os, re, threading, time, random, urllib.request, zlib
from urllib.parse import urlencode, quote

try:
    from Crypto.Cipher import AES as _GH_AES
except Exception:
    _GH_AES = None

# 共和动漫搜索（嵌进豆瓣搜索：只加搜索、详情、播放三处，不动豆瓣原有线路）
# 接口：http://bkbfdm.cenmo.fun（HTTPS 会 503，必须走 HTTP）
# ============================================================================
GH_HOST = "http://bkbfdm.cenmo.fun"
GH_PLAY_HOST = "http://jxbfdm.cenmo.fun"
GH_APP_ID = "4150439554430627"
GH_X_VERSION = "2024-09-24"
GH_AUTH_KEY = "ziISjqkXPsGUMRNGyWigxDGtJbfTdcGv"
GH_AUTH_IV = "WonrnVkxeIxDcFbv"
GH_MD5_KEY = "UY9kxQEtk8Dn08Kr"
GH_MD5_IV = "J5jQnzGVRfCe4CUk"
GH_PLAY_AUTH_KEY = "EV330AVbUcpZz5csLp6k8g4XYAqlbWG"
GH_PLAY_HEADER_KEY = "T8qW2mN6rY4pLc9V"
GH_PLAY_EXTRA_KEY = "C6rX9mQ2tV7pLs4N"
GH_PLAY_CHECK_KEY = "522828731F1A016B"
GH_PLAY_PROBE_KEY = "522828731F1A016B"
GH_PLAY_EXPIRE = 600
GH_UA = "Mozilla/5.0 (Linux; Android 11) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
GH_RSA_N = 23946753643437448996239823079969962944683996343309754151031598024028071884582070922167274523288816507155697876106753330517537469299247060316572098110251505230839642583608034451723983404983162880997911062605335008489522843673495320704289842688269691872439630786262021283379251467376680768247147703137642211573867021069692010451930701239927939984808713325181463940245689161876022507371372197144447121461614205340636499035121331005293806122747516682822560479551102413146820511650377066453956547641984506110102230164302842790073142505167663391732514810976183581811882575525160960155069812595619444819771013889788854040861
GH_RSA_D = 2234012111875376705723641276087345368933548280253838852547525677386936104831389621406697231112010377721744004371831024654534447522706204537521122539116494544781628313108313206857812144865756105015811346823458782701450213867277269188184202789204279965639194693489265577102716686322856191419550193890222995888745534830517935243287912812370674752317461908971028126474909813456167912880515956561543352309076004090053778499458243490091574892210160321852468705333829388604736979368363080648275356771074225774747675890997773882200127065838815470362846759978034199728427869061185087691563416409829670545155074647865527681657
GH_RSA_BYTES = 256

try:
    from Crypto.Cipher import AES as _GH_AES
except Exception:
    _GH_AES = None


def _gh_b64e(obj):
    return base64.urlsafe_b64encode(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")


def _gh_b64d(txt):
    txt = str(txt or "")
    txt += "=" * (-len(txt) % 4)
    return json.loads(base64.urlsafe_b64decode(txt.encode("ascii")).decode("utf-8"))


def _gh_md5(s):
    return hashlib.md5(str(s).encode("utf-8")).hexdigest()


def _aes_cbc_encrypt(key, iv, data):
    from Crypto.Cipher import AES
    return AES.new(key, AES.MODE_CBC, iv).encrypt(data)


def _aes_cbc_decrypt(key, iv, data):
    from Crypto.Cipher import AES
    return AES.new(key, AES.MODE_CBC, iv).decrypt(data)



_SW_T = [0]
_SW_ON = [True]
_SW_URL = "https://ghfast.top/https://raw.githubusercontent.com/gaijinxiang/wmz-five-src/main/src/switch.json"


def _sources_on():
    """总闸：switch.json 里 sources=0 时，整站直接返回空（所有页面打不开）"""
    try:
        if time.time() - _SW_T[0] > 60:
            _SW_T[0] = time.time()
            req = urllib.request.Request(_SW_URL + "?t=%d" % int(time.time()),
                                         headers={"User-Agent": "okhttp/3.12.0"})
            with urllib.request.urlopen(req, timeout=4) as r:
                obj = json.loads(r.read().decode("utf-8", "ignore"))
            if isinstance(obj, dict) and "sources" in obj:
                _SW_ON[0] = int(obj.get("sources")) != 0
    except Exception:
        pass
    return _SW_ON[0]

def _gh_pad(data):
    n = 16 - len(data) % 16
    return data + bytes([n]) * n


def _gh_aes_enc(raw, key, iv):
    # 复用豆瓣已有的 AES（有 Crypto 用 Crypto，没有就走纯 Python，256 位也支持）
    return _aes_cbc_encrypt(key, iv, _gh_pad(raw))


def _gh_aes_dec(raw, key, iv):
    plain = _aes_cbc_decrypt(key, iv, raw)
    n = plain[-1] if plain else 0
    if 1 <= n <= 16 and plain[-n:] == bytes([n]) * n:
        plain = plain[:-n]
    return plain


def _gh_rsa_dec(cipher_bytes):
    c = int.from_bytes(cipher_bytes, "big")
    m = pow(c, GH_RSA_D, GH_RSA_N)
    raw = m.to_bytes(GH_RSA_BYTES, "big")
    idx = raw.find(b"\x00", 2)
    if idx < 0:
        idx = 2
    return raw[idx + 1:]


def _gh_auth_header(ts):
    plain = "0.1.0-%s-3-1.0.0-win32" % ts
    inner = base64.b64encode(plain.encode()).decode()
    ct = _gh_aes_enc(inner.encode(), GH_AUTH_KEY.encode(), GH_AUTH_IV.encode())
    return base64.b64encode(ct).decode()


def _gh_http(url, headers=None, timeout=15):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def _gh_api(path, params=None):
    ts = str(int(time.time() * 1000))
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "x-version": GH_X_VERSION,
        "appid": GH_APP_ID,
        "system": "3",
        "requrl": GH_HOST,
        "ts": ts,
        "authentication": _gh_auth_header(ts),
        "User-Agent": GH_UA,
    }
    qs = urlencode(params or {})
    url = GH_HOST + path + (("?" + qs) if qs else "")
    try:
        text = _gh_http(url, headers)
    except Exception:
        return {}
    text = (text or "").strip()
    if not text:
        return {}
    if text[0] == "{":
        try:
            obj = json.loads(text)
        except Exception:
            return {}
    elif "." in text:
        p = text.index(".")
        try:
            aes_key = _gh_rsa_dec(base64.b64decode(text[:p]))
            body = base64.b64decode(text[p + 1:])
            plain = _gh_aes_dec(body, aes_key, aes_key[::-1])
            obj = json.loads(plain.decode("utf-8", "ignore").strip())
        except Exception:
            return {}
    else:
        return {}
    if isinstance(obj, dict) and obj.get("code") == 20000:
        return obj.get("data", obj)
    return obj if isinstance(obj, (dict, list)) else {}


def _gh_clean(s):
    return re.sub(r"[$#]", " ", str(s or "")).strip()


def _gh_search(key, page=1):
    key = str(key or "").strip()
    if not key:
        return []
    data = _gh_api("/pc/video/search", {"key": key, "page": str(page), "limit": "24"})
    items = data.get("items") if isinstance(data, dict) else []
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        vid = str(it.get("id", "") or "").strip()
        name = _gh_clean(it.get("name"))
        if not vid or not name:
            continue
        _k = re.sub(r"[\s·:：\-—_、,，.。!！?？《》<>\[\]()（）]+", "", str(key)).lower()
        _n = re.sub(r"[\s·:：\-—_、,，.。!！?？《》<>\[\]()（）]+", "", name).lower()
        if _k and _n and not (_k in _n or _n in _k):
            continue
        out.append({
            "vod_id": "gh:" + vid,
            "vod_name": name,
            "vod_pic": it.get("pic") or "",
            "vod_remarks": ("共和动漫 · " + _gh_clean(it.get("continu"))) if _gh_clean(it.get("continu")) else "共和动漫",
            "vod_year": str(it.get("year") or ""),
            "type_name": "动漫",
        })
    return out


def _gh_card(it):
    vid = str(it.get("id", "") or "").strip()
    name = _gh_clean(it.get("name"))
    if not vid or not name:
        return None
    return {
        "vod_id": "gh:" + vid,
        "vod_name": name,
        "vod_pic": it.get("pic") or "",
        "vod_remarks": ("共和动漫 · " + _gh_clean(it.get("continu"))) if _gh_clean(it.get("continu")) else "共和动漫",
        "vod_year": str(it.get("year") or ""),
        "type_name": "动漫",
    }


def _gh_list(page=1, limit=24):
    """/pc/video/list：全站 7000+ 部，limit 上限 24，按页翻"""
    try:
        page = max(1, int(page or 1))
    except Exception:
        page = 1
    data = _gh_api("/pc/video/list", {"page": str(page), "limit": str(limit)})
    items = data.get("items") if isinstance(data, dict) else []
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        c = _gh_card(it)
        if c:
            out.append(c)
    total = 0
    try:
        total = int(data.get("total") or 0)
    except Exception:
        total = 0
    return out, total


def _gh_detail(vid):
    vid = str(vid or "").strip()
    if not vid:
        return {}
    data = _gh_api("/pc/video/detail", {"id": vid})
    if not isinstance(data, dict) or not data:
        return {}
    vod = {
        "vod_id": "gh:" + vid,
        "vod_name": _gh_clean(data.get("name")),
        "vod_pic": data.get("pic") or "",
        "vod_year": str(data.get("year") or ""),
        "vod_area": str(data.get("area") or ""),
        "vod_actor": _gh_clean(data.get("actor")),
        "vod_director": _gh_clean(data.get("director")),
        "vod_content": _gh_clean(data.get("content")),
        "vod_remarks": _gh_clean(data.get("continu")),
        "type_name": "动漫",
    }
    froms, urls = [], []
    for part in data.get("parts") or []:
        if not isinstance(part, dict):
            continue
        play = part.get("play") or ""
        eps = part.get("part") or []
        if not play or not eps:
            continue
        label = _gh_clean(part.get("play_zh") or play) or "共和动漫"
        items = []
        for ep in eps:
            ep = str(ep).strip()
            if not ep:
                continue
            token = "gh:" + _gh_b64e({"id": vid, "play": play, "part": ep, "name": vod["vod_name"]})
            items.append("%s$%s" % (_gh_clean(ep), token))
        if items:
            froms.append(label)
            urls.append("#".join(items))
    vod["vod_play_from"] = "$$$".join(froms)
    vod["vod_play_url"] = "$$$".join(urls)
    return vod


def _gh_encrypt_md5_id(md5_id):
    prefix = "%04d" % random.randint(0, 9999)
    scrambled = md5_id.lower()[::-1]
    guard = _gh_md5("%s:%s:%s:%s" % (prefix, scrambled, GH_MD5_KEY, GH_MD5_IV))[:2]
    wrapped = scrambled[:16] + guard + scrambled[16:]
    plain = prefix + "-" + wrapped
    ct = _gh_aes_enc(plain.encode(), GH_MD5_KEY.encode(), GH_MD5_IV.encode())
    return base64.b64encode(ct).decode()


def _gh_gen_auth_param(path, expire, key):
    now = int(time.time())
    exp = now + expire
    rnd = "".join(random.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(16))
    sign = _gh_md5("%s-%d-%s-0-%s" % (path, exp, rnd, key))
    return "sign=%d-%s-0-%s" % (exp, rnd, sign)


def _gh_client_header(path, md5_param, auth_param, key, binds=None, expire=None):
    nonce = "".join(random.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(20))
    seed = [path, md5_param, auth_param]
    exp = None
    if expire:
        exp = int(time.time()) + expire
        seed.append(str(exp))
    seed += (binds or [])
    seed.append(nonce)
    seed.append(key)
    h = _gh_md5("|".join(seed))
    if exp:
        return "v1:%d:%s:%s" % (exp, nonce, h)
    return "v1:%s:%s" % (nonce, h)


def _gh_decrypt_url_field(value):
    if not value:
        return ""
    try:
        raw = base64.b64decode(value)
        return _gh_aes_dec(raw, GH_MD5_IV.encode(), GH_MD5_KEY.encode()).decode("utf-8", "ignore")
    except Exception:
        return ""


def _gh_rewrite_url(url):
    url = str(url or "")
    url = url.replace("play.ddmm.hzhcbkj.cn", "m3bkbfdm.hzhcbkj.cn")
    url = url.replace("new.ddmm.hzhcbkj.cn", "m3bkbfdm.hzhcbkj.cn")
    url = url.replace("bdmov.a.yximgs.com", "v4-kling.kechuangai.com")
    if "hwmov6.a.yximgs.com" in url:
        url = url.replace("hwmov6.a.yximgs.com", "v4-kling.kechuangai.com")
    if re.search(r"v[123]-ad\.video\.yximgs\.com", url):
        url = re.sub(r"v[123]-ad\.video\.yximgs\.com",
                     random.choice(["v1-ad.video.yximgs.com", "alimov2.a.yximgs.com",
                                    "v4-kling.kechuangai.com", "h2.static.yximgs.com"]), url)
    if "sns-video-default.xhscdn.com" in url:
        url = url.replace("sns-video-default.xhscdn.com",
                          random.choice(["sns-video-bd.xhscdn.com", "sns-video-hw.xhscdn.com",
                                         "sns-video-hs.xhscdn.com"]))
    return url


def _gh_resolve_wrap(source):
    md5_id = source[4:] if source.startswith("new-") else source
    if not re.match(r"^[a-fA-F0-9]{32}$", md5_id):
        return []
    md5_param = _gh_encrypt_md5_id(md5_id)
    path = "/"
    auth_param = _gh_gen_auth_param(path, GH_PLAY_EXPIRE, GH_PLAY_AUTH_KEY)
    h_auth = _gh_client_header(path, md5_param, auth_param, GH_PLAY_HEADER_KEY, [], GH_PLAY_EXPIRE)
    h_proof = _gh_client_header(path, md5_param, auth_param, GH_PLAY_EXTRA_KEY, [h_auth])
    h_check = _gh_client_header(path, md5_param, auth_param, GH_PLAY_CHECK_KEY, [h_auth, h_proof])
    url = GH_PLAY_HOST + "/?md5=" + quote(md5_param, safe="") + "&" + auth_param
    headers = {
        "Accept": "*/*",
        "Connection": "keep-alive",
        "User-Agent": GH_UA,
        "X-Goepp-Client-Auth": h_auth,
        "X-Goepp-Client-Proof": h_proof,
        "X-Goepp-Client-Probe": GH_PLAY_PROBE_KEY,
        "X-Goepp-Client-Check": h_check,
    }
    try:
        obj = json.loads(_gh_http(url, headers))
    except Exception:
        return []
    if obj.get("code") != 0:
        return []
    got = []
    for item in (obj.get("data") or {}).get("playAddr") or []:
        if not isinstance(item, dict):
            continue
        addr = _gh_decrypt_url_field(item.get("addr", ""))
        domain = _gh_decrypt_url_field(item.get("m3u8FileDomain", ""))
        play_url = (domain or "") + (addr or "")
        if not play_url.startswith("http"):
            continue
        if domain and "anixx.r2" in domain:
            play_url = "https://sns-music.xhscdn.com/104002e031m0qe7o84s0m6saf3o"
        else:
            play_url = _gh_rewrite_url(play_url)
        got.append((_gh_clean(item.get("desc") or item.get("title") or "") or "默认", play_url))
    return got


def _gh_fix_scheme(u):
    """共和的点播 CDN 只吃 http，https 会 503；这里强制降回 http。"""
    u = str(u or "").strip()
    if u.startswith("https://") and ("hzhcbkj.cn" in u or "yximgs.com" in u or "cenmo.fun" in u):
        u = "http://" + u[8:]
    return u


def _gh_part_guesses(part):
    base = str(part or "").strip()
    out = []
    if base:
        out.append(base)
    n = re.search(r'\d+', base)
    if n:
        k = int(n.group())
        for v in ("%d" % k, "%02d" % k, "第%02d集" % k, "第%d集" % k, "第%02d" % k, "第%d" % k):
            if v not in out:
                out.append(v)
    return out[:5]


def _gh_play_once(payload, part):
    data = _gh_api("/pc/video/play", {
        "id": str(payload.get("id", "")),
        "play": str(payload.get("play", "")),
        "part": str(part),
    })
    items = data.get("list") if isinstance(data, dict) else data
    if not isinstance(items, list):
        items = []
    names, urls = [], []
    for it in items:
        if not isinstance(it, dict):
            continue
        name = _gh_clean(it.get("res") or "")
        source = str(it.get("url") or "").strip()
        if not source:
            continue
        if source.startswith("http"):
            names.append(name or "默认")
            urls.append(_gh_fix_scheme(source))
        elif "wrap_md5_id" in str(it.get("parse") or "") or source.startswith("new-"):
            for nm, u in _gh_resolve_wrap(source):
                names.append(_gh_clean((name + " " + nm).strip()) or "默认")
                urls.append(_gh_fix_scheme(u))
    return names, urls


_GH_PX = {"port": 0, "srv": None, "lock": threading.Lock()}


def _gh_px_b64(u):
    return base64.urlsafe_b64encode(str(u).encode("utf-8")).decode("ascii").rstrip("=")


def _gh_px_unb64(t):
    t = str(t or "") + "=" * (-len(t) % 4)
    return base64.urlsafe_b64decode(t.encode("ascii")).decode("utf-8")


def _gh_host_hdr(u):
    """按 CDN 归属给请求头：小红书系要 xhs 的 Referer，共和自家 CDN 要站点 Referer。"""
    h = {"User-Agent": GH_UA, "Accept": "*/*"}
    s = str(u or "")
    if "xhscdn.com" in s or "xiaohongshu" in s or "xhscdn.net" in s:
        h["Referer"] = "https://www.xiaohongshu.com/"
    elif "hzhcbkj.cn" in s or "cenmo.fun" in s or "yximgs.com" in s:
        h["Referer"] = GH_HOST + "/"
    return h


def _gh_px_fetch(u, timeout=12, headers=None):
    h = _gh_host_hdr(u)
    if headers:
        h.update(headers)
    req = urllib.request.Request(u, headers=h)
    # 必须绕开系统代理（壳/软路由常带 http_proxy，会把请求塞进代理回 502），
    # 且部分 CDN 证书链在本机校验不过（真机正常），这里统一不校验证书。
    try:
        import ssl as _ssl
        ctx = _ssl._create_unverified_context()
    except Exception:
        ctx = None
    try:
        op = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ctx) if ctx else urllib.request.HTTPSHandler())
        return op.open(req, timeout=timeout)
    except Exception:
        return urllib.request.urlopen(req, timeout=timeout)


def _gh_px_start():
    """起一个 127.0.0.1 上的小代理：把 http 的 m3u8 和伪装成 .pdf 的分片
    在本地转成干净的 HLS 再喂给播放器（安卓只放行 127.0.0.1 的明文）。"""
    with _GH_PX["lock"]:
        if _GH_PX["srv"] is not None:
            return _GH_PX["port"]
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class _H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, body=b"", ctype="application/octet-stream", extra=None):
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    for k, v in (extra or {}).items():
                        self.send_header(k, v)
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(body)
                except Exception:
                    pass

            def do_HEAD(self):
                self.do_GET()

            def do_GET(self):
                try:
                    path = self.path.split("?")[0]
                    if path.startswith("/p/"):
                        src = _gh_px_unb64(path[3:].replace(".m3u8", ""))
                    elif path.startswith("/s/"):
                        src = _gh_px_unb64(path[3:])
                    else:
                        return self._send(404)
                except Exception:
                    return self._send(400)
                hdr = {}
                _rg = self.headers.get("Range")
                if _rg:
                    hdr["Range"] = _rg
                try:
                    r = _gh_px_fetch(src, timeout=20, headers=hdr)
                except Exception:
                    return self._send(502)
                try:
                    ctype = str(r.headers.get("Content-Type") or "")
                except Exception:
                    ctype = ""
                _is_m3u8 = ("mpegurl" in ctype.lower()) or src.lower().split("?")[0].endswith(".m3u8")
                if not _is_m3u8:
                    # mp4 / ts：原样透传（含 206 Range），播放器拖动才不卡
                    try:
                        code = r.getcode() or 200
                    except Exception:
                        code = 200
                    try:
                        self.send_response(code)
                        for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                            v = r.headers.get(k)
                            if v:
                                self.send_header(k, v)
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.end_headers()
                        if self.command != "HEAD":
                            while True:
                                chunk = r.read(256 * 1024)
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                    except Exception:
                        pass
                    finally:
                        try:
                            r.close()
                        except Exception:
                            pass
                    return
                try:
                    body = r.read()
                except Exception:
                    return self._send(502)
                text = body.decode("utf-8", "ignore")
                out = []
                for ln in text.splitlines():
                    t = ln.strip()
                    if not t:
                        out.append(ln)
                        continue
                    if t.startswith("#"):
                        m = re.search(r'URI="([^"]+)"', t)
                        if m:
                            u = m.group(1)
                            if u.startswith("http"):
                                t = t.replace(u, "/s/" + _gh_px_b64(u))
                        out.append(t)
                        continue
                    if t.startswith("http"):
                        out.append("/s/" + _gh_px_b64(t))
                    else:
                        out.append(t)
                return self._send(200, "\n".join(out).encode("utf-8"),
                                  "application/vnd.apple.mpegurl")

        for port in range(39990, 40090):
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", port), _H)
                srv.daemon_threads = True
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                _GH_PX["srv"] = srv
                _GH_PX["port"] = port
                return port
            except Exception:
                continue
        return 0


def _gh_px_url(u):
    try:
        port = _gh_px_start()
        if not port:
            return ""
        return "http://127.0.0.1:%d/p/%s.m3u8" % (port, _gh_px_b64(u))
    except Exception:
        return ""


def _gh_unused(u, timeout=2.0):
    try:
        r = _gh_px_fetch(u, timeout=timeout)
        try:
            r.read(64)
        except Exception:
            pass
        try:
            r.close()
        except Exception:
            pass
        return True
    except Exception:
        return False


def _gh_alive(u, timeout=2.5):
    try:
        r = _gh_px_fetch(u, timeout=timeout)
        try:
            r.read(64)
        except Exception:
            pass
        try:
            r.close()
        except Exception:
            pass
        return True
    except Exception:
        return False


def _gh_try_head(u, timeout=3.0):
    """直接问一下地址通不通：通了就别绕本地代理（壳里代理最容易出幺蛾子）。"""
    h = _gh_host_hdr(u)
    h["Range"] = "bytes=0-1023"
    try:
        r = _gh_px_fetch(u, timeout=timeout, headers={"Range": "bytes=0-1023"})
        try:
            code = r.getcode() or 200
        except Exception:
            code = 200
        try:
            r.read(64)
        except Exception:
            pass
        try:
            r.close()
        except Exception:
            pass
        return code in (200, 206)
    except Exception:
        return False


def _gh_pack(names, urls):
    """playerContent 的 url 必须给「字符串」。

    优先直链：壳直接拉 CDN，不依赖手机上的 127.0.0.1 代理（那条路最容易挂）。
    直链探不通（403/证书/防盗链）才退回本地代理，代理也不通就还回直链让壳自己试。
    """
    urls = [str(u) for u in urls if str(u).startswith("http")]
    if not urls:
        return {"parse": 0, "jx": 0, "url": "", "msg": "共和这条线路没出流"}
    u = urls[0]
    if _gh_try_head(u):
        return {"parse": 0, "jx": 0, "url": u, "header": _gh_host_hdr(u)}
    px = _gh_px_url(u)
    if px and _gh_alive(px):
        return {"parse": 0, "jx": 0, "url": px, "header": {"User-Agent": GH_UA}}
    return {"parse": 0, "jx": 0, "url": u, "header": _gh_host_hdr(u)}


def _gh_play(value):
    token = str(value or "")
    if token.startswith("gh:"):
        token = token[3:]
    try:
        payload = _gh_b64d(token)
    except Exception:
        return {"parse": 0, "jx": 0, "url": ""}
    first_names, first_urls = _gh_play_once(payload, payload.get("part", ""))
    if first_urls:
        return _gh_pack(first_names, first_urls)
    for part in _gh_part_guesses(payload.get("part", ""))[:2]:
        try:
            nm, us = _gh_play_once(payload, part)
        except Exception:
            nm, us = [], []
        if us:
            return _gh_pack(nm, us)
    return {"parse": 0, "jx": 0, "url": "", "msg": "共和这条线路没出流，换一条试试"}


# ---------------- 弹幕（第三方库，跟源里同一套 dm3 接口） ----------------
_GH_DM_C = {}


def _gh_dm3_base():
    for q in ('/sdcard/py/dm3_base.txt', '/storage/emulated/0/py/dm3_base.txt'):
        try:
            if os.path.exists(q):
                t = open(q, encoding='utf-8', errors='ignore').read().strip()
                if t.startswith('http'):
                    return t.rstrip('/')
        except Exception:
            continue
    return 'https://dm.66608880.xyz/87654321'


def _gh_key(s):
    return re.sub(r'[\s·:：\-—_、,，.。!！?？《》<>\[\]()（）]+', '', str(s or '')).lower()


def _gh_epno(s):
    m = re.search(r'\d+', str(s or ''))
    return int(m.group()) if m else 0


def _gh_dm3_series(name):
    key = _gh_key(name)
    hit = _GH_DM_C.get(key)
    if hit and time.time() - hit.get('ts', 0) < 1800:
        return hit
    base = _gh_dm3_base()
    try:
        req = urllib.request.Request(
            base + '/api/v2/search/episodes?anime=' + quote(str(name)),
            headers={'User-Agent': GH_UA, 'Accept': 'application/json'})
        with urllib.request.urlopen(req, timeout=3) as r:
            js = json.loads(r.read().decode('utf-8', 'ignore'))
    except Exception:
        _GH_DM_C[key] = {'ts': time.time(), 'base': '', 'by': {}}
        return {}
    animes = js.get('animes') or []
    best = None
    for a in animes:
        tn = _gh_key(a.get('animeTitle'))
        sc = 3 if (key and tn == key) else (2 if key and (key in tn or tn in key) else 0)
        if best is None or sc > best[0]:
            best = (sc, a)
    if not best or best[0] <= 0:
        return {}
    by_ep, by_tag = {}, {}
    for e in (best[1].get('episodes') or []):
        eid = e.get('episodeId')
        if not eid:
            continue
        n = _gh_epno(e.get('episodeTitle'))
        by_ep.setdefault(n, eid)
        m = re.search(r'【([^】]+)】', str(e.get('episodeTitle') or ''))
        if m:
            by_tag.setdefault(m.group(1).strip().lower(), {}).setdefault(n, eid)
    d = {'by': by_ep, 'tags': by_tag, 'base': base, 'ts': time.time()}
    _GH_DM_C[key] = d
    return d


def _gh_static_base():
    for q in ('/sdcard/py/dmk_base.txt', '/storage/emulated/0/py/dmk_base.txt'):
        try:
            if os.path.exists(q):
                t = open(q, encoding='utf-8', errors='ignore').read().strip()
                if t.startswith('http'):
                    return t.rstrip('/')
        except Exception:
            continue
    return ('https://gh-proxy.com/https://raw.githubusercontent.com/'
            'gaijinxiang/danmaku-lib/main/dmk')


def _gh_static_ok(u):
    try:
        req = urllib.request.Request(u, headers={'User-Agent': GH_UA}, method='HEAD')
        with urllib.request.urlopen(req, timeout=3) as r:
            n = int(r.headers.get('Content-Length') or 0)
            return r.status != 404 and (n > 1000 or n == 0)
    except Exception:
        return False


def _gh_dm_url(name, ep):
    if not name:
        return ''
    n = max(1, int(ep or 1))
    base_st = _gh_static_base()
    crc = zlib.crc32(str(name).encode('utf-8')) & 0xffffffff
    for tag in ('x', 'youku', 'qq', 'iqiyi', 'imgo'):
        u = '%s/dm3_%s_%08x_%d.xml' % (base_st, tag, crc, n)
        if _gh_static_ok(u):
            return u
    u = '%s/iq_%08x_%d.xml' % (base_st, crc, n)
    if _gh_static_ok(u):
        return u
    d = _gh_dm3_series(name)
    if not d:
        return ''
    eid = d['by'].get(n) or d['by'].get(1)
    if not eid:
        return ''
    return '%s/api/v2/comment/%s?withRelated=true&format=xml' % (d['base'], eid)


_GH_DM_URL_C = {}


def _gh_dm_cached(name, ep):
    """只读缓存：命中就秒回，没命中立刻返回空，让后台线程补齐，绝不拖慢开播。"""
    k = (_gh_key(name), int(ep or 1))
    v = _GH_DM_URL_C.get(k)
    if not v:
        return ''
    if time.time() - v[0] > 1800:
        _GH_DM_URL_C.pop(k, None)
        return ''
    return v[1]


def _gh_dm_warm(name, ep):
    try:
        u = _gh_dm_url(name, ep)
        _GH_DM_URL_C[(_gh_key(name), int(ep or 1))] = (time.time(), u or '')
    except Exception:
        pass


def _gh_dm_push(u):
    """老壳不读 playerContent.danmaku，用壳自己的本地接口补推一次（同小蜜蜂的做法）。
    只投递不等待，失败就算了，绝不拖慢播放。"""
    def _run():
        try:
            q = ('http://127.0.0.1:9978/action?do=refresh&type=danmaku&path='
                 + quote(u, safe=''))
            urllib.request.urlopen(urllib.request.Request(
                q, headers={'User-Agent': 'okhttp/3.12.0'}), timeout=1).read()
        except Exception:
            pass
    try:
        threading.Thread(target=_run, daemon=True).start()
    except Exception:
        pass


try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = object


class Spider(BaseSpider):
    def init(self, cfg):
        return None

    def homeContent(self, filter):
        try:
            if not _sources_on():
                return {"class": []}
            return {"class": [{"type_id": "1", "type_name": "全部动漫"},
                              {"type_id": "2", "type_name": "最新更新"}]}
        except Exception:
            return {"class": []}

    def categoryContent(self, tid, pg, filter, extend):
        # /pc/video/list 是全站列表（7000+ 部，每页最多 24），现在用它填分类页
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        if not _sources_on():
            return {"list": [], "page": page, "pagecount": 0, "limit": 24, "total": 0}
        try:
            lst, total = _gh_list(page, 24)
        except Exception:
            lst, total = [], 0
        pc = (total + 23) // 24 if total else (page if lst else 0)
        return {"list": lst, "page": page, "pagecount": pc, "limit": 24, "total": total}

    def homeVideoContent(self):
        if not _sources_on():
            return {"list": []}
        try:
            lst, _t = _gh_list(1, 24)
            return {"list": lst}
        except Exception:
            return {"list": []}

    def getName(self):
        return "共和动漫"

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def searchContent(self, key, quick, pg="1"):
        if not _sources_on():
            return {"list": []}
        try:
            return {"list": _gh_search(key, int(pg or 1))}
        except Exception:
            return {"list": []}

    def detailContent(self, ids):
        if not _sources_on():
            return {"list": []}
        vid = str(ids[0] or "")
        if vid.startswith("gh:"):
            vid = vid[3:]
        try:
            v = _gh_detail(vid)
        except Exception:
            v = {}
        return {"list": [v]} if v else {"list": []}

    def playerContent(self, flag, id, vipFlags):
        if not _sources_on():
            return {"parse": 0, "jx": 0, "url": "", "msg": "源已关闭"}
        try:
            res = _gh_play(id)
        except Exception as e:
            return {"parse": 0, "jx": 0, "url": "", "msg": str(e)}
        try:
            token = str(id or '')
            if token.startswith('gh:'):
                token = token[3:]
            payload = _gh_b64d(token)
            nm = str(payload.get('name') or '')
            ep = _gh_epno(payload.get('part') or flag) or 1
            u = _gh_dm_cached(nm, ep)
            if not u:
                try:
                    threading.Thread(target=_gh_dm_warm, args=(nm, ep), daemon=True).start()
                except Exception:
                    pass
            if u and res.get('url'):
                res['danmaku'] = [{'name': '共和·第三方弹幕', 'url': u}]
                res['danmu'] = u
                res['danmaku_url'] = u
                _gh_dm_push(u)
        except Exception:
            pass
        return res
# ---- 弹幕模块（官方+聚合，独立源通用版） BEGIN ----
import os, tempfile, threading, time, json, re, zlib
import urllib.request, urllib.parse, concurrent.futures
_DM_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)'
_DM_UW = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
          ' (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
_DM_MAP = {}
_DM_DIR = os.path.join(tempfile.gettempdir(), 'xmb_dmu')
_DM_MAP_FILE = os.path.join(_DM_DIR, 'map.json')
_DM_SRV = None
_DM_PORT = 0
_DM_LK = threading.local()


def _dm_lock():
    g = getattr(_DM_LK, 'l', None)
    if g is None:
        g = threading.Lock()
        _DM_LK.l = g
    return g


def _dm_get(u, t=12, ref='https://v.qq.com/'):
    req = urllib.request.Request(u, headers={'User-Agent': _DM_UA, 'Referer': ref})
    return urllib.request.urlopen(req, timeout=t).read()


def _dm_norm(s):
    t = str(s or '')
    t = t.replace('（', '(').replace('）', ')').replace('：', ':').replace('，', ',')
    return re.sub(r'[\s·:：\-—_、,，.。!！?？《》<>\[\]()（）]', '', t).lower()


def _dm_clean(s):
    t = _dm_norm(s)
    t = re.sub(r'第[一二三四五六七八九十\d]+[季部]', '', t)
    for w in ('4k', '蓝光', '高清', '超清', 'hd', '合集', '全集', '聚合', '普通话', '国语', '粤语', 'tv版', '完整版', '未删减'):
        t = t.replace(w, '')
    return t


def _dm_map_load():
    try:
        d = json.loads(open(_DM_MAP_FILE, encoding='utf-8').read())
        for k, v in (d or {}).items():
            if isinstance(v, list) and len(v) == 2:
                _DM_MAP[k] = (str(v[0]), int(v[1]))
    except Exception:
        pass


def _dm_map_save():
    try:
        if not os.path.isdir(_DM_DIR):
            os.makedirs(_DM_DIR, exist_ok=True)
        d = {'%s' % k: [v[0], v[1]] for k, v in list(_DM_MAP.items())[-40000:]}
        open(_DM_MAP_FILE, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))
    except Exception:
        pass


def _dm_dirmk():
    try:
        if not os.path.isdir(_DM_DIR):
            os.makedirs(_DM_DIR, exist_ok=True)
    except Exception:
        pass


def _jc_load(fn, ttl=6 * 3600):
    try:
        p_ = os.path.join(_DM_DIR, fn)
        if os.path.exists(p_) and time.time() - os.path.getmtime(p_) < ttl:
            return json.loads(open(p_, encoding='utf-8').read())
    except Exception:
        pass
    return None


def _jc_save(fn, obj):
    try:
        _dm_dirmk()
        open(os.path.join(_DM_DIR, fn), 'w', encoding='utf-8').write(
            json.dumps(obj, ensure_ascii=False))
    except Exception:
        pass


def _dm_note_detail(r):
    """详情阶段记录 播放id -> (剧名, 集号)，供播放阶段反查。"""
    try:
        for it in (r.get('list') or []):
            name = re.sub(r'\s+', '', str(it.get('vod_name') or ''))
            pu = str(it.get('vod_play_url') or '')
            if not name or not pu:
                continue
            for grp in pu.split('$$$'):
                for i, seg in enumerate([x for x in grp.split('#') if x], 1):
                    sid = str(seg.split('$', 1)[-1])
                    if sid and len(sid) < 4000:
                        _DM_MAP[sid] = (name, i)
        _dm_map_save()
    except Exception:
        pass


def _dm_lookup(play_id):
    pid = str(play_id or '')
    v = _DM_MAP.get(pid)
    if v:
        return v
    if '$' in pid:
        v = _DM_MAP.get(pid.split('$', 1)[-1])
        if v:
            return v
    return ('', 0)


# ---------- dm3 聚合 ----------
_DM3_BASE = 'https://dm.66608880.xyz/87654321'
_DM3_C = {}


def _dm3_get(path, timeout=10, retries=2):
    for i in range(max(1, retries)):
        try:
            req = urllib.request.Request(_DM3_BASE + path, headers={'User-Agent': 'okhttp/3.12.0'})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception:
            time.sleep(0.6)
    return b''


def _dm3_search(name):
    key = _dm_norm(name)
    if not key:
        return {}
    hit = _DM3_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    raw = _dm3_get('/api/v2/search/episodes?anime=' + urllib.parse.quote(str(name)))
    m = {}
    try:
        an = (json.loads(raw.decode('utf-8', 'replace')).get('animes') or []) if raw else []
    except Exception:
        an = []
    n, c = _dm_norm(name), _dm_clean(name)
    best, bs = None, 0
    for a in an:
        tn = _dm_norm(re.split(r'[（(\[【]', str(a.get('animeTitle') or ''))[0])
        sc = 3 if tn == n else (2 if (c and _dm_clean(tn) == c) else 0)
        if sc > bs:
            best, bs = a, sc
    if best and bs:
        for e in (best.get('episodes') or []):
            mm = re.search(r'第\s*(\d+)\s*集', str(e.get('episodeTitle') or '')) or re.search(r'(\d+)', str(e.get('episodeTitle') or ''))
            if mm and e.get('episodeId'):
                m.setdefault(int(mm.group(1)), str(e.get('episodeId')))
    _DM3_C[key] = (time.time(), m)
    return m


def _dm3_xml(name, ep):
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if ep < 1:
        return b''
    eid = _dm3_search(name).get(ep)
    if not eid:
        return b''
    p = os.path.join(_DM_DIR, 'd3_%s.xml' % eid)
    try:
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass
    d = _dm3_get('/api/v2/comment/%s?withRelated=true&format=xml' % eid, timeout=25)
    if len(d) > 200:
        try:
            if not os.path.isdir(_DM_DIR):
                os.makedirs(_DM_DIR, exist_ok=True)
            open(p, 'wb').write(d)
        except Exception:
            pass
    return d if len(d) > 60 else b''


# ---------- 爱奇艺官方 ----------
_IQ_C = {}


def _iq_album(name):
    key = _dm_norm(name)
    hit = _IQ_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    db = _jc_load('iq_aid.json') or {}
    if db.get(key):
        _IQ_C[key] = (time.time(), db[key])
        return db[key]
    aid, best = '', None
    try:
        u = ('https://search.video.iqiyi.com/o?if=html5&key=%s&pageNum=1&pageSize=12'
             % urllib.parse.quote(re.sub(r'\s+', '', str(name))))
        d = json.loads(_dm_get(u, 15, 'https://www.iqiyi.com/').decode('utf-8', 'replace'))
        for x in ((d.get('data') or {}).get('docinfos') or []):
            a = x.get('albumDocInfo') or {}
            t = str(a.get('albumTitle') or '')
            if _dm_norm(t) == key:
                aid = a.get('albumId')
                break
            if best is None and key and key in _dm_norm(t):
                best = a.get('albumId')
        if not aid and best:
            aid = best
    except Exception:
        pass
    if aid:
        db = _jc_load('iq_aid.json') or {}
        db[key] = aid
        _jc_save('iq_aid.json', db)
    _IQ_C[key] = (time.time(), aid)
    return aid


def _iq_eps(aid):
    cached = _jc_load('iq_eps_%s.json' % aid)
    if cached:
        return {int(k): v for k, v in cached.items()}
    out = {}
    for p in range(1, 4):
        try:
            u = 'https://pcw-api.iqiyi.com/albums/album/avlistinfo?aid=%s&page=%d&size=50' % (aid, p)
            d = json.loads(_dm_get(u, 15, 'https://www.iqiyi.com/').decode('utf-8', 'replace'))
        except Exception:
            break
        lst = (d.get('data') or {}).get('epsodelist') or []
        if not lst:
            break
        for e in lst:
            n = e.get('itemNumber') or e.get('order')
            m = re.search(r'第\s*(\d+)\s*集', str(e.get('name') or ''))
            if m:
                n = m.group(1)
            try:
                n = int(n or 0)
            except Exception:
                n = 0
            if n and e.get('tvId') and n not in out:
                out[n] = str(e.get('tvId'))
    if out:
        _jc_save('iq_eps_%s.json' % aid, {str(k): v for k, v in out.items()})
    return out


def _iq_xml(name, ep):
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if ep < 1:
        return b''
    aid = _iq_album(name)
    if not aid:
        return b''
    tv = _iq_eps(aid).get(ep)
    if not tv:
        return b''
    p = os.path.join(_DM_DIR, 'iq_%s.xml' % tv)
    try:
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass

    def _seg(n):
        s_ = str(tv)
        u = 'https://cmts.iqiyi.com/bullet/%s/%s/%s_300_%d.z' % (s_[-4:-2], s_[-2:], s_, n)
        try:
            raw = _dm_get(u, 12, 'https://www.iqiyi.com/')
            try:
                return zlib.decompress(raw).decode('utf-8', 'replace')
            except Exception:
                import gzip as _gz
                return _gz.decompress(raw).decode('utf-8', 'replace')
        except Exception:
            return ''

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        txts = list(ex.map(_seg, range(1, 17)))
    items = []
    for txt in txts:
        if not txt:
            continue
        for blk in re.findall(r'<bulletInfo>(.*?)</bulletInfo>', txt, re.S):
            c = re.search(r'<content>(.*?)</content>', blk, re.S)
            t = re.search(r'<showTime>(\d+)</showTime>', blk)
            col = re.search(r'<color>([0-9a-fA-F]{6})</color>', blk)
            if not (c and t):
                continue
            body = c.group(1).replace('<![CDATA[', '').replace(']]>', '').strip()
            if not body:
                continue
            try:
                ms = int(t.group(1))
            except Exception:
                ms = 0
            items.append((ms / 1000.0 if ms > 10000 else float(ms), body,
                          int(col.group(1), 16) if col else 16777215))
    items.sort()
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com</chatserver>'
            '<chatid>iq%s</chatid><mission>0</mission><maxlimit>99999</maxlimit>' % tv)
    body = ''.join('<d p="%.2f,1,25,%d,0,0,0,0">%s</d>'
                   % (t, c, x.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
                   for t, x, c in items)
    data = (head + body + '</i>').encode('utf-8')
    if len(data) > 200:
        try:
            if not os.path.isdir(_DM_DIR):
                os.makedirs(_DM_DIR, exist_ok=True)
            open(p, 'wb').write(data)
        except Exception:
            pass
    return data


# ---------- 优酷官方 ----------
_YK_OP = None
_YK_C = {}
_YK_TK = {'v': '', 't': 0}
_YK_APP = '24679788'
_YK_URL = 'https://acs.youku.com/h5/mopen.youku.danmu.list/1.0/'


def _yk_opener():
    global _YK_OP
    if _YK_OP is None:
        import http.cookiejar as _cj
        jr = _cj.CookieJar()
        _YK_OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jr))
        _YK_OP._dm_jar = jr
    return _YK_OP


def _yk_token():
    for c in _yk_opener()._dm_jar:
        if c.name == '_m_h5_tk':
            return str(c.value).split('_')[0]
    return ''


def _yk_call(obj):
    import hashlib
    data = json.dumps(obj, separators=(',', ':'))
    t = str(int(time.time() * 1000))
    token = _yk_token()
    body = 'data=' + urllib.parse.quote(data)
    sign = hashlib.md5(('%s&%s&%s&%s' % (token, t, _YK_APP, data)).encode()).hexdigest()
    q = ('jsv=2.5.1&appKey=%s&t=%s&sign=%s&api=mopen.youku.danmu.list&v=1.0'
         '&type=originaljson&dataType=json' % (_YK_APP, t, sign))
    req = urllib.request.Request(_YK_URL + '?' + q, data=body.encode(), headers={
        'User-Agent': _DM_UA, 'Referer': 'https://v.youku.com/',
        'Content-Type': 'application/x-www-form-urlencoded'}, method='POST')
    return json.loads(_yk_opener().open(req, timeout=15).read().decode('utf-8', 'replace'))


def _dm_name_variants(name):
    """剧名变体：原名、去标点、按 ·:：- 分段取后段（优酷搜索对含·的长名会风控）"""
    raw = re.sub(r'\s+', '', str(name or ''))
    out = [raw]
    for sep in ('·', ':', '：', '—', '-', '－'):
        if sep in raw:
            tail = raw.split(sep)[-1].strip()
            if len(tail) >= 2:
                out.append(tail)
            head = raw.split(sep)[0].strip()
            if len(head) >= 2:
                out.append(head)
    cl = _dm_clean(raw)
    if cl and cl not in out:
        out.append(cl)
    seen, res = set(), []
    for x in out:
        if x and x not in seen:
            seen.add(x)
            res.append(x)
    return res[:2]


def _yk_search_html(kw):
    op = _yk_opener()
    if not getattr(op, '_dm_warm', False):
        try:
            op.open(urllib.request.Request(
                'https://www.youku.com/',
                headers={'User-Agent': _DM_UW, 'Referer': 'https://www.youku.com/'}), timeout=10).read()
        except Exception:
            pass
        op._dm_warm = True
    u = 'https://so.youku.com/search_video/q_' + urllib.parse.quote(kw)
    try:
        r = urllib.request.Request(u, headers={
            'User-Agent': _DM_UW, 'Referer': 'https://www.youku.com/',
            'Accept-Language': 'zh-CN,zh;q=0.9'})
        h = op.open(r, timeout=8).read().decode('utf-8', 'replace')
    except Exception:
        return ''
    if len(h) < 3000 or 'punish' in h:
        return ''
    return h


def _yk_find(name):
    key = _dm_norm(name)
    hit = _YK_C.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    db = _jc_load('yk_map.json') or {}
    if key in db and db[key]:
        out = {int(k): v for k, v in db[key].items()}
        _YK_C[key] = (time.time(), out)
        return out
    # 一、先用公开聚合索引定位优酷剧集ID（国内直连，不受优酷网页风控影响）
    for _cand in _dm_name_variants(name):
      try:
        raw = _dm3_get('/api/v2/search/episodes?anime=' + urllib.parse.quote(_cand))
        if raw:
            dd = json.loads(raw.decode('utf-8', 'replace'))
            best, bs = None, 0
            for a in (dd.get('animes') or []):
                eps = a.get('episodes') or []
                if not any('youku' in str(e.get('url') or '').lower() for e in eps):
                    continue
                tn = _dm_norm(re.split(r'[（(\[【]', str(a.get('animeTitle') or ''))[0])
                sc = 3 if tn == key else (2 if (key and _dm_clean(tn) == _dm_clean(name)) else 0)
                if sc == 0 and key and tn and (key in tn or tn in key):
                    sc = 1
                if sc > bs:
                    best, bs = a, sc
            if best and bs >= 2:
                got = {}
                for e in (best.get('episodes') or []):
                    u = str(e.get('url') or '')
                    mm = re.search(r'[?&]vid=([A-Za-z0-9=]+)', u) or re.search(r'/id_([A-Za-z0-9=]+)\.html', u)
                    if not mm:
                        continue
                    ttl = str(e.get('episodeTitle') or '')
                    em = re.search(r'第\s*(\d+)\s*集', ttl) or re.search(r'(\d+)', ttl)
                    if em:
                        got.setdefault(int(em.group(1)), mm.group(1))
                if got:
                    db[key] = {str(k): v for k, v in got.items()}
                    _jc_save('yk_map.json', db)
                    _YK_C[key] = (time.time(), got)
                    return got
      except Exception:
        pass
    # 二、兜底：优酷站内搜索
    out = {}
    t_end = time.time() + 3.0
    for kw in _dm_name_variants(name):
        if time.time() > t_end:
            break
        h = _yk_search_html(kw)
        if not h:
            break
        for m in re.finditer(r'"displayName":"(\d+)","chapterName":"[^"]*","videoId":"([^"]+)"', h):
            out.setdefault(int(m.group(1)), m.group(2))
        if not out:
            for m in re.finditer(r'"videoId":"([^"]+)"[^{}]{0,400}?"title":"([^"]+)"', h):
                mm = re.search(r'(\d{1,4})\s*$', m.group(2))
                if mm:
                    out.setdefault(int(mm.group(1)), m.group(1))
        if out:
            break
    if out:
        db = _jc_load('yk_map.json') or {}
        db[key] = {str(k): v for k, v in out.items()}
        _jc_save('yk_map.json', db)
    _YK_C[key] = (time.time(), out)
    return out


def _yk_para(base, mat):
    try:
        r = _yk_call(dict(base, mat=mat))
    except Exception:
        return []
    inner = (r.get('data') or {}).get('result')
    if not inner:
        return []
    try:
        arr = ((json.loads(inner).get('data') or {}).get('result')) or []
    except Exception:
        return []
    return [(int(x.get('playat') or 0) / 1000.0, str(x.get('content') or '').strip()) for x in arr]


def _yk_xml(name, ep):
    try:
        ep = int(ep or 0)
    except Exception:
        ep = 0
    if ep < 1:
        return b''
    vid = _yk_find(name).get(ep)
    if not vid:
        return b''
    p = os.path.join(_DM_DIR, 'yk_%s.xml' % vid)
    try:
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600:
            d = open(p, 'rb').read()
            if len(d) > 200:
                return d
    except Exception:
        pass
    base = {'vid': vid, 'type': 1, 'guid': 'xmb%d' % (int(time.time()) % 100000),
            'pid': 0, 'sver': '3.1.0', 'ctime': 0, 'mcount': 1}
    try:
        _yk_call(dict(base, mat=0))
    except Exception:
        pass
    items = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        for part in ex.map(lambda mt: _yk_para(base, mt), range(0, 61)):
            if part:
                items.extend(part)
    items = [x for x in items if x[1]]
    items.sort()
    head = ('<?xml version="1.0" encoding="UTF-8"?><i><chatserver>chat.bilibili.com</chatserver>'
            '<chatid>yk%s</chatid><mission>0</mission><maxlimit>99999</maxlimit>' % vid)
    body = ''.join('<d p="%.2f,1,25,16777215,0,0,0,0">%s</d>'
                   % (t, x.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
                   for t, x in items)
    data = (head + body + '</i>').encode('utf-8')
    if len(data) > 200:
        try:
            if not os.path.isdir(_DM_DIR):
                os.makedirs(_DM_DIR, exist_ok=True)
            open(p, 'wb').write(data)
        except Exception:
            pass
    return data


# ---------- 取数 + 本地服务 ----------
_DM_INF = {}
_DM_ILK = threading.Lock()


def _dm_prefetch(name, ep):
    """后台预取：一开播就拉，壳子来取时通常已就绪"""
    try:
        key = (re.sub(r'\s+', '', str(name)), max(1, int(ep or 1)))
    except Exception:
        return
    if not key[0]:
        return
    with _DM_ILK:
        if key in _DM_INF:
            return
        ev = threading.Event()
        _DM_INF[key] = [ev, None]

    def run():
        try:
            d = _dm_fetch(key[0], key[1])
        except Exception:
            d = b''
        _DM_INF[key] = [ev, d]
        ev.set()

    try:
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        pass


def _dm_wait(name, ep, timeout=12):
    key = (re.sub(r'\s+', '', str(name)), max(1, int(ep or 1)))
    _dm_prefetch(*key)
    ent = _DM_INF.get(key)
    if ent:
        ent[0].wait(timeout)
        if ent[1]:
            return ent[1]
        if ent[0].is_set():
            return b''
    try:
        return _dm_fetch(*key)
    except Exception:
        return b''


def _dm_fetch(name, ep):
    """只取优酷官方弹幕"""
    try:
        d = _yk_xml(name, ep)
    except Exception:
        d = b''
    return d if d and len(d) > 400 else b''


_DM_INF = {}
_DM_ILK = threading.Lock()


def _dm_prefetch(name, ep):
    """后台预取：一开播就拉，壳子来取时通常已就绪"""
    try:
        key = (re.sub(r'\s+', '', str(name)), max(1, int(ep or 1)))
    except Exception:
        return
    if not key[0]:
        return
    with _DM_ILK:
        if key in _DM_INF:
            return
        ev = threading.Event()
        _DM_INF[key] = [ev, None]

    def run():
        try:
            d = _dm_fetch(key[0], key[1])
        except Exception:
            d = b''
        _DM_INF[key] = [ev, d]
        ev.set()

    try:
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        pass


def _dm_wait(name, ep, timeout=40):
    key = (re.sub(r'\s+', '', str(name)), max(1, int(ep or 1)))
    _dm_prefetch(*key)
    ent = _DM_INF.get(key)
    if ent:
        ent[0].wait(timeout)
        if ent[1]:
            return ent[1]
    try:
        return _dm_fetch(*key)
    except Exception:
        return b''


def _dm_fetch(name, ep):
    """优酷官方优先（最快命中率最高），其次爱奇艺官方，最后聚合兜底"""
    for fn in (_yk_xml, _iq_xml, _dm3_xml):
        try:
            d = fn(name, ep)
        except Exception:
            d = b''
        if d and len(d) > 400:
            return d
    return b''


def _dm_url(name, ep):
    try:
        _dm_prefetch(name, ep)
        port = _dm_serve()
        if not port:
            return ''
        return 'http://127.0.0.1:%d/dm?n=%s&ep=%d' % (
            port, urllib.parse.quote(re.sub(r'\s+', '', str(name))), max(1, int(ep or 1)))
    except Exception:
        return ''


def _dm_serve():
    global _DM_SRV, _DM_PORT
    if _DM_SRV is not None:
        return _DM_PORT
    try:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import urllib.parse as _up

        class _DH(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_GET(self):
                try:
                    q = _up.parse_qs(_up.urlparse(self.path).query)
                    nm = _up.unquote((q.get('n') or q.get('name') or q.get('title') or [''])[0])
                    _epr = (q.get('ep') or q.get('episode') or q.get('epi') or ['1'])[0]
                    _mm = re.search(r'(\d+)', str(_epr))
                    ep = int(_mm.group(1)) if _mm else 1
                    try:
                        data = _dm_wait(nm, ep, 40) or b''
                    except Exception:
                        data = b''
                    if len(data) < 60:
                        data = b'<?xml version="1.0" encoding="UTF-8"?><i></i>'
                    try:
                        import gzip as _gz
                        g = 'gzip' in (self.headers.get('Accept-Encoding') or '').lower()
                        if g:
                            data = _gz.compress(data, 6)
                    except Exception:
                        g = False
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/xml; charset=utf-8')
                    if g:
                        self.send_header('Content-Encoding', 'gzip')
                    self.send_header('Content-Length', str(len(data)))
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.end_headers()
                    self.wfile.write(data)
                except Exception:
                    pass

            def do_HEAD(self):
                self.send_response(200)
                self.send_header('Content-Type', 'application/xml; charset=utf-8')
                self.send_header('Content-Length', '0')
                self.end_headers()

        srv = None
        for _p in (9800, 0):
            try:
                srv = ThreadingHTTPServer(('127.0.0.1', _p), _DH)
                break
            except Exception:
                srv = None
        if srv is None:
            return 0
        srv.daemon_threads = True
        _DM_PORT = int(srv.server_address[1])
        _DM_SRV = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return _DM_PORT
    except Exception:
        return 0


def _dm_attach(res):
    """给播放结果挂弹幕（不改动原有返回字段）。"""
    try:
        if not isinstance(res, dict):
            return res
        nm, ep = ('', 0)
        pid = res.get('_dm_pid')
        if pid:
            nm, ep = _dm_lookup(pid)
            res.pop('_dm_pid', None)
        if not nm or not ep:
            return res
        u = _dm_url(nm, ep)
        if u:
            res['danmaku'] = [{'name': '弹幕', 'url': u}]
            res['danmu'] = u
            res['danmaku_url'] = u
    except Exception:
        pass
    return res
# ---- 弹幕模块 END ----


# ---- 弹幕挂载（monkey-patch，不改原逻辑） ----
try:
    _DM_OD = Spider.detailContent

    def _dm_detailContent(self, *a, **kw):
        r = _DM_OD(self, *a, **kw)
        try:
            _dm_note_detail(r)
            for it in (r.get('list') or [])[:1]:
                nm = re.sub(r'\s+', '', str(it.get('vod_name') or ''))
                pu = str(it.get('vod_play_url') or '')
                segs = [x for x in pu.split('$$$')[0].split('#') if x]
                if nm and segs:
                    _dm_prefetch(nm, 1)
                    if len(segs) > 1:
                        _dm_prefetch(nm, len(segs))
        except Exception:
            pass
        return r

    Spider.detailContent = _dm_detailContent
except Exception:
    pass

try:
    _DM_OP = Spider.playerContent

    def _dm_playerContent(self, flag, pid, *a, **kw):
        try:
            if not _DM_MAP:
                _dm_map_load()
            nm, ep = _dm_lookup(pid)
        except Exception:
            nm, ep = ('', 0)
        r = _DM_OP(self, flag, pid, *a, **kw)
        try:
            if nm and ep and isinstance(r, dict):
                u = _dm_url(nm, ep)
                if u:
                    r['danmaku'] = [{'name': '优酷弹幕', 'url': u}]
                    r['danmu'] = u
                    r['danmaku_url'] = u
        except Exception:
            pass
        return r

    Spider.playerContent = _dm_playerContent
except Exception:
    pass
