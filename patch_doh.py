#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给木偶/玩偶/觅盘三个网盘源重写 DoH + 域名探测：跟 CNAME、多路 DoH、多域名一起钉 IP、快超时"""
import re

NEW_DOH = '''_DOH_CACHE = {}


def _doh_ip(host, depth=0):
    """DoH 解析真实 IP，会跟 CNAME（玩偶是 CNAME 到 cloudflare.xxx，只查 A 拿不到地址）；
    家里路由器/运营商 DNS 被污染时靠它拿对的地址。结果进程内缓存。"""
    host = str(host or "").strip().rstrip(".")
    if not host or depth > 3:
        return ""
    if host in _DOH_CACHE:
        return _DOH_CACHE[host]
    for u in ("https://dns.alidns.com/resolve?name=%s&type=A" % host,
              "https://doh.pub/dns-query?name=%s&type=A" % host,
              "https://223.5.5.5/resolve?name=%s&type=A" % host):
        try:
            r = requests.get(u, timeout=3, headers={"Accept": "application/dns-json"})
            j = r.json() or {}
            ans = j.get("Answer") or []
            for a in ans:
                d = str(a.get("data") or "").strip().rstrip(".")
                if a.get("type") == 1 and re.fullmatch(r"\\d{1,3}(\\.\\d{1,3}){3}", d):
                    _DOH_CACHE[host] = d
                    return d
            for a in ans:
                d = str(a.get("data") or "").strip().rstrip(".")
                if a.get("type") == 5 and d:
                    ip = _doh_ip(d, depth + 1)
                    if ip:
                        _DOH_CACHE[host] = ip
                        return ip
        except Exception:
            continue
    _DOH_CACHE[host] = ""
    return ""


def _pin_host(host, ip):
    """把域名钉到指定 IP，SNI 与证书仍走域名 —— 专治本地 DNS 污染。
    支持同时钉多个域名（一个站有多个备用域名时都要钉）。"""
    if not host or not ip:
        return False
    m = getattr(socket, "_xmb_pin_map", None)
    if m is None:
        orig = socket.getaddrinfo

        def _ga(h, p, *a, **k):
            t = socket._xmb_pin_map.get(str(h).rstrip("."))
            if t:
                h = t
            return orig(h, p, *a, **k)

        socket._xmb_pin_map = {}
        socket.getaddrinfo = _ga
        m = socket._xmb_pin_map
    m[str(host).rstrip(".")] = ip
    return True


def _ensure_url(site):
    """选域名：先 DoH 把所有域名的真 IP 钉住，再 4s/7s 快探测。
    死域名不再逐个耗满超时（原来 5 个域名 x 6/10/14s，慢网下一分钟都出不来）"""
    if site.get("_url_ok") and site.get("url"):
        return
    urls = list(site.get("site") or [])
    if not urls:
        site["_url_ok"] = True
        return
    hosts = []
    for u in urls:
        h = re.sub(r"^https?://", "", str(u)).split("/")[0]
        if h and h not in hosts:
            hosts.append(h)
    for h in hosts[:3]:
        ip = _doh_ip(h)
        if ip:
            _pin_host(h, ip)
    for u in urls:
        for tmo in (4, 7):
            try:
                r = site["session"].get(u, timeout=tmo, allow_redirects=True, stream=True)
                try:
                    r.close()
                except Exception:
                    pass
                if 200 <= r.status_code < 400:
                    site["url"] = u
                    site["_url_ok"] = True
                    return
            except Exception:
                continue
    site["_url_ok"] = True
    site["url"] = site.get("url") or urls[0]
    site["_dead_until"] = time.time() + 30


'''

MOU_SITE = """SITE = {'id': '木偶',
        'name': '木偶',
        'type': 'webshare',
        # 2026-12-31 实测：666.666291.xyz、www.muou.asia 已被 DNS 删记录（NXDOMAIN，域名死了），
        # www.muou.site 源站 503（Cloudflare 后面的源站连不上），只剩主域名活着：
        #   123.666291.xyz => 198.44.181.178，https 200 / 604KB，http 也 200。
        # 死域名留在池子里只会让慢网白等超时，所以清掉。
        'site': ['https://123.666291.xyz',
                 'http://123.666291.xyz']}"""


def cut_func(src, start_pat, end_pat, new, label):
    i = src.find(start_pat)
    if i < 0:
        raise SystemExit("[FAIL] %s start" % label)
    j = src.find(end_pat, i)
    if j < 0:
        raise SystemExit("[FAIL] %s end" % label)
    return src[:i] + new + src[j:]


def build(src, name):
    s = cut_func(src, "def _doh_ip(host):", "def _ensure_url(site):", NEW_DOH, name + ":doh")
    if name == "muou":
        m = re.search(r"SITE = \{'id': '木偶',.*?'http://123\.666291\.xyz'\]\}", s, re.S)
        if not m:
            raise SystemExit("[FAIL] muou SITE")
        s = s[:m.start()] + MOU_SITE + s[m.end():]
    return s


JOBS = [("src/quark_muou3.py", "src/quark_muou4.py", "muou"),
        ("src/quark_wanyou4.py", "src/quark_wanyou5.py", "wanyou"),
        ("src/quark_mipan12.py", "src/quark_mipan13.py", "mipan")]

if __name__ == "__main__":
    for src, dst, name in JOBS:
        code = open(src, encoding="utf-8").read()
        out = build(code, name)
        compile(out, dst, "exec")
        open(dst, "w", encoding="utf-8").write(out)
        print("%s -> %s  %d -> %d bytes" % (src, dst, len(code.encode()), len(out.encode())))
