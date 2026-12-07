# -*- coding: utf-8 -*-
"""懂片帝(dongpian17.com) 4K 线路解析库 —— 纯 urllib 实现，供四大平台桥接调用"""
import json, time, hmac, hashlib, os, uuid
import urllib.request, urllib.parse, http.cookiejar

SIGN_KEY = "8b9a908a05eac640e1ee06f52acaa741bfe4ba9e004eeffdbeb635e532e06666"
HOST = "https://dongpian17.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36")


class Pd(object):
    def __init__(self):
        self.host = HOST
        self.ua = UA
        self.anon = False
        self.cj = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))

    def _headers(self, method, path, search):
        ts = str(int(time.time() * 1000))
        nonce = os.urandom(16).hex()
        msg = "{}\n{}{}\n{}\n{}".format(method, path, search, ts, nonce)
        return {
            "User-Agent": self.ua,
            "Accept": "application/json",
            "x-ai-movie-client-name": "movie-search-frontend",
            "x-ai-movie-client-version": "1.0.0",
            "x-ai-movie-build-version": "dongpiandi-v2026.10.04.1-episode-resume-efd9a7f2e87e-web",
            "x-ai-movie-protocol-version": "2026-07-05.library-v2.playback-v1",
            "x-ai-movie-timestamp": ts,
            "x-ai-movie-nonce": nonce,
            "x-ai-movie-signature": hmac.new(SIGN_KEY.encode(), msg.encode(),
                                           hashlib.sha256).hexdigest(),
        }

    def _req(self, method, path, search="", body=None):
        url = self.host + path + (search or "")
        data = json.dumps(body).encode() if body is not None else None
        h = self._headers(method, path, search)
        if data is not None:
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with self.op.open(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception:
            return {}

    def ensure_anon(self):
        if self.anon:
            return True
        d = self._req("POST", "/v1/users/anonymous", "", {"anonymous_id": "web_" + str(uuid.uuid4())})
        self.anon = True
        return bool(d)

    def search(self, name):
        d = self._req("GET", "/v1/browse/catalog",
                      "?q=%s&page=1&limit=20" % urllib.parse.quote(name))
        cards = d.get("cards") or []
        if not cards:
            return None
        def k(t):
            import re
            t = re.sub(r"[（(].*?[）)]", "", str(t or ""))
            t = re.sub(r"第[一二三四五六七八九十\d]+[季部篇]", "", t)
            return re.sub(r"[\s·\-—:：]", "", t).lower()
        key = k(name)
        for c in cards[:10]:
            if k(c.get("title")) == key:
                return str(c.get("id") or "")
        return str(cards[0].get("id") or "")

    def lines(self, vid):
        d = self._req("GET", "/v1/catalog/" + vid)
        card = d.get("card", d) if isinstance(d, dict) else {}
        eps = card.get("episodes") or []
        if (card.get("episode_count") or len(eps)) > len(eps):
            off = len(eps)
            while True:
                p = self._req("GET", "/v1/catalog/%s/episodes" % vid,
                              "?limit=48&offset=%d" % off)
                more = p.get("episodes") or []
                if not more:
                    break
                eps.extend(more)
                if not (p.get("episode_pagination") or {}).get("has_more"):
                    break
                off += len(more)
        toks = [(e.get("title") or "第%s集" % e.get("number", ""), e.get("token") or "")
                for e in eps]
        toks = [t for t in toks if t[1]]
        if not toks:
            return [], []
        r = self._req("GET", "/v1/playback/resolve/%s" % toks[0][1], "?view=compact")
        opts = [o for o in (r.get("line_options") or []) if self._official(o)]
        opts.sort(key=lambda o: 0 if "4K" in str(o.get("label") or "").upper() else 1)
        froms, urls = [], []
        for o in opts:
            lid = o.get("id") or ""
            if not lid:
                continue
            label = self._short(o.get("label") or o.get("play_from") or "线路")
            froms.append(label)
            urls.append("#".join("%s$%s@@%s" % (t, tk, lid) for t, tk in toks))
        return froms, urls

    def _official(self, o):
        label = str(o.get("label") or "")
        prov = str(o.get("provider_id") or "").lower()
        return "官方" in label or prov.startswith("official") or prov.startswith("bytevod")

    def _short(self, label):
        label = str(label or "")
        if "官方" in label:
            tail = label.split("官方")[-1].split("·")[0].strip()
            base = ("4K" if "4K" in label.upper() else "") + "官方" + tail.strip()
            return base
        return label

    def play(self, token, line_id):
        d = self._req("GET", "/v1/playback/resolve/" + token, "?view=compact")
        opts = d.get("line_options") or []
        tgt = None
        for o in opts:
            if o.get("id") == line_id:
                tgt = o
                break
        if tgt is None:
            return ""
        if tgt.get("url_kind") == "m3u8" and not tgt.get("resolve_required") and tgt.get("url"):
            return str(tgt["url"])
        tk = str(tgt.get("url") or "").replace("resolve://", "")
        if not tk:
            return ""
        line = self._req("POST", "/v1/playback/resolve-line", "?view=compact", {"ticket": tk})
        if line.get("code") == "playback_user_session_required":
            self.ensure_anon()
            line = self._req("POST", "/v1/playback/resolve-line", "?view=compact", {"ticket": tk})
        return str((line.get("line") or {}).get("url") or "")
