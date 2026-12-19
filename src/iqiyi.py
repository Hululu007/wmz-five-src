"""爱奇艺 CatVodSpider Python 源（含内置解析）。

移植自「爱奇艺 · share」页 v4.10：
- 取数：pcw-api.iqiyi.com（推荐列表／详情／剧集）与 search.video.iqiyi.com（搜索）
- 解析：内置线路 parsesId=5/6/7，接口返回的 baidu.con 密文本地按 AES-128-CBC 解包
接口按 CatVodSpider/docs/development.md：init / homeContent / categoryContent /
searchContent / detailContent / playerContent。网络优先使用宿主 self.net，
本机独立调试时才退回标准库 urllib。
"""

import base64
import hashlib
import json
import random
import re
import threading
import string
import time
from urllib.parse import quote, urljoin, urlencode

try:
    from base.spider import Spider as BaseSpider
except Exception:  # 本机无宿主时仍可导入，便于直接用 python 调试
    class BaseSpider:
        pass


UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
REFERER = "https://www.iqiyi.com/"

API_LIST = "https://pcw-api.iqiyi.com/search/recommend/list"
API_DETAIL = "https://pcw-api.iqiyi.com/video/video/videoinfowithuser/"
API_EPS = "https://pcw-api.iqiyi.com/albums/album/avlistinfo"
API_VARIETY = "https://pcw-api.iqiyi.com/album/source/svlistinfo"
API_SEARCH = "https://search.video.iqiyi.com/o"

# 内置解析：与页面 BUILTIN 常量一致
PARSE_API = "http://fys.lyyytv.cn/api/index"
PARSE_APPID = "10001"
PARSE_IDS = (5, 6, 7)
PARSE_ROUNDS = 3
PARSE_BACKOFF = 0.3
PARSE_PREFIX = "https://baidu.con/"
PARSE_TTL = 120.0

# 清晰度：bid 沿用爱奇艺官方档位（800=4K/杜比、600=1080P、500=超清、300=高清、200=标清）
QUALITY_BID = {"4K": "800", "1080P": "600", "超清": "500", "高清": "300", "标清": "200"}
QUALITY_TTL = 300.0
# 实测码率阈值（Mbps）：档位判定用，避免把低码率线路标成 4K
QUALITY_MBPS = (("4K", 12.0), ("1080P", 5.0), ("720P", 2.5), ("480P", 1.0))
PLAY_FROM_4K = "爱奇艺4K"
PLAY_FROM = "爱奇艺"

MEDIA_RE = re.compile(r"\.(?:mp4|m3u8?|flv|avi|mkv|ts|mov|wmv|webm|m4v|mpd)(?:[?#]|$)", re.I)
TOKEN_PREFIX = "iq-v1:"
_PLACEHOLDER = re.compile(r"[#$]", re.I)

CHANNELS = (
    ("1", "电影"),
    ("2", "电视剧"),
    ("6", "综艺"),
    ("4", "动漫"),
    ("3", "纪录片"),
    ("15", "少儿"),
    ("16", "网络电影"),
    ("5", "音乐"),
)
CHANNEL_NAME = {cid: name for cid, name in CHANNELS}

YEARS = (
    "全部:|2026:2026|2025:2025|2024:2024|2023:2023|2022:2022|2021:2021|2020:2020|"
    "2019:2019|2018:2018|2017:2017|2016-2011:2011_2016|2010-2000:2000_2010|"
    "90年代:1990_1999|80年代:1980_1989|更早:1964_1979"
)
SORT = "综合:|热播榜:11|好评榜:8|新上线:4"
PAY = "全部:|免费:0|会员:1|付费:2"

FILTERS = {
    "1": (
        ("mode", "排序", SORT),
        ("year", "年份", YEARS),
        ("three_category_id", "地区", "全部:|华语:1|香港地区:28997|美国:2|欧洲:3|韩国:4|日本:308|泰国:1115|印度:28999|其它:5"),
        ("18001", "类型", "全部:|喜剧:8|爱情:6|动作:11|枪战:131|犯罪:291|惊悚:128|恐怖:10|悬疑:289|动画:12|家庭:27356|奇幻:1284|魔幻:129|科幻:9|战争:7|青春:130"),
        ("27396", "规格", "全部:|巨制:27397|院线:27815|独播:30149|网络电影:27401"),
        ("is_purchase", "资费", PAY),
    ),
    "2": (
        ("mode", "排序", SORT),
        ("year", "年份", YEARS),
        ("three_category_id", "地区", "全部:|内地:15|港剧:16|韩剧:17|美剧:18|日剧:309|泰剧:1114|台湾地区:1117|英剧:28916|其它:19"),
        ("18003", "类型", "全部:|自制:11992|古装:24|言情:20|武侠:23|偶像:30|家庭:1654|青春:1653|都市:24064|喜剧:135|战争:27916|军旅:1655|谍战:290|悬疑:32|罪案:149|穿越:148|宫廷:139|历史:21|神话:145|科幻:34|年代:27|农村:29|商战:140|剧情:24063|奇幻:27881|网剧:24065"),
        ("is_purchase", "资费", PAY),
    ),
    "3": (
        ("mode", "排序", SORT),
        ("year", "年份", YEARS),
        ("three_category_id", "地区", "全部:|国内:20323|国外:20324"),
        ("18004", "类型", "全部:|人文:35|军事:36|科学:294|历史:132|自然:133|旅游:134|财经:295|探险:296|社会:297|人物:28007|刑侦:28008|揭秘:28009|文化:28010"),
        ("is_purchase", "资费", PAY),
    ),
    "4": (
        ("mode", "排序", SORT),
        ("year", "年份", YEARS),
        ("three_category_id", "地区", "全部:|国产:38|日本:39|其它:40"),
        ("18002", "类型", "全部:|热血:45|搞笑:44|冒险:285|恋爱:286|治愈:287|格斗:288|科幻:30239|悬疑:30240|推理:30241|恐怖:30242|经典:30244|亲子:30245|情感:30246|励志:30248|校园:30249|日常:30252|历史:30254|美食:30255|职场:30256|偶像:30258|竞技:30268|合家欢:30270|武侠:32792|玄幻:32793"),
        ("32795", "来源", "全部:|轻小说改编:32796|漫画改编:32797|游戏改编:32798|原创:32799"),
        ("is_purchase", "资费", PAY),
    ),
    "5": (
        ("mode", "排序", SORT),
        ("year", "年份", YEARS),
        ("three_category_id", "地区", "全部:|内地:221|港台:220|欧美:219|日韩:218|拉美:217|亚洲:216|非洲:215"),
        ("18009", "语种", "全部:|普通话:91|粤语:92|闽南语:93|英语:94|日语:95|韩语:96|其它:97"),
        ("23554", "类型", "全部:|单曲MV:23556|单曲现场:23557|演唱会:23558|新闻:23559|访谈:23560|音乐记录:23561|音乐周边:23562|音乐节目:23563|影视原声:23564|音乐短片:23565|其他:23566"),
    ),
    "6": (
        ("mode", "排序", SORT),
        ("year", "年份", YEARS),
        ("three_category_id", "地区", "全部:|内地:151|港台:152|韩国:33306|欧美:154|其它:1113"),
        ("18014", "类型", "全部:|播报:155|访谈:156|游戏:158|晚会:292|曲艺:293|脱口秀:2118|真人秀:2224|竞技:30278|爱奇艺出品:30279|竞演:33860"),
        ("33162", "题材", "全部:|音乐:33163|舞蹈:33172|文化:33173|美食:33182|相亲:33193|纪实:33195|生活:33196|亲子:33197|少儿:33198|财经:33199|健康:33200|时尚:33203|旅游:33205|教育:33206|爱情:33316|搞笑:33317|益智:33318|职场:33319|语言:33530|辩论:33531|演讲:33843|其它:33220"),
        ("is_purchase", "资费", PAY),
    ),
    "15": (
        ("mode", "排序", "热播榜:11|好评榜:8|新上线:4|综合:24"),
        ("three_category_id", "地区", "全部:|大陆:1259|港台:1260|欧美:1261|日本:1262|韩国:28933|其它:1263"),
        ("age", "年龄", "全部:|0-3岁:4489|4-6岁:28929|7-10岁:4493|11-13岁:4494"),
        ("type", "类型", "全部:|动画:31020|电影:31013|有声绘本:31014|儿童综艺:31016|真人特摄:31017|其他:31022"),
        ("course", "课程", "全部:|儿歌:28983|故事:28984|学英语:28985|百科:28986|国学:28987|手工:28988|识字:28989|数学:28990|美术:28991|舞蹈:28993|音乐:30918|诗词:30919|运动:30920|口才:30922|其他:28994"),
        ("lang", "语种", "全部:|普通话:4487|英语:4486|日语:4488|其他:28932"),
        ("is_purchase", "资费", "全部:|免费:0|付费:2"),
    ),
    "16": (
        ("mode", "排序", SORT),
        ("year", "年份", YEARS),
        ("18061", "类型", "全部:|喜剧:1296|爱情:1297|动作:1298|奇幻:1299|惊悚:1300|悬疑:1301|青春:1302"),
        ("is_purchase", "资费", PAY),
    ),
}

_PLAIN_KEYS = {"mode", "year", "is_purchase"}


# ---------------------------------------------------------------------------
# 网络：宿主 self.net 优先，本机退回 urllib
# ---------------------------------------------------------------------------
_NET = None


def _bind_net(net):
    global _NET
    _NET = net


def _millis(seconds):
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return None
    return int(value * 1000) if value > 0 else None


def _http_text(url, headers=None, timeout=20):
    """取文本正文；宿主网络失败抛出异常，由调用方决定兜底。"""
    if _NET is not None:
        options = {"timeout": _millis(timeout), "callTimeout": _millis(timeout)}
        if headers:
            options["headers"] = dict(headers)
        response = _NET.req(url, options)
        if isinstance(response, dict) and response.get("error") is not None:
            raise RuntimeError(str(response.get("error")))
        content = response.get("content") if isinstance(response, dict) else ""
        if isinstance(content, (list, tuple)):
            content = bytes(content).decode("utf-8", errors="replace")
        return content or ""
    request = __import__("urllib.request").request
    req = request.Request(url, headers=dict(headers or {"User-Agent": UA}))
    with request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace")


def _run_budget(fn, timeout):
    """带总时限地跑一个可能很慢的外部请求；超时返回 None，绝不让详情页卡住。"""
    out = {}

    def _worker():
        try:
            out["v"] = fn()
        except Exception as exc:
            out["e"] = exc

    th = threading.Thread(target=_worker, daemon=True)
    th.start()
    th.join(timeout)
    return out.get("v")


def _api_json(url, headers=None, timeout=20):
    text = _http_text(url, headers or {"User-Agent": UA, "Referer": REFERER}, timeout)
    text = text.lstrip("\ufeff").strip()
    if not text:
        raise RuntimeError("接口返回空正文")
    try:
        return json.loads(text)
    except ValueError as exc:
        raise RuntimeError("接口响应不是 JSON") from exc


def _full(url):
    value = str(url or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        return "https:" + value
    return value.replace("http:", "https:", 1) if value.startswith("http:") else value


def _pic(url, size="390_520"):
    value = _full(url)
    if not value:
        return ""
    if size and value.lower().endswith(".jpg"):
        return value[:-4] + "_" + size + ".jpg?caplist=jpg,webp"
    return value


def _dump(value):
    """接口字段可能给字符串，也可能给整型；统一成字符串。"""
    return "" if value is None else str(value).strip()


def _values(spec):
    rows = []
    for chunk in str(spec).split("|"):
        if ":" not in chunk:
            continue
        name, value = chunk.rsplit(":", 1)
        rows.append({"n": name, "v": value})
    return rows


def _mark(item):
    channel = item.get("channelId")
    if channel in (2, 4, 7, 15):
        latest, count = item.get("latestOrder"), item.get("videoCount")
        if latest and count and latest >= count:
            return "%s集全" % count
        if count and latest:
            return "更新至%s/%s集" % (latest, count)
        if latest:
            return "更新至%s集" % latest
    if channel == 6:
        period = item.get("period")
        if period:
            return "%s期" % period
        if item.get("latestOrder"):
            return "更新至第%s期" % item["latestOrder"]
    return _dump(item.get("focus") or item.get("subtitle"))


def _vod(item):
    return {
        "vod_id": _dump(item.get("albumId") or item.get("id")),
        "vod_name": _dump(item.get("name") or item.get("albumTitle")),
        "vod_pic": _pic(item.get("imageUrl")),
        "vod_remarks": _mark(item),
        "vod_content": _dump(item.get("description") or item.get("focus")),
        "vod_year": _dump(item.get("year") or str(item.get("period") or "")[:4]),
    }


# ---------------------------------------------------------------------------
# AES-128-CBC 解密（只用于解析接口的 baidu.con 密文）
# ---------------------------------------------------------------------------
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
_INV_SBOX = [0] * 256
for _index, _value in enumerate(_SBOX):
    _INV_SBOX[_value] = _index
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _mul(a: int, b: int) -> int:
    result = 0
    for _ in range(8):
        if b & 1:
            result ^= a
        high = a & 0x80
        a = (a << 1) & 0xFF
        if high:
            a ^= 0x1B
        b >>= 1
    return result & 0xFF


def _expand_key(key: bytes) -> list[list[int]]:
    words = [list(key[i * 4 : i * 4 + 4]) for i in range(4)]
    for index in range(4, 44):
        temp = list(words[index - 1])
        if index % 4 == 0:
            temp = [temp[1], temp[2], temp[3], temp[0]]
            temp = [_SBOX[byte] for byte in temp]
            temp[0] ^= _RCON[index // 4 - 1]
        words.append([words[index - 4][i] ^ temp[i] for i in range(4)])
    return words


def _add_key(state, words, round_index):
    for column in range(4):
        for row in range(4):
            state[4 * column + row] ^= words[round_index * 4 + column][row]


def _inv_shift(state):
    origin = list(state)
    for row in range(1, 4):
        for column in range(4):
            state[row + 4 * column] = origin[row + 4 * ((column - row) % 4)]


def _inv_mix(state):
    for column in range(4):
        a0, a1, a2, a3 = state[4 * column : 4 * column + 4]
        state[4 * column] = _mul(a0, 14) ^ _mul(a1, 11) ^ _mul(a2, 13) ^ _mul(a3, 9)
        state[4 * column + 1] = _mul(a0, 9) ^ _mul(a1, 14) ^ _mul(a2, 11) ^ _mul(a3, 13)
        state[4 * column + 2] = _mul(a0, 13) ^ _mul(a1, 9) ^ _mul(a2, 14) ^ _mul(a3, 11)
        state[4 * column + 3] = _mul(a0, 11) ^ _mul(a1, 13) ^ _mul(a2, 9) ^ _mul(a3, 14)


def _decrypt_block(block, words):
    state = list(block)
    _add_key(state, words, 10)
    for round_index in range(9, 0, -1):
        _inv_shift(state)
        for index in range(16):
            state[index] = _INV_SBOX[state[index]]
        _add_key(state, words, round_index)
        _inv_mix(state)
    _inv_shift(state)
    for index in range(16):
        state[index] = _INV_SBOX[state[index]]
    _add_key(state, words, 0)
    return state


def _pure_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    words = _expand_key(key)
    out = bytearray()
    previous = list(iv)
    for offset in range(0, len(data), 16):
        block = list(data[offset : offset + 16])
        plain = _decrypt_block(block, words)
        out.extend(plain[index] ^ previous[index] for index in range(16))
        previous = block
    return bytes(out)


def _aes_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    """优先原生实现，宿主没有加密库时退回纯 Python。"""
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        return decryptor.update(data) + decryptor.finalize()
    except Exception:
        pass
    try:
        from Crypto.Cipher import AES

        return AES.new(key, AES.MODE_CBC, iv).decrypt(data)
    except Exception:
        pass
    return _pure_cbc_decrypt(key, iv, data)


def _unpad(data: bytes) -> bytes:
    if not data:
        return data
    last = data[-1]
    if 1 <= last <= 16 and last <= len(data) and data[-last:] == bytes([last]) * last:
        return data[:-last]
    return data


def _b64_bytes(value: str) -> bytes:
    text = re.sub(r"\s+", "", value or "")
    if not text:
        return b""
    text = text.replace("-", "+").replace("_", "/")
    if not re.fullmatch(r"[A-Za-z0-9+/]*={0,2}", text):
        return b""
    text += "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text)
    except Exception:
        return b""


def _find_url(value, depth=0):
    if not isinstance(value, dict) or depth > 4:
        return ""
    for key in ("url", "playUrl", "link"):
        candidate = value.get(key)
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return _find_url(value.get("data"), depth + 1)


def _resolve_body(body: str) -> str:
    """接口正文 → 播放地址：JSON 取 url；baidu.con 密文本地解包；否则当明文。"""
    text = (body or "").lstrip("\ufeff").strip()
    if not text:
        return ""
    candidate = text
    if text.startswith("{"):
        try:
            found = _find_url(json.loads(text))
            if found:
                candidate = found
        except ValueError:
            pass
    if candidate.startswith(PARSE_PREFIX):
        rest = candidate[len(PARSE_PREFIX) :]
        if len(rest) <= 16:
            return ""
        key = bytes(ord(char) & 0xFF for char in rest[:16])
        cipher = _b64_bytes(rest[16:])
        if not cipher or len(cipher) % 16:
            return ""
        try:
            plain = _unpad(_aes_cbc_decrypt(key, key, cipher)).decode("utf-8", errors="replace").strip()
        except Exception:
            return ""
        return plain if plain.startswith("http") else ""
    return candidate if candidate.startswith("http") else ""


_FINAL_CACHE = {}


MULTI_PREFIX = "aggm:"


def _encode_multi(tokens):
    body = base64.urlsafe_b64encode(json.dumps(tokens, ensure_ascii=False).encode("utf-8"))
    return MULTI_PREFIX + body.decode("ascii").rstrip("=")


def _decode_multi(token):
    body = str(token or "")
    if body.startswith(MULTI_PREFIX):
        body = body[len(MULTI_PREFIX):]
    body += "=" * (-len(body) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(body.encode("ascii")).decode("utf-8"))
    except Exception:
        return []
    return [str(x) for x in data] if isinstance(data, list) else []


def _label_by_line(flag):
    """线路名兜底清晰度：名字里写死的 4K/1080P 总比空白好。"""
    name = _dump(flag)
    bare = re.sub(r"【.*?】", "", name).strip()
    if bare.endswith("4K") or "4K蓝光" in bare:
        return "4K"
    if "4K" in name:
        return "4K"
    if "1080" in name:
        return "1080P"
    if "蓝光" in name or "原画" in name:
        return "1080P"
    return "高清"


def _probe(url, header=None, timeout=8):
    """探一眼地址：返回 (能取到, 是否需要 HLS 密钥)。404/空清单直接判死，不留给播放器。"""
    url = _dump(url)
    if not url:
        return False, False
    for headers in (dict(header or {}), {"User-Agent": UA}):
        headers.setdefault("User-Agent", UA)
        headers.setdefault("Referer", REFERER)
        try:
            import urllib.request as _u
            resp = _u.urlopen(_u.Request(url, headers=headers), timeout=timeout)
            data = resp.read(1000)
            resp.close()
        except Exception:
            continue
        text = data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else str(data)
        if "#EXTM3U" in text:
            return True, "#EXT-X-KEY" in text
        # 有些解析接口死了还回 HTTP 200 + 正文 "404"／"error"，这种必须判死
        if len(data) < 512 and re.search(r"(404|error|not found|invalid)", text, re.I):
            return False, False
        return bool(data), False
    return False, False


def _alive(url, header=None, timeout=8):
    return _probe(url, header, timeout)[0]


def _final_url(url, timeout=6):
    """解析接口给的多是无扩展名中转链，跟一跳拿到真正的 .m3u8，播放器才认格式。"""
    url = _dump(url)
    if not url or MEDIA_RE.search(url):
        return url
    cached = _FINAL_CACHE.get(url)
    if cached and cached[1] > time.time():
        return cached[0]
    final = url
    for headers in ({"User-Agent": UA, "Referer": REFERER}, {"User-Agent": UA}):
        try:
            import urllib.request as _u
            req = _u.Request(url, headers=headers)
            resp = _u.urlopen(req, timeout=timeout)
            got = str(resp.geturl() or "")
            resp.close()
            if got and got != url and MEDIA_RE.search(got.split("?")[0] + "?"):
                final = got
            break
        except Exception:
            continue
    _FINAL_CACHE[url] = (final, time.time() + 120)
    while len(_FINAL_CACHE) > 28:
        _FINAL_CACHE.pop(next(iter(_FINAL_CACHE)), None)
    return final


def _media_format(url: str) -> str:
    if re.search(r"\.m3u8?(?:[?#]|$)|mpegurl", url, re.I):
        return "hls"
    if re.search(r"\.mpd(?:[?#]|$)", url, re.I):
        return "mpd"
    return "mp4"


def _range_total(url, timeout=8):
    """用 Range 请求读 Content-Range 里的总字节数，用来估算单个分片大小。"""
    try:
        request = __import__("urllib.request").request
        req = request.Request(url, headers={"User-Agent": "", "Range": "bytes=0-1"})
        with request.urlopen(req, timeout=timeout) as resp:
            span = resp.headers.get("Content-Range") or ""
            resp.read(2)
        total = span.rsplit("/", 1)[-1]
        return int(total) if total.isdigit() else 0
    except Exception:
        return 0


def _quality_from_text(text: str, base: str = "") -> str:
    """从 m3u8 正文判定清晰度：主播放列表看分辨率／带宽，媒体列表按码率估算。"""
    if not text or "#EXTM3U" not in text:
        return ""
    # 爱奇艺分片 URL 里的 bid 就是官方档位，比按码率估算准得多
    bids = [int(x) for x in re.findall(r"\bbid=(\d+)", text)]
    if bids:
        best = max(bids)
        for floor, label in ((800, "4K"), (700, "2K"), (600, "1080P"), (500, "720P"),
                             (300, "高清"), (200, "标清")):
            if best >= floor:
                return label
    if "#EXT-X-STREAM-INF" in text:
        heights = [int(x) for x in re.findall(r"RESOLUTION=\d+x(\d+)", text)]
        bandwidth = [int(x) for x in re.findall(r"BANDWIDTH=(\d+)", text)]
        if heights:
            height = max(heights)
            if height >= 2160:
                return "4K"
            if height >= 1440:
                return "2K"
            if height >= 1080:
                return "1080P"
            if height >= 720:
                return "720P"
            if height >= 480:
                return "480P"
            return "标清"
        if bandwidth:
            mbps = max(bandwidth) / 1e6
            for label, threshold in QUALITY_MBPS:
                if mbps >= threshold:
                    return label
    durations = sum(float(x) for x in re.findall(r"#EXTINF:([\d.]+)", text))
    sizes = [int(x) for x in re.findall(r"contentlength=(\d+)", text)]
    if durations > 0 and sizes:
        mbps = sum(sizes) / durations * 8 / 1e6
        for label, threshold in QUALITY_MBPS:
            if mbps >= threshold:
                return label
    # 媒体列表没有 contentlength（第三方 CDN 常见）：抽前几个分片量实际体积
    if base:
        segs = [line.strip() for line in text.splitlines()
                if line.strip() and not line.startswith("#")]
        seg_durs = [float(x) for x in re.findall(r"#EXTINF:([\d.]+)", text)]
        total, dur = 0, 0.0
        for index, seg in enumerate(segs[:2]):
            absolute = urljoin(base, seg)
            size = _range_total(absolute)
            if size and index < len(seg_durs):
                total += size
                dur += seg_durs[index]
        if total and dur:
            mbps = total / dur * 8 / 1e6
            for label, threshold in QUALITY_MBPS:
                if mbps >= threshold:
                    return label
    return ""


def _m3u8_quality(url: str, timeout=10) -> str:
    """按 m3u8 实际内容判定清晰度。第三方 CDN 常校验 Referer，两种头都试一次。"""
    if not re.search(r"m3u8|\.m3u\b|/hls/", str(url), re.I):
        return ""
    for headers in ({"User-Agent": UA}, {"User-Agent": UA, "Referer": REFERER}, {"User-Agent": ""}):
        try:
            text = _http_text(url, headers, timeout)
        except Exception:
            continue
        label = _quality_from_text(text, url)
        if label:
            return label
    return ""


# ---------------------------------------------------------------------------
# 剧集 token：把播放页地址与 tvid 编进播放值，避免再请求一次详情
# ---------------------------------------------------------------------------
def _core_name(name):
    """把「同期影视剧：庆余年第二季」这类壳子标题压成可用于比对的片名。"""
    text = _dump(name)
    text = re.sub(r"^[^：:]{0,12}[：:]", "", text)
    text = re.sub(r"\s+|（.*?）|\(.*?\)|【.*?】|\[.*?\]", "", text)
    return text.strip().lower()


def _encode_token(url: str, tvid: str, fb: str = "") -> str:
    payload = {"u": url, "t": tvid}
    if fb:
        payload["fb"] = fb  # 备用线路 token：主线路解析不出来时自动切过去
    payload = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return TOKEN_PREFIX + base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")


def _decode_token(token: str):
    body = str(token or "")
    if body.startswith(TOKEN_PREFIX):
        body = body[len(TOKEN_PREFIX) :]
    body += "=" * (-len(body) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(body.encode("ascii")).decode("utf-8"))
    except Exception:
        return "", "", ""
    if not isinstance(payload, dict):
        return "", "", ""
    return _dump(payload.get("u")), _dump(payload.get("t")), _dump(payload.get("fb"))


def _episode_name(item, index):
    title = _PLACEHOLDER.sub(" ", _dump(item.get("title") or ""))
    title = re.sub(r"\s+", " ", title).strip()
    if len(title) > 42:
        title = title[:42] + "…"
    order = "%02d" % int(item.get("order") or index + 1)
    return ("%s %s" % (order, title)).strip()


# ---------------------------------------------------------------------------
# 聚合 4K 线路：华谊影视 / 山楂4K 自带 4K、蓝光线路，按片名挂到爱奇艺详情
# （两家接口只服务站内条目，不能直接喂爱奇艺地址，所以按片名找同名片再借线）
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# 影探 4K 云线路：爱奇艺自有解析免登录只到 1080（4K 是会员独享 H265），
# 影探站内同名片自带的「4K(联通云/天翼云/移动云)」是云盘 4K 原件，
# 按片名借过来，播放时经 4K 换链通道（parsesId=6）换出真 3840 直链。
# ---------------------------------------------------------------------------
YTC_HOST = "http://cms.lyyytv.cn"
YTC_UA = "okhttp/4.12.0"
YTC_KEY = "wP5bvxoc3yv7FoBQENFZuAF0EUYr4LTy"
YTC_TOKEN = "ytc:"
YTC_TTL = 600.0
YTC_LINES_CACHE = {}
YTC_DEAD = ("ym4kjx.lyyytv.cn",)


def _ytc_json(path, params, timeout=8):
    url = YTC_HOST + "/api.php/app/" + path + "?" + urlencode(params)
    try:
        raw = _http_text(url, {"User-Agent": YTC_UA}, timeout)
    except Exception:
        return None
    text = raw if isinstance(raw, str) else ""
    i, j = text.find("{"), text.find("[")
    if i < 0 and j < 0:
        return None
    text = text[j:] if (i < 0 or (j >= 0 and j < i)) else text[i:]
    try:
        return json.loads(text)
    except Exception:
        return None


def _ytc_decrypt(value):
    body = _dump(value)
    if not body.startswith("lvdou+"):
        return body
    try:
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import unpad
    except Exception:
        return ""
    cipher_b64 = body[6:]
    try:
        raw = base64.b64decode(cipher_b64 + "=" * (-len(cipher_b64) % 4))
        key = YTC_KEY[:16].encode("utf-8")
        iv = YTC_KEY[16:32].encode("utf-8") if len(YTC_KEY) >= 32 else key
        plain = unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(raw), 16)
        result = plain.decode("utf-8", "replace").strip()
        return result if result.startswith("http") else ""
    except Exception:
        return ""


def _ytc_sources(name):
    name = _dump(name)
    if not name:
        return []
    cached = YTC_LINES_CACHE.get(name)
    if cached and cached[0] > time.time():
        return cached[1]
    target = re.sub(r"[\s《》〈〉（）()\[\]【】·・:：,，.。!！?？\-—_、|]+", "", name)
    found = _ytc_json("search", {"text": target or name, "pg": "1"}) or {}
    if not found.get("list"):
        found = _ytc_json("search", {"text": name, "pg": "1"}) or {}
    best, best_score = "", 9
    for row in found.get("list") or []:
        title = _dump(row.get("vod_name"))
        key = re.sub(r"[\s《》〈〉（）()\[\]【】·・:：,，.。!！?？\-—_、|]+", "", title)
        # 副标题差异：动画版/剧场版/剧版/第二季 这些按后缀剥掉再比，避免「苍兰诀」挂到「苍兰诀动画版」
        key_bare = re.sub(r"(动画版|剧场版|剧版|电视剧|第[一二三四五六七八九十0-9]+季|第二季|第一季)$", "", key)
        is_cartoon = "动画" in key and "动画" not in target
        if title == name or key == target or key_bare == target:
            score = 0
        elif key_bare and target and key_bare in target:
            score = 1
        elif key_bare and target and target in key_bare:
            score = 1
        else:
            score = 3
        if is_cartoon:
            score += 2
        if score < best_score:
            best, best_score = _dump(row.get("vod_id")), score
        if score == 0:
            break
    sources = []
    if best:
        detail = _ytc_json("video_detail", {"id": best}) or {}
        sources = ((detail.get("data") or {}).get("vod_url_with_player") or [])
        sources = [x for x in sources if isinstance(x, dict)]
    YTC_LINES_CACHE[name] = (time.time() + YTC_TTL, sources)
    while len(YTC_LINES_CACHE) > 24:
        YTC_LINES_CACHE.pop(next(iter(YTC_LINES_CACHE)), None)
    return sources


def _ytc_collect(name):
    """按片名把影探的 4K 云线路搬成 ytc: 线路（每集一个换链页）。"""
    sources = _ytc_sources(name)
    if not sources:
        return [], []
    froms, urls = [], []
    for index, src in enumerate(sources):
        code = _dump(src.get("code"))
        label = _dump(src.get("name")) or code or ("4K云%d" % (index + 1))
        if "4K" not in (code + label):
            continue
        if not any(cloud in label for cloud in ("移动云", "联通云", "天翼云")):
            continue
        parts = []
        for entry in _dump(src.get("url")).split("#"):
            sep = entry.find("$")
            if sep <= 0:
                continue
            ep_name = _dump(entry[:sep])[:24] or "正片"
            value = _ytc_decrypt(entry[sep + 1:])
            if not value or not any(dead in value for dead in YTC_DEAD):
                continue
            parts.append("%s$%s%s" % (ep_name, YTC_TOKEN, value))
        if not parts:
            continue
        froms.append("4K·%s" % label.replace("$", " "))
        urls.append("#".join(parts))
    return froms, urls


def _ytc_resolve(page):
    page = _dump(page)
    if not page.startswith("http"):
        return ""
    api = PARSE_API + "?parsesId=6&appid=" + PARSE_APPID + "&videoUrl=" + quote(page, safe="")
    try:
        body = _http_text(api, {"User-Agent": YTC_UA}, 10)
    except Exception:
        return ""
    found = _resolve_body(body)
    return found if found.startswith("http") else ""

AGG_TOKEN = "agg:"
XM_HOST = "https://www.xmfyy.com/"
XM_TOKEN = "xm:"
XM_TTL = 3600

def _xm_token(info):
    return XM_TOKEN + base64.urlsafe_b64encode(
        json.dumps(info, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")


def _xm_from_token(token):
    body = str(token or "")
    if body.startswith(XM_TOKEN):
        body = body[len(XM_TOKEN):]
    body += "=" * (-len(body) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(body.encode("ascii")).decode("utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}
AGG_UA = "okhttp/3.12.1"
AGG_TTL = 600

HY_HOST = "http://43.240.158.154:18004"
HY_PUB1 = "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCr8SzZhjYy+rsya1K09t8d2K50pWFoBkgUqMpKOiW+3IEVKd4eTdvg9RSOjQ82kypL6R9BnsmrS1V8s4PVDwjQbUtYhTPPC9Hz16qY7rpD6m0d2vr09/UpWQ5uOy9PR0QTrsioveZ+DIe9jc3C+zBCu/kZSY/R8stwJoiitki3gwIDAQAB"
HY_NATIVE_K = b"ed5fdsgucxumegqa"
HY_SAFE = b"OC1A06E197EF10CF3F6058CA7A803B5E"
HY_PW_SAFE = b"11GK2we32144LO&hilUITB)FMd1khdaF"
HY_CERT_MD5 = "089C68CF7E7F6A5A29790CC656EB7126"
HY_CERT_SHA1 = "7E1141ECF197A3A7FD9A41900F8C638A12BA102F"
HY_PKG = "com.lxf.sncgtzxyx"
HY_VC = "6001"

SZ_BASE = "http://43.248.128.122:578"
SZ_UA = "Mozilla/5.0 (Linux; Android 12) okhttp/3.12.1"
SZ_REF = "https://www.google.com/"
SZ_USER = "sukeke"
SZ_PASS = "sukeke.1"
SZ_DID = "de94cd65-a825-4972-adf9-7dbece13e9f1"
SZ_TTL = 480

_AGG_STATE = {"hy": None, "sz": None}


def _http_bytes(url, data=None, headers=None, timeout=15):
    """二进制请求：宿主走 self.net（buffer=1 取字节），本机走 urllib。"""
    if _NET is not None:
        options = {"timeout": _millis(timeout), "callTimeout": _millis(timeout), "buffer": 1}
        if headers:
            options["headers"] = dict(headers)
        if data is not None:
            options["method"] = "POST"
            options["body"] = list(data) if isinstance(data, (bytes, bytearray)) else data
        response = _NET.req(url, options)
        if isinstance(response, dict) and response.get("error") is not None:
            raise RuntimeError(str(response.get("error")))
        content = response.get("content") if isinstance(response, dict) else b""
        if isinstance(content, (bytes, bytearray)):
            return bytes(content)
        if isinstance(content, (list, tuple)):
            return bytes(content)
        return str(content or "").encode("utf-8")
    request = __import__("urllib.request").request
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = request.Request(url, data=data, headers=h,
                          method="POST" if data is not None else "GET")
    with request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_json_post(url, data=None, headers=None, timeout=15):
    text = _http_bytes(url, data, headers, timeout).decode("utf-8", "replace")
    i, j = text.find("{"), text.find("[")
    if i < 0 and j < 0:
        return None
    text = text[j:] if (i < 0 or (j >= 0 and j < i)) else text[i:]
    try:
        return json.loads(text)
    except Exception:
        return None


def _agg_b64_url(seg):
    text = str(seg or "").replace("-", "+").replace("_", "/")
    text += "=" * (-len(text) % 4)
    return base64.b64decode(text)


def _agg_token(info):
    payload = json.dumps(info, ensure_ascii=False, separators=(",", ":"))
    return AGG_TOKEN + base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")


def _agg_from_token(token):
    body = str(token or "")
    if body.startswith(AGG_TOKEN):
        body = body[len(AGG_TOKEN):]
    body += "=" * (-len(body) % 4)
    try:
        info = json.loads(base64.urlsafe_b64decode(body.encode("ascii")).decode("utf-8"))
    except Exception:
        return None
    return info if isinstance(info, dict) else None


# ---------------- AES 加密（华谊签名用，支持 128/192/256 位密钥） ----------------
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


# ---------------- 华谊影视 ----------------
class _HuayiSource(object):
    def __init__(self):
        self.udid = hashlib.md5(str(time.time()).encode()).hexdigest()[:16].upper()
        self.token = ""
        self.rsa2 = ""
        blob = _pad((HY_CERT_MD5 + "######" + HY_CERT_SHA1 + "~~~~~~" + HY_PKG + ">>>+++" + HY_VC).encode())
        text = base64.b64encode(_aes_ecb_encrypt(HY_PW_SAFE, blob)).decode()
        text = base64.b64encode(text.encode()).decode()
        self.safecode = (text[:16] + text[-16:]).upper().encode()

    def _call(self, path, body=None, headers=None, timeout=20):
        return _http_bytes(HY_HOST + path, body, headers, timeout)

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


# ---------------- 山楂4K ----------------
class _ShanzhaSource(object):
    def __init__(self):
        self.jwt = ""
        self.sid = ""
        self.stamp = 0.0

    def _headers(self, extra=None, auth=True):
        headers = {"User-Agent": SZ_UA, "Referer": SZ_REF}
        if auth and self.jwt:
            headers["Authorization"] = "Bearer " + self.jwt
        if auth and self.sid:
            headers["X-Session-Id"] = self.sid
        if extra:
            headers.update(extra)
        return headers

    def _get(self, path, query=""):
        url = SZ_BASE + path
        if query:
            url += ("&" if "?" in path else "?") + query
        return _http_json_post(url, None, self._headers(), 8)

    def _post(self, path, payload):
        return _http_json_post(SZ_BASE + path,
                               json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                               self._headers({"Content-Type": "application/json"}), 8)

    def session(self, force=False):
        if not force and self.jwt and self.sid and time.time() - self.stamp < SZ_TTL:
            return
        login = self._post("/api/v1/user/login",
                           {"Username": SZ_USER, "Password": SZ_PASS, "device_id": SZ_DID})
        if not login or login.get("code") != 1:
            raise RuntimeError("山楂4K 登录失败")
        jwt = str((login.get("data") or {}).get("token") or "")
        challenge = self._get("/api/v1/security/challenge")
        cd = (challenge or {}).get("data") or {}
        payload = {"challenge": cd.get("challenge"), "challenge_id": cd.get("challenge_id"),
                   "device_id": SZ_DID, "token": jwt, "client_token": "",
                   "timestamp": int(time.time()),
                   "nonce": "".join(random.choice("0123456789abcdef") for _ in range(32)),
                   "username": SZ_USER, "password": SZ_PASS,
                   "sign": "s", "signature": "s", "app_id": "1", "app_key": "1",
                   "app_version": "1.0", "version": "1", "platform": "android",
                   "device": "android", "version_code": 1, "uid": "1", "source_id": "1",
                   "site_id": "1", "type": "1"}
        init = _http_json_post(SZ_BASE + "/api/v1/security/init",
                               json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                               self._headers({"Content-Type": "application/json"}, auth=False), 8)
        if not init or init.get("code") != 1:
            raise RuntimeError("山楂4K 握手失败")
        self.jwt = jwt
        self.sid = str((init.get("data") or {}).get("session_id") or "")
        self.stamp = time.time()

    def api(self, path, query=""):
        self.session()
        result = self._get(path, query)
        if not result or result.get("code") != 1:
            self.session(force=True)
            result = self._get(path, query)
        if not result or result.get("code") != 1:
            raise RuntimeError("山楂4K 接口失败")
        return result

    def search(self, keyword):
        data = (self.api("/api/v1/search", "wd=" + quote(str(keyword)) + "&page=1") or {}).get("data") or {}
        return [(str(item.get("vod_id")), str(item.get("vod_name"))) for item in (data.get("hits") or [])]

    def detail(self, vid):
        result = self.api("/api/v1/video/detail", "id=" + quote(str(vid)))
        info = (result.get("data") or {}).get("vod_info") or {}
        lines = []
        for line in (info.get("vod_url_with_player") or []):
            name = str(line.get("name") or line.get("code") or "")
            eps = []
            for index, seg in enumerate(str(line.get("url") or "").split("#")):
                seg = seg.strip()
                if not seg:
                    continue
                split = seg.find("$")
                episode, ticket = (seg[:split], seg[split + 1:]) if split >= 0 else (seg, "")
                eps.append({"name": episode or ("第%d集" % (index + 1)), "tk": ticket})
            lines.append({"name": name, "eps": eps})
        return str(info.get("vod_name") or ""), lines

    def resolve(self, ticket):
        token = str(ticket or "")
        if token.startswith("DIRECT:"):
            return token[7:]
        result = self._post("/api/v1/vod/ticket", {"token": token})
        if not result or result.get("code") != 1:
            raise RuntimeError("山楂4K 换票失败")
        raw = str((result.get("data") or {}).get("ticket") or "")
        payload = json.loads(_agg_b64_url(raw.split(".")[0]).decode("utf-8", "ignore"))
        data = payload.get("data") or {}
        api = str(data.get("parse_api") or "").replace("\\u00026", "&")
        target = str(data.get("url") or "")
        if api.startswith("/"):
            request_url = SZ_BASE + api + quote(target, safe="")
        elif "{md5}" in api:
            request_url = api.replace("{md5}", target)
        else:
            request_url = api + quote(target, safe="")
        found = _http_json_post(request_url, None, self._headers(), 10)
        if isinstance(found, dict) and str(found.get("url") or ""):
            return str(found["url"])
        raise RuntimeError("山楂4K 解析未返回地址")


# ---------------- 聚合装配 ----------------
_AGG_NOISE = re.compile(r"[《》〈〉()（）\[\]【】:：·,，、!！?？'\"“”‘’\s]")


def _agg_norm(name):
    return _AGG_NOISE.sub("", str(name or "")).lower()


def _agg_rank(name):
    low = str(name or "").lower()
    if "4k" in low or "2160" in low or "杜比" in low:
        return 10
    if "蓝光" in low:
        return 20
    if "超清" in low or "臻彩" in low or "hdr" in low:
        return 30
    if "1080" in low:
        return 40
    if "720" in low or "高清" in low:
        return 60
    return 50


def _agg_match(name, hits):
    """按片名挑同名片：先找完全同名，再允许包含关系但长度接近。"""
    target = _agg_norm(name)
    if not target:
        return ""
    best, best_score = "", 0.0
    for vid, title in hits:
        other = _agg_norm(title)
        if not other:
            continue
        if other == target:
            return vid
        if target in other or other in target:
            score = min(len(target), len(other)) / float(max(len(target), len(other)))
            if score >= 0.82 and score > best_score:
                best, best_score = vid, score
    return best


def _agg_pick_lines(lines, limit=3):
    """只留有 4K／蓝光味道的线路，最多三条，按清晰度排。"""
    scored = []
    for line in lines or []:
        name = str(line.get("name") or "")
        eps = line.get("eps") or []
        if not eps:
            continue
        scored.append((_agg_rank(name), name, eps))
    scored.sort(key=lambda item: item[0])
    picked = [item for item in scored if item[0] <= 40][:limit]
    if not picked and scored:
        picked = scored[:1]
    return picked


def _agg_get(kind):
    cache = _AGG_STATE.get(kind)
    if cache is None:
        cache = _HuayiSource() if kind == "hy" else _ShanzhaSource()
        _AGG_STATE[kind] = cache
    return cache


def _agg_reset(kind):
    _AGG_STATE[kind] = None


class Spider(BaseSpider):
    def __init__(self):
        self.parse_api = ""
        self.parse_api2 = ""
        self.parse_4k = ""
        self.parse_4k2 = ""
        self.parse_cache = {}
        self.quality_cache = {}
        self.agg_on = True
        self.agg_cache = {}

    # ---------------- 生命周期 ----------------
    def init(self, extend=""):
        # 绑定宿主网络；ext 可带自定义解析接口：
        # {"parse": "https://xxx/api?url={url}", "parse2": "...",
        #  "parse4k": "https://xxx/4k?url={url}", "parse4k2": "...",
        #  "bid": "600", "bid4k": "800"}
        try:
            _bind_net(getattr(self, "net", None))
        except Exception:
            pass
        if isinstance(extend, str) and extend.strip():
            try:
                options = json.loads(extend)
            except ValueError:
                options = None
            if isinstance(options, dict):
                self.parse_api = _dump(options.get("parse"))
                self.parse_api2 = _dump(options.get("parse2"))
                self.parse_4k = _dump(options.get("parse4k") or options.get("parse_4k"))
                self.parse_4k2 = _dump(options.get("parse4k2") or options.get("parse_4k2"))
                self.parse_bid = _dump(options.get("bid"))
                self.parse_bid4k = _dump(options.get("bid4k") or options.get("bid_4k"))
                flag = _dump(options.get("agg4k") or options.get("agg") or "1").lower()
                self.agg_on = flag not in ("0", "off", "false", "no")
        return None

    def destroy(self):
        self.parse_cache.clear()
        self.quality_cache.clear()

    def getName(self):
        return "爱奇艺"

    def isVideoFormat(self, url):
        return bool(MEDIA_RE.search(str(url or "")))

    def manualVideoCheck(self):
        return False

    # ---------------- 首页与分类 ----------------
    def homeContent(self, filter):
        classes = [{"type_id": cid, "type_name": name} for cid, name in CHANNELS]
        filters = {}
        for cid, _name in CHANNELS:
            rows = FILTERS.get(cid)
            if not rows:
                continue
            filters[cid] = [
                {"key": key, "name": name, "value": _values(spec)}
                for key, name, spec in rows
            ]
        return {"class": classes, "filters": filters}

    def _list_url(self, tid, page, extend):
        channel, data_type, cats = tid, 1, []
        if tid == "16":
            channel = "1"
            cats.append("27401")
        if tid == "5":
            data_type = 2
        mode = _dump(extend.get("mode"))
        if tid == "15" and not mode:
            mode = "11"
        for key, value in extend.items():
            if key in _PLAIN_KEYS or not value:
                continue
            cats.append(_dump(value))
        year = _dump(extend.get("year"))
        pay = _dump(extend.get("is_purchase"))
        return (
            "%s?channel_id=%s&data_type=%d&mode=%s&page_id=%d&ret_num=48"
            "&is_purchase=%s&market_release_date_level=%s&three_category_id=%s"
            % (API_LIST, channel, data_type, quote(mode), int(page), quote(pay), quote(year), quote(",".join(cats)))
        )

    def homeVideoContent(self):
        try:
            cs = (self.homeContent(False).get('class') or [])
            tid = ''
            for c in cs:
                if c.get('type_name') in ('电视剧', '电视'):
                    tid = c.get('type_id') or ''
                    break
            if not tid:
                tid = (cs[1].get('type_id') if len(cs) > 1
                       else (cs[0].get('type_id') if cs else ''))
            if not tid:
                return {'list': []}
            r = self.categoryContent(tid, '1', False, {})
            return {'list': (r.get('list') or [])[:30]}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        tid = _dump(tid) or "1"
        page = max(1, int(pg)) if str(pg or "").strip().isdigit() else 1
        ext = {}
        if isinstance(extend, dict):
            ext = dict(extend)
        elif isinstance(extend, str) and extend.strip():
            try:
                parsed = json.loads(extend)
            except ValueError:
                parsed = {}
            if isinstance(parsed, dict):
                ext = parsed
        if tid not in CHANNEL_NAME:
            tid = "1"
        url = self._list_url(tid, page, ext)
        data = _api_json(url).get("data") or {}
        rows = data.get("list") or []
        if not rows and len([key for key in ext if key not in _PLAIN_KEYS and ext[key]]) > 1:
            # 多个二级分类并发时上游常返回空，退化成只带第一个类型再取一次
            first = [key for key in ext if key not in _PLAIN_KEYS and ext[key]][0]
            slim = {key: ext[key] for key in ("mode", "year", "is_purchase") if ext.get(key)}
            slim[first] = ext[first]
            data = _api_json(self._list_url(tid, page, slim)).get("data") or {}
            rows = data.get("list") or []
        total = data.get("total") if isinstance(data.get("total"), int) else 0
        pagecount = max(1, (total + 47) // 48) if total else (page + 1)
        return {
            "page": page,
            "pagecount": min(pagecount, 200),
            "limit": len(rows),
            "total": total or len(rows),
            "list": [_vod(item) for item in rows if isinstance(item, dict)],
        }

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick=False, pg="1"):
        keyword = _dump(key) or "热门"
        page = max(1, int(pg)) if str(pg or "").strip().isdigit() else 1
        url = "%s?if=html5&key=%s&pageNum=%d&pos=1&pageSize=24&site=iqiyi" % (
            API_SEARCH, quote(keyword), page,
        )
        try:
            payload = _api_json(url, {"User-Agent": UA, "Referer": REFERER})
        except Exception:
            payload = {}
        docs = ((payload.get("data") or {}).get("docinfos")) or []
        items = []
        for row in docs:
            info = row.get("albumDocInfo") if isinstance(row, dict) else None
            if not isinstance(info, dict):
                continue
            if info.get("siteId") and info.get("siteId") != "iqiyi":
                continue
            album_id = _dump(info.get("albumId"))
            if not album_id:
                match = re.search(r"/(\d{6,})", _dump(info.get("albumLink")))
                album_id = match.group(1) if match else ""
            if not album_id:
                continue
            remark = _dump(info.get("tvFocus") or info.get("channel")).split(",")[0]
            items.append(
                {
                    "vod_id": album_id,
                    "vod_name": re.sub(r"<[^>]+>", "", _dump(info.get("albumTitle"))),
                    "vod_pic": _pic(info.get("albumVImage") or info.get("albumPainting") or info.get("albumImg")),
                    "vod_remarks": remark,
                    "vod_content": "",
                }
            )
        total = (payload.get("data") or {}).get("total") or 0
        try:
            total = int(total)
        except (TypeError, ValueError):
            total = 0
        return {
            "page": page,
            "pagecount": max(page, (total + 23) // 24) if total else (page + 1 if items else page),
            "limit": len(items),
            "total": total or len(items),
            "list": items,
        }

    # ---------------- 详情与剧集 ----------------
    def _album_eps(self, album_id, pages=6):
        rows, total = [], 0
        for page in range(1, pages + 1):
            url = "%s?aid=%s&size=200&page=%d" % (API_EPS, quote(album_id), page)
            data = _api_json(url).get("data") or {}
            batch = data.get("epsodelist") or []
            if page == 1:
                total = int(data.get("total") or len(batch))
            rows.extend(batch)
            if len(rows) >= total or not batch:
                break
        return rows

    def _variety_eps(self, album_id, period):
        try:
            year = int(str(period or "")[:4])
        except ValueError:
            year = time.gmtime().tm_year
        years = [year - offset for offset in range(7)]
        url = "%s?cid=6&sourceid=%s&timelist=%s" % (
            API_VARIETY, quote(album_id), quote(",".join(str(item) for item in years)),
        )
        data = _api_json(url).get("data") or {}
        rows = []
        for value in years:
            batch = data.get(str(value)) or []
            if isinstance(batch, list):
                rows.extend(item for item in batch if isinstance(item, dict))
        return rows

    def _normalize_eps(self, raw, fallback=None):
        items = []
        for index, item in enumerate(raw or []):
            if not isinstance(item, dict):
                continue
            tvid = _dump(item.get("tvId") or item.get("tvid"))
            url = _full(item.get("playUrl") or item.get("url"))
            title = _dump(item.get("shortTitle") or item.get("name") or item.get("period"))
            if not url and fallback and index == 0:
                url = _full(fallback.get("playUrl") or fallback.get("url"))
            if not url and tvid:
                # VIP 集没有 playUrl，但解析接口认剧集页地址，用 tvId 拼一个
                url = "https://www.iqiyi.com/v_%s.html" % tvid
            if not url:
                continue
            items.append(
                {
                    "order": int(item.get("order") or index + 1),
                    "title": title or ("第%d集" % (index + 1)),
                    "sub": _dump(item.get("subtitle") or item.get("focus") or item.get("period")),
                    "url": url,
                    "tvid": tvid,
                    "vip": item.get("payMark") == 1,
                }
            )
        return items

    def _borrow_eps_by_name(self, name, album_id):
        """条目本身没有可播集时，用同名搜索结果里集数最全的专辑补上。"""
        """条目本身没有可播集时，用同名搜索结果里集数最全的专辑补上。"""
        name = _dump(name)
        if not name:
            return []
        try:
            found = self.searchContent(name, False, 1).get("list") or []
        except Exception:
            return []
        for item in found[:6]:
            other = _dump(item.get("vod_id"))
            if not other or other == _dump(album_id):
                continue
            try:
                detail = _api_json("%s%s?agent_type=1&authcookie=&subkey=%s&subscribe=1"
                                   % (API_DETAIL, quote(other), quote(other))).get("data") or {}
            except Exception:
                continue
            other_name = _dump(detail.get("name"))
            if not other_name:
                continue
            core = _core_name(name)
            if not _core_name(other_name).startswith(core) and core not in _core_name(other_name):
                continue
            aid = _dump(detail.get("albumId") or detail.get("qipuId"))
            if not aid:
                continue
            try:
                eps = _run_budget(lambda: self._normalize_eps(self._album_eps(aid)), _bd(3.5)) or []
            except Exception:
                eps = []
            if eps:
                return eps
        return []

    def detailContent(self, ids):
        album_id = _dump(ids[0] if isinstance(ids, (list, tuple)) else ids)
        album_id = re.sub(r"^iq-v1:", "", album_id)
        if not album_id:
            return {"list": []}
        # 2026-12-19：爱奇艺这一步内部会发几十个请求，串起来能到 17 秒以上，
        # 壳等不及就一直停在「加载详情」。这里给整段一个 9 秒总预算，
        # 各步骤按剩余时间走，超时就少挂一条线，绝不再拖住详情页。
        _t_end = time.time() + 9.0

        def _bd(sec):
            return max(0.6, min(sec, _t_end - time.time()))
        detail = _api_json("%s%s?agent_type=1&authcookie=&subkey=%s&subscribe=1"
                           % (API_DETAIL, quote(album_id), quote(album_id)), timeout=5).get("data") or {}
        if not detail:
            return {"list": []}
        cid = detail.get("channelId")
        aid = _dump(detail.get("albumId") or detail.get("qipuId"))
        single = [{"order": 1, "title": "正片", "url": _full(detail.get("playUrl")),
                   "tvid": _dump(detail.get("tvId") or detail.get("tvid"))}]
        eps = []
        if aid:
            if cid in (1, 5, 16):
                try:
                    eps = _run_budget(lambda: self._normalize_eps(self._album_eps(aid)), _bd(3.5)) or []
                except Exception:
                    eps = []
                if len(eps) <= 1:
                    eps = self._normalize_eps(single)
            elif cid == 6:
                try:
                    eps = _run_budget(lambda: self._normalize_eps(self._variety_eps(aid, detail.get("period"))), _bd(3.5)) or []
                except Exception:
                    eps = []
                if not eps:
                    try:
                        eps = _run_budget(lambda: self._normalize_eps(self._album_eps(aid)), _bd(3.5)) or []
                    except Exception:
                        eps = []
            else:
                try:
                    eps = _run_budget(lambda: self._normalize_eps(self._album_eps(aid)), _bd(3.5)) or []
                except Exception:
                    eps = []
                if not eps:
                    eps = self._normalize_eps(single)
        if not eps:
            eps = self._normalize_eps(single)
        if not eps:
            # 有些条目是「合集/同期影视剧」壳子，本身 0 集，按片名去找同名正片专辑借集数
            eps = _run_budget(lambda: self._borrow_eps_by_name(_dump(detail.get("name")), album_id), _bd(3.0)) or []
        people = []
        for group in ("main_charactor", "director"):
            for person in ((detail.get("people") or {}).get(group) or []):
                name = _dump(person.get("name")) if isinstance(person, dict) else ""
                if name and name not in people:
                    people.append(name)
        if not eps and aid:
            # 连一集都没有时给个专辑页，交给壳的嗅探/解析再试，避免列表里出现空白集
            eps = [{"order": 1, "title": "正片", "url": "https://www.iqiyi.com/a_%s.html" % aid,
                    "tvid": "", "vip": False}]
        # 2026-12-19：原来「补线路」三步（聚合/小蜜蜂/山楂）串行跑，每步都是外网搜索，
        # 一部剧能把详情页拖到一分钟。改成三路并发、总预算 5 秒，超时的线路直接不挂——
        # 先把详情页给出去，比凑满线路重要。
        _agg_from, _agg_url = [], []
        _back_from, _back_url = [], []
        try:
            from concurrent.futures import ThreadPoolExecutor, wait as _fwait
            _nm0 = _dump(detail.get("name"))
            _ex = ThreadPoolExecutor(max_workers=3)
            _f_agg = _ex.submit(self._agg_collect, _nm0)
            _f_xm = _ex.submit(self._xm_collect, _nm0)
            _f_ytc = _ex.submit(_ytc_collect, _nm0)
            _fwait([_f_agg, _f_xm, _f_ytc], timeout=_bd(3.0))

            def _take(f, dflt=(None, [])):
                try:
                    if not f.done() or f.exception() is not None:
                        return dflt
                    v = f.result()
                    return v if isinstance(v, tuple) and len(v) == 2 else dflt
                except Exception:
                    return dflt

            _agg_from, _agg_url = _take(_f_agg, ([], []))
            _back_from, _back_url = _take(_f_xm, ([], []))
            _ytc_from, _ytc_url = _take(_f_ytc, ([], []))
            _ex.shutdown(wait=False)
        except Exception:
            _ytc_from, _ytc_url = [], []
        backfill = []
        for art in _agg_url:
            backfill.append([part for part in str(art).split("#") if "$" in part])
        play_url = "#".join(
            "%s$%s" % (_episode_name({"title": item["title"], "order": item["order"]}, index),
                       _encode_token(item["url"], item["tvid"],
                                     "||".join(arts[index].split("$")[-1] for arts in backfill
                                               if index < len(arts))))
            for index, item in enumerate(eps)
        )
        vod_name = _dump(detail.get("name"))
        # 线路来源：山楂／华谊／小蜜蜂。爱奇艺官方线路不再挂（那条常给伪地址），
        # 只有在一条第三方线路都没搜到时才回退，避免整部片没有可播线路。
        # 小蜜蜂/山楂两条线已在上面并发拿过（5 秒预算），这里不再串行重跑
        _xm_from, _xm_url = _back_from, _back_url
        src_from = list(_ytc_from) + list(_agg_from) + list(_xm_from)
        src_url = list(_ytc_url) + list(_agg_url) + list(_xm_url)
        # 单独挂一条「爱奇艺·4K云」：取影探 4K 云原件里最靠前的一条（联通云>天翼云>移动云），
        # 和 4K·xxx 那几条并存，方便一眼选到真 4K
        if "爱奇艺·4K云" not in src_from:
            for want in ("4K·联通云", "4K·天翼云", "4K·移动云"):
                if want in src_from:
                    idx = src_from.index(want)
                    src_from.append("爱奇艺·4K云")
                    src_url.append(src_url[idx])
                    break
        froms, arts = [], []
        if src_from:
            def _rank(name):
                bare = re.sub(r"【.*?】", "", _dump(name)).strip()
                if bare == "爱奇艺·4K云":
                    return -1
                if bare.startswith("4K·"):
                    return 0  # 影探 4K 云线路：实测真 3840，压过华谊那条「蓝光4K」(实际 1080)
                if bare.endswith("·4K"):
                    return 0  # 「山楂·4K」这类是实测真 3840 的档，放最前
                if bare.endswith("4K") and "推荐" not in name:
                    return 1
                if re.search(r"(4K|蓝光4K)", name):
                    return 2
                if "1080" in name or "蓝光" in name:
                    return 3
                return 4

            order = sorted(range(len(src_from)), key=lambda i: (_rank(src_from[i]), i))
            eps_of = {i: [p for p in str(src_url[i]).split("#") if "$" in p] for i in order}
            iq_eps = [part for part in str(play_url).split("#") if "$" in part]
            for pos, i in enumerate(order):
                froms.append(src_from[i])
                if pos == 0:
                    # 默认线：每集把其它线路串成一条链（死了自动换线），最后兜底爱奇艺解析
                    merged = []
                    for index, item in enumerate(eps):
                        chain = []
                        for j in order:
                            if index < len(eps_of[j]):
                                chain.append(eps_of[j][index].split("$")[-1])
                        if index < len(iq_eps):
                            chain.append(iq_eps[index].split("$")[-1])
                        merged.append("%s$%s" % (_episode_name(item, index), _encode_multi(chain)))
                    arts.append("#".join(merged))
                else:
                    arts.append(src_url[i])
        else:
            froms, arts = [PLAY_FROM_4K, PLAY_FROM], [play_url, play_url]
        return {
            "list": [
                {
                    "vod_id": album_id,
                    "vod_name": _dump(detail.get("name")),
                    "vod_pic": _pic(detail.get("imageUrl"), "579_772"),
                    "vod_year": _dump(detail.get("year") or str(detail.get("period") or "")[:4]),
                    "vod_area": "",
                    "vod_actor": ",".join(people[:14]),
                    "vod_director": "",
                    "vod_content": _dump(detail.get("description") or detail.get("focus")),
                    "vod_remarks": _mark(detail),
                    "vod_play_from": "$$$".join(froms),
                    "vod_play_url": "$$$".join(arts),
                }
            ]
        }

    # ---------------- 聚合 4K 线路 ----------------
    def _agg_collect(self, name):
        """按片名去华谊／山楂4K 搜同名片，命中就把它们的 4K、蓝光线路追加成额外线路。"""
        name = _dump(name)
        if not name or not getattr(self, "agg_on", True):
            return [], []
        cached = self.agg_cache.get(name)
        if cached and cached[0] > time.time():
            return cached[1], cached[2]
        froms, urls = [], []

        def _join(eps, token_of):
            parts = []
            for index, ep in enumerate(eps):
                label = _dump(ep.get("name")) or ("第%d集" % (index + 1))
                label = label.split("$")[0][:40]
                value = token_of(ep)
                if value:
                    parts.append("%s$%s" % (label, value))
            return "#".join(parts)

        # 山楂4K：每集自带票根，播放时再换票拿解析地址
        try:
            source = _agg_get("sz")
            vid = _agg_match(name, source.search(name))
            if vid:
                _, lines = source.detail(vid)
                for _, label, eps in _agg_pick_lines(lines):
                    # 山楂4K 会把要会员的线路返回成打码地址，先解一集确认这条线真能用
                    try:
                        probe = source.resolve(eps[0].get("tk"))
                    except Exception:
                        continue
                    if not probe or "****" in probe:
                        continue
                    play = _join(eps, lambda ep: _agg_token({"p": "sz", "u": ep.get("tk")}))
                    if play:
                        froms.append("山楂·%s" % label)
                        urls.append(play)
        except Exception:
            _agg_reset("sz")

        # 华谊：详情返回线路＋剧集路径，播放时按线路取直链
        try:
            source = _agg_get("hy")
            vid = _agg_match(name, source.search(name))
            if vid:
                _, eps = source.detail(vid)
                grouped = {}
                for ep in eps:
                    label = _dump(ep.get("src_name")) or _dump(ep.get("src")) or "正片"
                    grouped.setdefault(label, []).append(ep)
                lines = [{"name": label, "eps": items} for label, items in grouped.items()]
                for _, label, items in _agg_pick_lines(lines):
                    play = _join(items, lambda ep: _agg_token(
                        {"p": "hy", "f": ep.get("src"), "u": ep.get("path")}))
                    if play:
                        froms.append("华谊·%s" % label)
                        urls.append(play)
        except Exception:
            _agg_reset("hy")

        self.agg_cache[name] = (time.time() + AGG_TTL, froms, urls)
        while len(self.agg_cache) > 24:
            self.agg_cache.pop(next(iter(self.agg_cache)), None)
        return froms, urls

    def _xm_search(self, name):
        """小蜜蜂影院按片名搜同名片，返回详情页 vid。"""
        key = _core_name(name) or _dump(name)
        try:
            html = _http_text(XM_HOST + "search?keyword=" + quote(key) + "&sort=hits&page=1",
                              {"User-Agent": UA, "Referer": XM_HOST})
        except Exception:
            return ""
        best, best_score = "", -1
        for chunk in re.split(r'href="/detail/', html)[1:]:
            m = re.match(r"(\d+)\.html", chunk)
            if not m:
                continue
            vid = m.group(1)
            t = re.search(r'class="(?:vod|search-item)-title[^"]*"[^>]*>([^<]+)<', chunk[:1600])
            title = _dump(__import__("html").unescape(t.group(1))) if t else ""
            if not title:
                a = re.search(r'alt="([^"]+)"', chunk[:1600])
                title = _dump(__import__("html").unescape(a.group(1))) if a else ""
            score = 3 if title == _dump(name) else 2 if _core_name(title) == key else (1 if key and key in title else 0)
            if score > best_score:
                best, best_score = vid, score
        return best if best_score > 0 else ""

    def _xm_lines(self, vid):
        """详情页线路：[(线路名, [(集名, playFrom, index)])]"""
        try:
            html = _http_text(XM_HOST + "detail/%s.html" % vid, {"User-Agent": UA, "Referer": XM_HOST})
        except Exception:
            return []
        names = re.findall(r'data-target="source-\d+"[^>]*>([^<]+)</button>', html)
        out = []
        panels = re.split(r'<div class="source-panel"', html)[1:]
        for i, panel in enumerate(panels):
            eps = []
            for href, title in re.findall(r'href="(/vodplay/[^"]+)"[^>]*>([^<]+)</a>', panel):
                m = re.search(r"/vodplay/%s-(.+)-(\d+)\.html" % vid, href)
                if not m:
                    continue
                if m.group(1) == "bfzym3u8":  # 这条线全站已下线
                    continue
                eps.append((_dump(title) or "第%d集" % (len(eps) + 1), m.group(1), m.group(2)))
            if not eps:
                continue
            label = _dump(names[i]) if i < len(names) else "线路%d" % (i + 1)
            out.append((label, eps))
        return out

    def _xm_collect(self, name):
        name = _dump(name)
        if not name or not getattr(self, "agg_on", True):
            return [], []
        cached = self.agg_cache.get("xm|" + name)
        if cached and cached[0] > time.time():
            return cached[1], cached[2]
        froms, urls = [], []
        vid = self._xm_search(name)
        if vid:
            for label, eps in self._xm_lines(vid):
                parts = ["%s$%s" % (t[:40].split("$")[0],
                                    _xm_token({"v": vid, "f": f, "i": idx}))
                         for t, f, idx in eps]
                if parts:
                    froms.append("小蜜蜂·%s" % label)
                    urls.append("#".join(parts))
        self.agg_cache["xm|" + name] = (time.time() + XM_TTL, froms, urls)
        while len(self.agg_cache) > 32:
            self.agg_cache.pop(next(iter(self.agg_cache)), None)
        return froms, urls

    def _xm_play(self, token, header):
        info = _xm_from_token(token)
        if not info.get("v"):
            return "", ""
        url = "%sapi/play-url?vodId=%s&playFrom=%s&index=%s" % (
            XM_HOST, info.get("v"), quote(_dump(info.get("f"))), _dump(info.get("i")))
        try:
            data = _api_json(url, {"User-Agent": UA, "Referer": XM_HOST})
        except Exception:
            return "", ""
        if str(data.get("code")) == "200" and data.get("url"):
            return _dump(data.get("url")), "4K"
        return "", ""

    def _agg_play(self, token, header):
        info = _agg_from_token(token) or {}
        kind = _dump(info.get("p"))
        try:
            if kind == "hy":
                found = _agg_get("hy").play(_dump(info.get("f")), _dump(info.get("u")))
            elif kind == "sz":
                found = _agg_get("sz").resolve(_dump(info.get("u")))
            else:
                found = ""
        except Exception:
            found = ""
        if not found or "****" in found or "***" in found:
            return "", ""
        if re.search(r"(iqiyi\.com|v\.qq\.com|/v_[A-Za-z0-9]+)", found):
            # 源站返回的还是播放页，借内置解析再解一层
            try:
                parsed = self._builtin_parse(found, QUALITY_BID["4K"])
            except Exception:
                parsed = ""
            if parsed:
                found = parsed
        return found, self._quality_of(found)

    # ---------------- 播放 ----------------
    def _custom_parse_url(self, template, url, tvid, bid=None):
        target = str(template)
        encoded = quote(url, safe="")
        if "{url}" in target:
            target = target.replace("{url}", encoded)
        else:
            target += encoded
        if "{tvid}" in target:
            target = target.replace("{tvid}", quote(tvid))
        elif tvid and "tvid=" not in target:
            target += ("&" if "?" in target else "?") + "tvid=" + quote(tvid)
        bid = _dump(bid) or getattr(self, "parse_bid", "") or "600"
        if "{bid}" in target:
            target = target.replace("{bid}", quote(bid))
        elif "bid=" not in target:
            target += ("&" if "?" in target else "?") + "bid=" + quote(bid)
        return target

    def _builtin_parse(self, url, bid=None):
        cache_key = url + ("|" + _dump(bid) if bid else "")
        cached = self.parse_cache.get(cache_key)
        if cached and cached[1] > time.time():
            return cached[0]
        headers = {"User-Agent": UA, "Referer": REFERER}
        last_error = ""
        for round_index in range(PARSE_ROUNDS):
            if round_index:
                time.sleep(round_index * PARSE_BACKOFF)
            for parses_id in PARSE_IDS:
                api = "%s?parsesId=%d&appid=%s&videoUrl=%s" % (
                    PARSE_API, parses_id, PARSE_APPID, quote(url, safe=""),
                )
                if bid:
                    api += "&bid=" + quote(_dump(bid))
                try:
                    body = _http_text(api, headers, 12)
                except Exception as exc:
                    last_error = str(exc)
                    continue
                if not body or "System Error" in body[:2000]:
                    continue
                result = _resolve_body(body)
                if result:
                    result = _final_url(result) or result
                    self.parse_cache[cache_key] = (result, time.time() + PARSE_TTL)
                    while len(self.parse_cache) > 24:
                        self.parse_cache.pop(next(iter(self.parse_cache)), None)
                    return result
        raise RuntimeError("内置解析未取到播放地址" + ("（%s）" % last_error if last_error else ""))

    def _quality_of(self, url):
        if not re.search(r"m3u8|\.m3u\b|/hls/", str(url), re.I):
            return ""
        cached = self.quality_cache.get(url)
        if cached and cached[1] > time.time():
            return cached[0]
        label = _m3u8_quality(url)
        if label:
            self.quality_cache[url] = (label, time.time() + QUALITY_TTL)
            while len(self.quality_cache) > 32:
                self.quality_cache.pop(next(iter(self.quality_cache)), None)
        return label

    def _parse_with_template(self, template, raw_url, tvid, bid, header):
        api = self._custom_parse_url(template, raw_url, tvid, bid)
        text = _http_text(api, header, 15)
        found = _resolve_body(text)
        if not found:
            match = re.search(r"https?://[^\s\"'<>\\]+\.(?:m3u8|mp4|flv)[^\s\"'<>\\]*", text)
            found = match.group(0) if match else ""
        if not found and "#EXTM3U" in text:
            return api
        return found

    def _play_4k(self, raw_url, tvid, header):
        """4K 线路：先走 4K 解析接口，量一遍清晰度；到不了 4K 就按档位降级，最低也要能播。"""
        bid4k = getattr(self, "parse_bid4k", "") or QUALITY_BID["4K"]
        templates = [item for item in (self.parse_4k, self.parse_4k2) if item]
        for template in templates:
            try:
                found = self._parse_with_template(template, raw_url, tvid, bid4k, header)
            except Exception:
                continue
            if found:
                label = self._quality_of(found)
                return found, label or "4K"
        try:
            found = self._builtin_parse(raw_url, bid4k)
        except Exception:
            found = ""
        if found:
            label = self._quality_of(found) or ""
            if label in ("4K", "2K"):
                return found, label
        # 4K 拿不到就退回标准解析，保证 4K 线路永远能播
        found, label = self._play_standard(raw_url, tvid, header)
        if found:
            return found, label or "1080P"
        return "", ""

    def _play_standard(self, raw_url, tvid, header):
        for template in (self.parse_api, self.parse_api2):
            if not template:
                continue
            try:
                found = self._parse_with_template(template, raw_url, tvid, None, header)
            except Exception:
                continue
            if found:
                return found, self._quality_of(found)
        try:
            found = self._builtin_parse(raw_url)
        except Exception:
            return "", ""
        return found, self._quality_of(found)

    def playerContent(self, flag, id, vipFlags=None):
        current = str(id or "").strip()
        if current.startswith(MULTI_PREFIX):
            header = {"User-Agent": UA, "Referer": REFERER}
            plain, label = "", ""
            # 链里混着云线路和普通借线：先试真 4K 的云线路，别让先到的 1080 顶掉
            chain = _decode_multi(current)
            chain = ([t for t in chain if t.startswith(YTC_TOKEN)]
                     + [t for t in chain if not t.startswith(YTC_TOKEN)])
            for token in chain:
                try:
                    got, got_label = self._resolve_one(token, header)
                except Exception:
                    got, got_label = "", ""
                if not got:
                    continue
                ok, _keyed = _probe(got, header)
                if not ok:
                    continue
                plain, label = got, got_label
                break
            if plain:
                return {"parse": 0, "jx": 0, "url": plain, "header": header,
                        "format": _media_format(plain) if MEDIA_RE.search(plain) else "hls",
                        "quality": _label_by_line(flag) or label}
            return {"parse": 1, "jx": 1, "url": REFERER, "header": header,
                    "msg": "所有线路都没出流，已交回播放页"}
        if current.startswith(XM_TOKEN):
            header = {"User-Agent": UA, "Referer": XM_HOST}
            got, got_label = self._xm_play(current, header)
            if got and _alive(got, header):
                return {"parse": 0, "jx": 0, "url": got, "header": header,
                        "format": _media_format(got) if MEDIA_RE.search(got) else "hls",
                        "quality": _label_by_line(flag) or got_label}
            return {"parse": 1, "jx": 1, "url": XM_HOST, "header": header,
                    "msg": "小蜜蜂该线路没出流，已交回播放页"}
        if current.startswith(YTC_TOKEN):
            header = {"User-Agent": UA, "Referer": REFERER}
            found = _ytc_resolve(current[len(YTC_TOKEN):])
            if found and _alive(found, header):
                return {"parse": 0, "jx": 0, "url": found, "header": header,
                        "format": _media_format(found) if MEDIA_RE.search(found) else "mp4",
                        "quality": "4K"}
            return {"parse": 0, "jx": 0, "url": "", "header": header,
                    "msg": "该 4K 云线路没出流，换条线路试试"}
        if current.startswith(AGG_TOKEN):
            header = {"User-Agent": UA, "Referer": REFERER}
            found, label = self._agg_play(current, header)
            if found:
                # 聚合线路的 bid 是它们自己的编码，和实际分辨率对不上，这里以线路名为准
                label = _label_by_line(flag) or label
                return {"parse": 0, "jx": 0, "url": found, "header": header,
                        "format": _media_format(found) if MEDIA_RE.search(found) else "hls",
                        "quality": label}
            return {"parse": 0, "jx": 0, "url": "", "header": header,
                    "msg": "聚合线路解析失败，可换条线路或重新打开详情"}
        raw_url, tvid, backfill = _decode_token(id)
        if not raw_url:
            candidate = str(id or "").strip()
            if candidate.startswith(("http://", "https://", "//")):
                raw_url = _full(candidate)
            elif candidate.isdigit() and len(candidate) >= 6:
                return {
                    "parse": 1,
                    "jx": 0,
                    "url": "https://www.iqiyi.com/v_%s.html" % candidate,
                    "header": {"User-Agent": UA},
                }
        if not raw_url:
            return {"parse": 1, "jx": 1, "url": REFERER,
                    "header": {"User-Agent": UA},
                    "msg": "该条目没有可解析的剧集地址"}
        header = {"User-Agent": UA, "Referer": REFERER}
        if "4K" in str(flag or ""):
            found, label = self._play_4k(raw_url, tvid, header)
        else:
            found, label = self._play_standard(raw_url, tvid, header)
        if found and not _alive(found, header):
            found = ""
        if not found and backfill:
            plain_alt, key_alt, key_label = "", "", ""
            for token in [t for t in backfill.split("||") if t.startswith(AGG_TOKEN)]:
                alt, alt_label = "", ""
                try:
                    alt, alt_label = self._agg_play(token, header)
                except Exception:
                    alt = ""
                if not alt:
                    continue
                ok, keyed = _probe(alt, header)
                if not ok:
                    continue
                if keyed:
                    if not key_alt:
                        key_alt, key_label = alt, alt_label
                else:
                    plain_alt, label = alt, alt_label
                    break
            if not plain_alt and key_alt:
                plain_alt, label = key_alt, key_label
            found = plain_alt
        if not found:
            # 解析接口全挂时把剧集页交回壳里自带的嗅探/解析，别把页面地址当流播
            return {"parse": 1, "jx": 1, "url": raw_url, "header": header,
                    "msg": "解析接口未出流，已交回播放页"}
        label = label or _label_by_line(flag)
        return {"parse": 0, "jx": 0, "url": found, "header": header,
                "format": _media_format(found) if MEDIA_RE.search(found) else "hls",
                "quality": label}

    def _resolve_one(self, token, header):
        """解析单个 token（聚合线路或爱奇艺官方），返回 (地址, 清晰度标签)。"""
        token = str(token or "")
        if token.startswith(MULTI_PREFIX):
            for inner in _decode_multi(token):
                got, got_label = self._resolve_one(inner, header)
                if got:
                    return got, got_label
            return "", ""
        if token.startswith(YTC_TOKEN):
            got = _ytc_resolve(token[len(YTC_TOKEN):])
            if got and _alive(got, header):
                return got, "4K"
            return "", ""
        if token.startswith(AGG_TOKEN):
            got, got_label = self._agg_play(token, header)
            return got, (got_label or "")
        if token.startswith(XM_TOKEN):
            got, got_label = self._xm_play(token, header)
            return got, (got_label or "")
        raw_u, tv, fb = _decode_token(token)
        if not raw_u:
            return "", ""
        for label in ("4K", "1080P"):
            got, got_label = self._play_for(raw_u, tv, label, header)
            if got and _alive(got, header):
                return got, (got_label or label)
        return "", ""

    def _play_for(self, url, tvid, label, header):
        if label == "4K":
            return self._play_4k(url, tvid, header)
        return self._play_standard(url, tvid, header)

    # ---------------- 本机代理 ----------------
    def proxy(self, params):
        """解析结果需要透传 Referer 时，用本机代理转发 m3u8／分片。"""
        params = params or {}
        target = _dump(params.get("url") or params.get("u"))
        if not target:
            return [404, "text/plain; charset=utf-8", b"missing url", {}]
        if not target.startswith(("http://", "https://")):
            return [403, "text/plain; charset=utf-8", b"bad url", {}]
        headers = {"User-Agent": UA, "Referer": REFERER}
        body = b""
        last = ""
        for attempt in (headers, {"User-Agent": ""}, {}):
            try:
                body = _http_text(target, attempt, 20).encode("utf-8")
                if body:
                    break
            except Exception as exc:
                last = str(exc)
        if not body:
            return [502, "text/plain; charset=utf-8", (last or "empty").encode("utf-8"), {}]
        mime = "application/vnd.apple.mpegurl" if target.split("?")[0].endswith(".m3u8") else "text/plain; charset=utf-8"
        return [200, mime, body, headers]

# ==================== 小蜜蜂线路桥（替换官方平台自有线路） ====================
import urllib.request as _xrq
import urllib.parse as _xup
import json as _xjs

_XMF_HOST = 'https://www.xmfyy.com'
_XMFUA = ('Mozilla/5.0 (Linux; Android 12; Pixel 5) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')
_XMF_LINES = ['全网·蓝光4K【推荐】', '小酷·4K', '河豚·蓝光4K', '橘汁·自建4K', '觅盘·夸克4K']
_XV = {}


def _xmf_get(u, ref=None):
    r = _xrq.Request(u, headers={
        'User-Agent': _XMFUA,
        'Referer': ref or (_XMF_HOST + '/'),
        'Accept-Encoding': 'identity'})
    return _xrq.urlopen(r, timeout=10).read().decode('utf-8', 'ignore')


def _xmf_vid(nm):
    if not nm:
        return ''
    if nm in _XV:
        return _XV[nm]
    vid = ''
    try:
        h = _xmf_get('%s/search?keyword=%s&sort=hits&page=1'
                     % (_XMF_HOST, _xup.quote(nm)))
        m = re.search(r'href="/detail/(\d+)\.html"', h)
        if m:
            vid = m.group(1)
    except Exception:
        vid = ''
    _XV[nm] = vid
    return vid


_YT_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/ytpro.py')
_YT_OBJ = {'o': None}
_YT_D = {}


def _yt_obj():
    if _YT_OBJ['o'] is not None:
        return _YT_OBJ['o'] or None
    _YT_OBJ['o'] = False
    try:
        src = _xmf_get(_YT_URL)
        ns = {'__name__': 'yt_emb'}
        exec(compile(src, 'yt_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _YT_OBJ['o'] = o
        return o
    except Exception:
        return None


def _yt_lines(name):
    if name in _YT_D:
        return _YT_D[name]
    yt = _yt_obj()
    if not yt or not name:
        return None
    try:
        r = yt.searchContent(name, False, '1') or {}
        cands = r.get('list') or []

        def _k(t):
            t = re.sub(r'[（(].*?[）)]', '', str(t or ''))
            t = re.sub(r'第[一二三四五六七八九十\d]+[季部篇]', '', t)
            return re.sub(r'[\s·\-—:：]', '', t).lower()

        key = _k(name)
        best = None
        for it in cands[:10]:
            if _k(it.get('vod_name')) == key:
                best = it
                break
        if best is None and key:
            for it in cands[:10]:
                a = _k(it.get('vod_name'))
                if a and (key in a or a in key):
                    best = it
                    break
        if best is None and cands:
            best = cands[0]
        if not best:
            return None
        d = (yt.detailContent([best.get('vod_id')]) or {}).get('list') or [{}]
        v = d[0]
        froms = (v.get('vod_play_from') or '').split('$$$')
        urls = (v.get('vod_play_url') or '').split('$$$')
        out = [(f, u) for f, u in zip(froms, urls)
               if f and u and '1080' not in str(f)]
        if out:
            _YT_D[name] = out
        return out or None
    except Exception:
        return None


def _yt_play(name, ep, li, want=''):
    lines = _yt_lines(name)
    if not lines:
        return None
    pick = None
    if want:
        for f, u in lines:
            if want in str(f):
                pick = (f, u)
                break
    if pick is None:
        try:
            pick = lines[(int(li) - 1) % len(lines)]
        except Exception:
            pick = lines[0]
    f, u = pick
    segs = [s for s in str(u).split('#') if s]
    if not segs:
        return None
    _epi = int(ep)
    if _epi < 1 or _epi > len(segs):
        return None
    k = _epi - 1
    seg = segs[k].split('$', 1)[-1]
    yt = _yt_obj()
    if not yt:
        return None
    try:
        r = yt.playerContent(f, seg, None) or {}
        if str(r.get('url') or '').startswith('http'):
            r.setdefault('parse', 0)
            r.setdefault('jx', 0)
            return r
    except Exception:
        pass
    return None


_MINO_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
             'gaijinxiang/wmz-five-src/main/src/mino_lib.py')
_MINO_OBJ = {'o': None}
_MINO_D = {}


def _mino_obj():
    if _MINO_OBJ['o'] is not None:
        return _MINO_OBJ['o'] or None
    _MINO_OBJ['o'] = False
    try:
        src = _xmf_get(_MINO_URL)
        ns = {'__name__': 'mino_emb'}
        exec(compile(src, 'mino_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _MINO_OBJ['o'] = o
        return o
    except Exception:
        return None


def _mino_lines(name):
    if name in _MINO_D:
        return _MINO_D[name]
    o = _mino_obj()
    if not o or not name:
        return None
    try:
        r = o.searchContent(name, False, '1') or {}
        best = None
        for it in (r.get('list') or [])[:6]:
            if str(it.get('vod_name') or '').strip() == name:
                best = it
                break
        if best is None and (r.get('list') or []):
            best = r['list'][0]
        if not best:
            return None
        d = (o.detailContent([best.get('vod_id')]) or {}).get('list') or [{}]
        v = d[0]
        froms = (v.get('vod_play_from') or '').split('$$$')
        urls = (v.get('vod_play_url') or '').split('$$$')
        out = [(f, u) for f, u in zip(froms, urls) if f and u]
        if out:
            _MINO_D[name] = out
        return out or None
    except Exception:
        return None


def _mino_play(name, ep, li, lname='', idx=None):
    lines = _mino_lines(name)
    if not lines:
        return None
    idx = (int(idx) if idx is not None else (int(li) - 3)) % len(lines)
    f, u = lines[idx]
    segs = [s for s in str(u).split('#') if s]
    if not segs:
        return None
    _epi = int(ep)
    if _epi < 1 or _epi > len(segs):
        return None
    k = _epi - 1
    seg = segs[k].split('$', 1)[-1]
    o = _mino_obj()
    try:
        r = o.playerContent(f, seg, None) or {}
        if str(r.get('url') or '').startswith('http'):
            r.setdefault('parse', 0)
            r.setdefault('jx', 0)
            return r
    except Exception:
        pass
    return None


_JZ_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/jz4k2.py')
_JZ_OBJ = {'o': None}
_JZ_D = {}


def _jz_obj():
    if _JZ_OBJ['o'] is not None:
        return _JZ_OBJ['o'] or None
    _JZ_OBJ['o'] = False
    try:
        src = None
        _loc = __import__('os').environ.get('JZ_SRC')
        if _loc and __import__('os').path.exists(_loc):
            src = open(_loc, encoding='utf-8').read()
        if not src:
            src = _xmf_get(_JZ_URL)
        ns = {'__name__': 'jz_emb'}
        exec(compile(src, 'jz_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _JZ_OBJ['o'] = o
        return o
    except Exception:
        return None


def _jz_lines(name):
    if name in _JZ_D:
        return _JZ_D[name]
    o = _jz_obj()
    if not o or not name:
        return None
    try:
        r = o.searchContent(name, False, '1') or {}
        cands, soft = [], []
        for it in (r.get('list') or [])[:10]:
            nm = str(it.get('vod_name') or '').strip()
            if nm == name:
                cands.append(it)
            elif nm.startswith(name) and len(nm) - len(name) <= 4:
                soft.append(it)
        for it in (cands + soft)[:6]:
            try:
                d = (o.detailContent([it.get('vod_id')]) or {}).get('list') or [{}]
                v = d[0]
            except Exception:
                continue
            froms = (v.get('vod_play_from') or '').split('$$$')
            urls = (v.get('vod_play_url') or '').split('$$$')
            out = [(f, u) for f, u in zip(froms, urls) if f and u]
            if not out:
                continue
            if any('4K' in f.upper() for f, _u in out):
                _JZ_D[name] = out
                return out
            if not soft and it in cands:
                continue
        # 一条 4K 都没有：退而取同名第一条，链上还有片帝兜底
        for it in (cands + soft)[:3]:
            try:
                d = (o.detailContent([it.get('vod_id')]) or {}).get('list') or [{}]
                v = d[0]
            except Exception:
                continue
            froms = (v.get('vod_play_from') or '').split('$$$')
            urls = (v.get('vod_play_url') or '').split('$$$')
            out = [(f, u) for f, u in zip(froms, urls) if f and u]
            if out:
                _JZ_D[name] = out
                return out
        return None
    except Exception:
        return None


_JZ_LIVE = {}


def _jz_ok(url):
    """橘子播链轻探活：图片/HTML 页面一律判死（那是站点的广告页），视频流放行"""
    u = str(url or '')
    if not u.startswith('http'):
        return False
    if '/m.php' in u:
        return False
    if u in _JZ_LIVE:
        return _JZ_LIVE[u]
    ok = False
    try:
        import urllib.request as _uq
        req = _uq.Request(u, headers={'User-Agent': 'okhttp/3.12.0', 'Range': 'bytes=0-4095'})
        with _uq.urlopen(req, timeout=10) as r:
            ct = str(r.headers.get('Content-Type') or '').lower()
            head = r.read(4096) or b''
        if 'image' in ct or 'text/html' in ct or 'javascript' in ct:
            ok = False
        else:
            ok = bool(head) and (head[4:8] == b'ftyp' or head.startswith(b'#EXTM3U')
                                 or 'video' in ct or 'octet-stream' in ct or 'mpegurl' in ct)
    except Exception:
        ok = False
    if len(_JZ_LIVE) > 200:
        _JZ_LIVE.clear()
    _JZ_LIVE[u] = ok
    return ok


_JZ_FAIL = {}


def _run_to(fn, sec=6):
    import threading as _th
    box = {}
    def _w():
        try:
            box['r'] = fn()
        except Exception:
            box['r'] = None
    t = _th.Thread(target=_w, daemon=True)
    t.start(); t.join(sec)
    return box.get('r')


def _multi(fns, sec=5):
    """并发跑几个取线函数，最多等 sec 秒，超时的按空处理"""
    import threading as _th
    box = {}
    def _mk(k, fn):
        def _w():
            try:
                box[k] = fn()
            except Exception:
                box[k] = None
        return _w
    ts = [_th.Thread(target=_mk(k, f), daemon=True) for k, f in fns.items()]
    for t in ts:
        t.start()
    end = time.time() + sec
    for t in ts:
        left = end - time.time()
        if left <= 0:
            break
        t.join(left)
    return box


def _jz_play(name, ep, pref='自建4K-4'):
    _bad = _JZ_FAIL.get(name)
    if _bad and time.time() - _bad < 600:
        return None
    lines = _jz_lines(name)
    if not lines:
        return None
    order = []
    for f, u in lines:
        fu = str(f).upper()
        if 'JD4K' in fu:
            continue
        score = 2 if ('4K' in fu or '2160' in fu) else (1 if ('蓝光' in str(f) or 'BD' in fu or 'BLURAY' in fu) else 0)
        order.append((score, f, u))
    order.sort(key=lambda x: -x[0])
    order = [(f, u) for _s, f, u in order]
    o = _jz_obj()
    _got = False
    for f, u in order[:4]:
        segs = [s for s in str(u).split('#') if s]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            r = _run_to(lambda: o.playerContent(f, seg, None), 4) or {}
            url = str(r.get('url') or '')
            if url.startswith('http') and len(url) > 25 and 'iqiyi.com' not in url and _jz_ok(url):
                r.setdefault('parse', 0)
                r.setdefault('jx', 0)
                return r
        except Exception:
            continue
    _JZ_FAIL[name] = time.time()
    return None



_PD_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/pd4k.py')
_PD_OBJ = {'o': None}
_PD_D = {}


def _pd_obj():
    if _PD_OBJ['o'] is not None:
        return _PD_OBJ['o'] or None
    _PD_OBJ['o'] = False
    try:
        src = _xmf_get(_PD_URL)
        ns = {'__name__': 'pd_emb'}
        exec(compile(src, 'pd_emb.py', 'exec'), ns)
        o = ns['Pd']()
        _PD_OBJ['o'] = o
        return o
    except Exception:
        return None


def _pd_lines(name):
    if name in _PD_D:
        return _PD_D[name]
    o = _pd_obj()
    if not o or not name:
        return None
    try:
        vid = o.search(name)
        if not vid:
            return None
        froms, urls = o.lines(vid)
        out = [(f, u) for f, u in zip(froms, urls) if f and u]
        if out:
            _PD_D[name] = out
        return out or None
    except Exception:
        return None


def _pd_play(name, ep):
    lines = _pd_lines(name)
    if not lines:
        return None
    order = []
    for want in ('4K官方', '官方'):
        for f, u in lines:
            if want in f and '专享' not in f and (f, u) not in order:
                order.append((f, u))
    for f, u in lines:
        if '4K' in f.upper() and '专享' not in f and (f, u) not in order:
            order.append((f, u))
    o = _pd_obj()
    for f, u in order:
        segs = [s for s in str(u).split('#') if s]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        eid = segs[k].split('$', 1)[-1]
        if '@@' not in eid:
            continue
        tok, lid = eid.split('@@', 1)
        try:
            url = o.play(tok, lid)
            if url.startswith('http') and len(url) > 25:
                return {'parse': 0, 'url': url, 'jx': 0,
                        'header': {'User-Agent': o.ua}}
        except Exception:
            continue
    return None


_HJ_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/quark_mipan.py')
_HJ_OBJ = {'o': None}


def _hj_obj():
    if _HJ_OBJ['o'] is not None:
        return _HJ_OBJ['o'] or None
    _HJ_OBJ['o'] = False
    try:
        src = _xmf_get(_HJ_URL)
        ns = {'__name__': 'hj_emb'}
        exec(compile(src, 'hj_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _HJ_OBJ['o'] = o
        return o
    except Exception:
        return None


_HJ_D = {}
_HJ_TTL = 180


def _hj_detail(nm):
    """觅盘详情按片名缓存：返回 (对象, 线路名列表, 各线路选集串)"""
    now = time.time()
    c = _HJ_D.get(nm)
    if c and now - c[0] < _HJ_TTL:
        return c[1], c[2], c[3]
    o = _hj_obj()
    if not o:
        return None, [], []
    cands = [nm]
    m = re.search(r'《([^》]{1,30})》', nm)
    if m:
        cands.append(m.group(1).strip())
    t = re.split(r'[，,。：:！!？?\s]+', nm)[0].strip()
    if t and t not in cands:
        cands.append(t)
    lst = []
    for cn in cands:
        try:
            r = o.searchContent(cn, False, '1')
        except Exception:
            r = None
        if isinstance(r, dict) and (r.get('list') or []):
            lst = r.get('list') or []
            break
    if not lst:
        _HJ_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    pick = None
    for it in lst[:6]:
        if re.sub(r'\s+', '', str(it.get('vod_name') or '')) == key:
            pick = it
            break
    if pick is None:
        _bn, _pick2 = -1, None
        for it in lst[:8]:
            _t = str(it.get('vod_name') or '')
            if any(k in _t for k in ('演唱会', '花絮', '特辑', '采访', '预告')):
                continue
            _m2 = re.search(r'(\d+)\s*个文件', str(it.get('vod_remarks') or ''))
            _n2 = int(_m2.group(1)) if _m2 else 0
            if _n2 > _bn:
                _bn, _pick2 = _n2, it
        pick = _pick2 or lst[0]
    try:
        d = o.detailContent([pick['vod_id']]) or {}
        v = (d.get('list') or [None])[0]
    except Exception:
        v = None
    if not v:
        _HJ_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_HJ_D) > 40:
        _HJ_D.clear()
    _HJ_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _hj_line_list(nm):
    """觅盘：[(显示名, 线路下标, 集数)] 名称统一为 觅盘·夸克4K"""
    o, frs, urs = _hj_detail(nm)
    out = []
    if not frs:
        return out
    multi = len(frs) > 1
    for i, (f, u) in enumerate(zip(frs, urs)):
        n = len([x for x in str(u).split('#') if x])
        if not n:
            continue
        tail = ('#%d' % (i + 1)) if multi else ''
        out.append(('觅盘·夸克4K%s' % tail, i, n))
    return out
    multi = len(frs) > 1
    for i, (f, u) in enumerate(zip(frs, urs)):
        n = len([x for x in str(u).split('#') if x])
        if not n:
            continue
        base = re.sub(r'\s+', '', str(f)) or '夸克无限'
        tail = ''
        if multi and ('#' not in base and '第' not in base):
            tail = '#%d' % (i + 1)
        label = '觅盘·%s%s' % (base, tail)
        out.append((label, i, n))
    return out


def _hj_play_idx(nm, ep, idx=None):
    o, frs, urs = _hj_detail(nm)
    if not frs:
        return None
    cand = []
    if idx is not None and 0 <= idx < len(frs):
        cand = [(frs[idx], urs[idx] if idx < len(urs) else '')]
    if not cand or not str(cand[0][1]):
        best = None
        for f, u in zip(frs, urs):
            n = len([x for x in str(u).split('#') if x])
            if n and (best is None or n > best[0]):
                best = (n, f, u)
        if not best:
            return None
        cand = [(best[1], best[2])]
    for f, u in cand:
        segs = [x for x in str(u).split('#') if x]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            res = o.playerContent(f, seg, None) or {}
        except Exception:
            continue
        if str(res.get('url') or '').startswith('http'):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None


def _hj_play(nm, ep):
    """觅盘·夸克无限（只走觅盘自家源）"""
    return _hj_play_idx(nm, ep, None)



_QP_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/quark_qupan.py?v=qp6')
_QP_OBJ = {'o': None}


def _qp_obj():
    if _QP_OBJ['o'] is not None:
        return _QP_OBJ['o'] or None
    _QP_OBJ['o'] = False
    try:
        src = _xmf_get(_QP_URL)
        ns = {'__name__': 'hj_emb'}
        exec(compile(src, 'hj_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _QP_OBJ['o'] = o
        return o
    except Exception:
        return None


_QP_D = {}
_QP_TTL = 180


# ---------------- 八零（woog/nxog 站）：网页搜片 -> 云盘列表 -> 夸克文件 ----------------
_BL_SITES = ('https://woog.nxog.eu.org', 'https://ogkk.nxog.eu.org', 'https://woog.430520.xyz')
_BL_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36')
_BL_D = {}
_BL_TTL = 600


def _bl_get(url, timeout=9):
    import urllib.request as _ur
    import ssl as _ssl
    base = 'https://' + (url.split('//', 1)[1].split('/', 1)[0])
    req = _ur.Request(url, headers={'User-Agent': _BL_UA, 'Referer': base + '/',
                                    'Accept': 'text/html,application/xhtml+xml'})
    try:
        return _ur.urlopen(req, timeout=timeout, context=_ssl._create_unverified_context()).read().decode('utf-8', 'replace')
    except Exception:
        return ''


def _bl_search_ids(key):
    """八零站搜索 -> [(标题, 详情id, 站点)]"""
    kw = str(key or '').strip()
    if not kw:
        return []
    import urllib.parse as _up
    out = []
    for site in _BL_SITES:
        for pg in range(1, 3):
            u = ('%s/index.php/vod/search/page/%d/wd/%s.html' % (site, pg, _up.quote(kw))
                 if pg > 1 else '%s/index.php/vod/search/wd/%s.html' % (site, _up.quote(kw)))
            h = _bl_get(u)
            if not h:
                continue
            for m in re.finditer(r'<a[^>]+href="/index.php/vod/detail/id/(\d+)\.html"[^>]*title="([^"]+)"', h):
                out.append((m.group(2).strip(), m.group(1), site))
            if out:
                break
        if out:
            break
    return out


def _bl_match(key, items):
    k = re.sub(r'\s+', '', str(key or ''))
    best = None
    for nm, sid, site in items:
        n = re.sub(r'\s+', '', nm)
        sc = 3 if n == k else (2 if k in n else (1 if n in k and len(n) >= 4 else 0))
        if sc and (best is None or sc > best[0]):
            best = (sc, nm, sid, site)
    return best


def _bl_pan_urls(site, vid):
    """详情/播放页 -> 云盘分享链接（夸克优先）"""
    h = _bl_get('%s/index.php/vod/play/id/%s/sid/1/nid/1.html' % (site, vid))
    if not h:
        h = _bl_get('%s/index.php/vod/detail/id/%s.html' % (site, vid))
    out = []
    for m in re.finditer(r'https?://pan\.quark\.cn/s/[0-9a-zA-Z]+(?:\?pwd=[0-9a-zA-Z]+)?', h):
        if m.group(0) not in out:
            out.append(m.group(0))
    for m in re.finditer(r'https?://drive\.uc\.cn/s/[0-9a-zA-Z]+', h):
        if m.group(0) not in out:
            out.append(m.group(0))
    return out


def _bl_keys(nm):
    """片名 -> 搜索候选：原名、去空格、去季号、书名号内、首段"""
    s = str(nm or '').strip()
    out = []
    for k in (s, re.sub(r'\s+', '', s), re.sub(r'[\s第0-9一二三四五六七八九十零〇]+季', '', s),
              (re.search(r'《([^》]{1,30})》', s).group(1) if re.search(r'《([^》]{1,30})》', s) else ''),
              re.split(r'[，,。：:！!？?\s]+', s)[0]):
        k = str(k or '').strip()
        if k and k not in out:
            out.append(k)
    return out[:5]


def _bl_files(nm):
    """片名 -> 八零站夸克分享里的视频文件（按集序）"""
    now = time.time()
    c = _BL_D.get(nm)
    if c and now - c[0] < _BL_TTL:
        return c[1]
    files = []
    try:
        o = _qp_obj()
        hit = None
        for kw in _bl_keys(nm):
            try:
                hit = _bl_match(nm, _bl_search_ids(kw))
            except Exception:
                hit = None
            if hit:
                break
        if o and hit:
            for u in _bl_pan_urls(hit[3], hit[2])[:3]:
                if 'pan.quark.cn/s/' not in u:
                    continue
                try:
                    items = o.quark.list_videos(u, limit=900)
                except Exception:
                    items = []
                if items:
                    def _k(it):
                        f = str(it.get('file_name') or '')
                        m = re.search(r'(\d{1,4})', f)
                        return (int(m.group(1)) if m else 9999, len(f))
                    items = [x for x in items if not _is_junk_bl(x.get('file_name'))]
                    items.sort(key=_k)
                    if len(items) > len(files):
                        files = items
    except Exception:
        files = []
    if len(_BL_D) > 30:
        _BL_D.clear()
    _BL_D[nm] = (now, files)
    return files


def _is_junk_bl(fname):
    s = str(fname or '')
    for w in ('预告', '花絮', '特辑', '彩蛋', '先导', '幕后', '采访', 'reaction', '合集', '周边', '预告片', '未播'):
        if w in s:
            return True
    return False


def _bl_line_list(nm):
    """八零线路：[('八零·夸克4K', 0, 集数)]"""
    files = _bl_files(nm)
    if not files:
        return []
    return [('八零·夸克4K', 0, len(files))]


def _bl_play_idx(nm, ep, idx=None):
    files = _bl_files(nm)
    if not files:
        return None
    try:
        ep = int(ep)
    except Exception:
        return None
    if ep < 1 or ep > len(files):
        return None
    it = files[ep - 1]
    o = _qp_obj()
    if not o:
        return None
    try:
        return o._quark_play(it.get('pwd_id'), it.get('fid'), it.get('share_fid_token'))
    except Exception:
        return None


# ---------------- 腾讯官方 4K（照芒果 MGTV4K 的路子）----------------
_TX4K_D = {}
_TX4K_TTL = 900


def _tx_keys(nm):
    s = str(nm or '').strip()
    out = []
    for k in (s, re.sub(r'\s+', '', s),
              re.sub(r'[\s第0-9一二三四五六七八九十零〇]+季', '', s),
              (re.search(r'《([^》]{1,30})》', s).group(1) if re.search(r'《([^》]{1,30})》', s) else ''),
              re.split(r'[，,。：:！!？?\s]+', s)[0]):
        k = str(k or '').strip()
        if k and k not in out:
            out.append(k)
    return out[:4]


def _tx4k_search_album(key):
    """腾讯官方搜索 -> 与片名最贴的 cover id"""
    body = {
        "version": "25042201", "clientType": 1, "filterValue": "", "uuid": "tx-4k-%d" % int(time.time()),
        "retry": 0, "query": str(key or '').strip(), "pagenum": 0, "isPrefetch": True, "pagesize": 30,
        "queryFrom": 0, "searchDatakey": "", "transInfo": "", "isneedQc": True, "preQid": "",
        "adClientInfo": "",
        "extraInfo": {"isNewMarkLabel": "1", "multi_terminal_pc": "1", "themeType": "1",
                      "sugRelatedIds": "{}", "appVersion": ""},
    }
    try:
        payload = _api_json(SEARCH_API, body, {"Origin": "https://v.qq.com"}, 20)
    except Exception:
        return ''
    items = (((payload.get('data') or {}).get('normalList') or {}).get('itemList') or [])
    k = re.sub(r'\s+', '', str(key or ''))
    best = None
    for row in items:
        doc = row.get('doc') or {}
        info = row.get('videoInfo') or {}
        album = str(doc.get('id') or '')
        name = _text(info.get('title'))
        if not VALID_ID.fullmatch(album):
            continue
        n = re.sub(r'\s+', '', name)
        sc = 4 if n == k else (3 if n.startswith(k) else (2 if k in n else 0))
        if sc and (best is None or sc > best[0]):
            best = (sc, album, name)
    return best[1] if best else ''


def _tx4k_detail(nm):
    """片名 -> {'album','name','pic','vids'}"""
    now = time.time()
    c = _TX4K_D.get(nm)
    if c and now - c[0] < _TX4K_TTL:
        return c[1]
    out = None
    try:
        album = ''
        for kw in _tx_keys(nm):
            album = _tx4k_search_album(kw)
            if album:
                break
        if album:
            payload = _api_json(DETAIL_API + album, timeout=20)
            core = payload.get('c') or {}
            vids = [str(v) for v in (core.get('video_ids') or []) if VALID_ID.fullmatch(str(v))]
            if vids:
                out = {'album': album, 'name': _text(core.get('title')) or str(nm),
                       'pic': _full(core.get('pic')), 'vids': vids}
    except Exception:
        out = None
    if len(_TX4K_D) > 40:
        _TX4K_D.clear()
    _TX4K_D[nm] = (now, out)
    return out


def _tx4k_line_list(nm):
    d = _tx4k_detail(nm)
    if not d:
        return []
    return [('腾讯TV·4K', 0, len(d['vids']))]


def _tx4k_play(nm, ep):
    d = _tx4k_detail(nm)
    if not d:
        return None
    try:
        ep = int(ep)
    except Exception:
        return None
    if ep < 1 or ep > len(d['vids']):
        return None
    page = _video_url(d['album'], d['vids'][ep - 1])
    u = _ox_resolve(page) or _qq_direct(page)
    if u:
        return {'parse': 0, 'url': u, 'header': {'User-Agent': UA, 'Referer': 'https://v.qq.com/'}}
    return None


def _qp_detail(nm):
    """趣盘详情按片名缓存：返回 (对象, 线路名列表, 各线路选集串)"""
    now = time.time()
    c = _QP_D.get(nm)
    if c and now - c[0] < _QP_TTL:
        return c[1], c[2], c[3]
    o = _qp_obj()
    if not o:
        return None, [], []
    cands = [nm]
    m = re.search(r'《([^》]{1,30})》', nm)
    if m:
        cands.append(m.group(1).strip())
    t = re.split(r'[，,。：:！!？?\s]+', nm)[0].strip()
    if t and t not in cands:
        cands.append(t)
    lst = []
    for cn in cands:
        try:
            r = o.searchContent(cn, False, '1')
        except Exception:
            r = None
        if isinstance(r, dict) and (r.get('list') or []):
            lst = r.get('list') or []
            break
    if not lst:
        _QP_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    pick = None
    for it in lst[:6]:
        if re.sub(r'\s+', '', str(it.get('vod_name') or '')) == key:
            pick = it
            break
    if pick is None:
        pick = lst[0]
    try:
        d = o.detailContent([pick['vod_id']]) or {}
        v = (d.get('list') or [None])[0]
    except Exception:
        v = None
    if not v:
        _QP_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_QP_D) > 40:
        _QP_D.clear()
    _QP_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _qp_line_list(nm):
    """趣盘：[(显示名, 线路下标, 集数)] 名称统一为 趣盘·夸克4K"""
    o, frs, urs = _qp_detail(nm)
    out = []
    if not frs:
        return out
    multi = len(frs) > 1
    for i, (f, u) in enumerate(zip(frs, urs)):
        if '$none' in str(u) or '提示' in str(f):
            continue
        n = len([x for x in str(u).split('#') if x])
        if not n:
            continue
        tail = ('#%d' % (i + 1)) if multi else ''
        tag = '夸克4K' if '4K' in str(f) else '夸克'
        out.append(('趣盘·%s%s' % (tag, tail), i, n))
    return out
    multi = len(frs) > 1
    for i, (f, u) in enumerate(zip(frs, urs)):
        n = len([x for x in str(u).split('#') if x])
        if not n:
            continue
        base = re.sub(r'\s+', '', str(f)) or '夸克无限'
        tail = ''
        if multi and ('#' not in base and '第' not in base):
            tail = '#%d' % (i + 1)
        label = '趣盘·%s%s' % (base, tail)
        out.append((label, i, n))
    return out


def _qp_play_idx(nm, ep, idx=None):
    o, frs, urs = _qp_detail(nm)
    if not frs:
        return None
    cand = []
    if idx is not None and 0 <= idx < len(frs):
        cand = [(frs[idx], urs[idx] if idx < len(urs) else '')]
    if not cand or not str(cand[0][1]):
        best = None
        for f, u in zip(frs, urs):
            n = len([x for x in str(u).split('#') if x])
            if n and (best is None or n > best[0]):
                best = (n, f, u)
        if not best:
            return None
        cand = [(best[1], best[2])]
    for f, u in cand:
        segs = [x for x in str(u).split('#') if x]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            res = o.playerContent(f, seg, None) or {}
        except Exception:
            continue
        if str(res.get('url') or '').startswith('http'):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None


def _qp_play(nm, ep):
    """趣盘·夸克无限（只走趣盘自家源）"""
    return _qp_play_idx(nm, ep, None)




_SX_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/webshare_sx.py')
_SX_OBJ = {'o': None}
_SX_D = {}
_SX_DOWN = [0.0]


def _sx_obj():
    if _SX_OBJ['o'] is not None:
        return _SX_OBJ['o'] or None
    _SX_OBJ['o'] = False
    try:
        src = _xmf_get(_SX_URL)
        ns = {'__name__': 'sx_emb'}
        exec(compile(src, 'sx_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _SX_OBJ['o'] = o
        return o
    except Exception:
        return None


def _sx_det(nm):
    """双星详情（按片名缓存 180s）：(对象, 线路名, 选集串)"""
    now = time.time()
    c = _SX_D.get(nm)
    if c and now - c[0] < 180:
        return c[1], c[2], c[3]
    # 双星整站 503 时，10 分钟内直接跳过，避免每次详情页都干等十几秒
    if now - _SX_DOWN[0] < 600:
        return None, [], []
    o = _sx_obj()
    if not o:
        return None, [], []
    _t0 = now
    try:
        r = o.searchContent(nm, False, '1') or {}
    except Exception:
        return None, [], []
    lst = r.get('list') or []
    if not lst:
        if time.time() - _t0 > 6:
            _SX_DOWN[0] = time.time()
        _SX_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    it = None
    for x in lst[:6]:
        if re.sub(r'\s+', '', str(x.get('vod_name') or '')) == key:
            it = x
            break
    if it is None:
        it = lst[0]
    try:
        d = o.detailContent([it['vod_id']]) or {}
        v = (d.get('list') or [None])[0]
    except Exception:
        v = None
    if not v:
        _SX_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_SX_D) > 40:
        _SX_D.clear()
    _SX_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _sx_line_list(nm):
    """双星：[(显示名, 线路下标, 集数)] 名称统一为 双星·夸克4K"""
    o, frs, urs = _sx_det(nm)
    out = []
    multi = len(frs) > 1
    for i, (f, u) in enumerate(zip(frs, urs)):
        n = len([x for x in str(u).split('#') if x])
        if n:
            tail = ('#%d' % (i + 1)) if multi else ''
            out.append(('双星·夸克4K%s' % tail, i, n))
    return out


def _sx_play_idx(nm, ep, idx=None):
    o, frs, urs = _sx_det(nm)
    if not frs:
        return None
    cand = []
    if idx is not None and 0 <= idx < len(frs):
        cand = [(frs[idx], urs[idx] if idx < len(urs) else '')]
    if not cand:
        best = None
        for f, u in zip(frs, urs):
            n = len([x for x in str(u).split('#') if x])
            if n and (best is None or n > best[0]):
                best = (n, f, u)
        if not best:
            return None
        cand = [(best[1], best[2])]
    for f, u in cand:
        segs = [x for x in str(u).split('#') if x]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            res = o.playerContent(f, seg, None) or {}
        except Exception:
            continue
        if str(res.get('url') or '').startswith('http'):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None


def _sx_play(nm, ep):
    return _sx_play_idx(nm, ep, None)


_MO_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/muou_pan.py')
_MO_OBJ = {'o': None}


def _mo_obj():
    if _MO_OBJ['o'] is not None:
        return _MO_OBJ['o'] or None
    _MO_OBJ['o'] = False
    try:
        src = _xmf_get(_MO_URL)
        ns = {'__name__': 'mo_emb'}
        exec(compile(src, 'mo_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _MO_OBJ['o'] = o
        return o
    except Exception:
        return None


_MO_D = {}
_MO_TTL = 180


def _mo_detail(nm):
    """木偶详情按片名缓存：返回 (对象, 线路名, 各线路选集串)"""
    now = time.time()
    c = _MO_D.get(nm)
    if c and now - c[0] < _MO_TTL:
        return c[1], c[2], c[3]
    o = _mo_obj()
    if not o:
        return None, [], []
    cands = [nm]
    m = re.search(r'《([^》]{1,30})》', nm)
    if m:
        cands.append(m.group(1).strip())
    t = re.split(r'[，,。：:！!？?\s]+', nm)[0].strip()
    if t and t not in cands:
        cands.append(t)
    lst = []
    for cn in cands:
        try:
            r = o.searchContent(cn, False, '1')
        except Exception:
            r = None
        if isinstance(r, dict) and (r.get('list') or []):
            lst = r.get('list') or []
            break
    if not lst:
        _MO_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    # 同名优先，其余按搜索序依次试；只要哪条真出了夸克/UC 链接就用它
    order = [it for it in lst[:6]
             if re.sub(r'\s+', '', str(it.get('vod_name') or '')) == key]
    order += [it for it in lst[:6] if it not in order]
    v = None
    for it in order:
        try:
            d = o.detailContent([it['vod_id']]) or {}
            cand = (d.get('list') or [None])[0]
        except Exception:
            cand = None
        if cand and '木偶·' in str(cand.get('vod_play_from') or ''):
            v = cand
            break
    if not v:
        _MO_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_MO_D) > 40:
        _MO_D.clear()
    _MO_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _mo_line_list(nm):
    """木偶两条线：[(显示名, 线路代码, 集数)]"""
    def _pick(frs, urs):
        out = []
        for f, u in zip(frs, urs):
            if '夸克' in str(f):
                code = 'm0'
            elif 'UC' in str(f):
                code = 'm1'
            else:
                continue
            n = len([x for x in str(u).split('#') if x])
            if n:
                out.append((str(f), code, n))
        return out
    o, frs, urs = _mo_detail(nm)
    out = _pick(frs, urs)
    if not out:
        # 详情页偶尔被站点限流拿到「提示」页，清缓存再抓一次
        try:
            _MO_D.pop(nm, None)
            o, frs, urs = _mo_detail(nm)
            out = _pick(frs, urs)
        except Exception:
            out = []
    return out


def _mo_play(nm, ep, code):
    o, frs, urs = _mo_detail(nm)
    if not frs:
        return None
    want = '夸克' if code == 'm0' else 'UC'
    for f, u in zip(frs, urs):
        if want not in str(f):
            continue
        segs = [x for x in str(u).split('#') if x]
        if not segs:
            continue
        _epi = int(ep)
        if _epi < 1 or _epi > len(segs):
            return None
        k = _epi - 1
        seg = segs[k].split('$', 1)[-1]
        try:
            res = o.playerContent(f, seg, None) or {}
        except Exception:
            continue
        if str(res.get('url') or '').startswith('http'):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None



# ---------------- 华艺·蓝光4K（四源4K 里的 华谊 AppDrama）：详情页独立一条 ----------------
# 逻辑在 src/huayi4k.py（从稀饭聚合四源4K 抽出，只跑华谊一路，直链已验证可播）
_HY_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/huayi4k.py')
_HY_OBJ = {'o': None}
_HY_D = {}
_HY_LAB = '华艺·蓝光4K'


def _hy_obj():
    if _HY_OBJ['o'] is not None:
        return _HY_OBJ['o'] or None
    _HY_OBJ['o'] = False
    try:
        import os as _os
        src = None
        _loc = _os.environ.get('HY_SRC')
        if _loc and _os.path.exists(_loc):
            src = open(_loc, encoding='utf-8').read()
        if not src:
            src = _xmf_get(_HY_URL)
        ns = {'__name__': 'hy_emb'}
        exec(compile(src, 'hy_emb.py', 'exec'), ns)
        cl = ns['Spider']()
        try:
            cl.init('')
        except Exception:
            pass
        _HY_OBJ['o'] = cl
        return cl
    except Exception:
        return None


def _hy_detail(nm):
    if nm in _HY_D:
        return _HY_D[nm] or None
    cl = _hy_obj()
    if not cl or not nm:
        return None
    try:
        res = cl.searchContent(nm, False, '1') or {}
        vid = ''
        for c in (res.get('list') or [])[:12]:
            if str(c.get('vod_name') or '').strip() == nm:
                vid = str(c.get('vod_id') or '')
                break
        if not vid:
            _HY_D[nm] = False
            return None
        d = cl.detailContent([vid]) or {}
        v = (d.get('list') or [{}])[0]
        fl = str(v.get('vod_play_from') or '').split('$$$')
        ul = str(v.get('vod_play_url') or '').split('$$$')
        if not fl or not ul or not ul[0]:
            _HY_D[nm] = False
            return None
        _HY_D[nm] = (fl[0], ul[0])
    except Exception:
        _HY_D[nm] = False
        return None
    while len(_HY_D) > 30:
        _HY_D.pop(next(iter(_HY_D)), None)
    return _HY_D[nm]


def _hy_line_list(nm):
    got = _hy_detail(nm)
    if not got:
        return []
    cnt = len([x for x in str(got[1]).split('#') if x])
    return [(got[0] or _HY_LAB, 0, cnt)] if cnt else []


def _hy_play(nm, ep):
    got = _hy_detail(nm)
    if not got:
        return None
    cl = _hy_obj()
    if not cl:
        return None
    segs = [x for x in str(got[1]).split('#') if x]
    try:
        _ep = int(ep)
    except Exception:
        _ep = 1
    if not (0 < _ep <= len(segs)):
        return None
    tok = segs[_ep - 1].split('$', 1)[-1]
    try:
        r = cl.playerContent(got[0], tok, None)
    except Exception:
        return None
    if isinstance(r, dict) and str(r.get('url') or '').startswith('http'):
        r.setdefault('parse', 0)
        r.setdefault('jx', 0)
        r.setdefault('header', {'User-Agent': 'okhttp/4.12.0'})
        return r
    return None


# ---------------- 河豚4K（河豚4K2 protobuf 协议）：详情页第 3 条「河豚·蓝光4K」 ----------------
# 逻辑在 src/hetun4k.py，按需拉下来用；取不到片/取不到流就退片帝，不空线。
_HT_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/hetun4k.py')
_HT_OBJ = {'o': None}
_HT_D = {}
_HT_DOWN = [0.0]
_HT_NOISE = re.compile(r"[\u300a\u300b()\uff08\uff09\\[\\]\u3010\u3011:\uff1a\u00b7,\uff0c\u3001!\uff01?\uff1f'\"\s]")


def _ht_obj():
    if _HT_OBJ['o'] is not None:
        return _HT_OBJ['o'] or None
    _HT_OBJ['o'] = False
    try:
        src = _xmf_get(_HT_URL)
        ns = {'__name__': 'ht_emb'}
        exec(compile(src, 'ht_emb.py', 'exec'), ns)
        _HT_OBJ['o'] = ns['Hetun']()
        return _HT_OBJ['o']
    except Exception:
        return None


def _ht_norm(text):
    return _HT_NOISE.sub('', str(text or '')).lower()


def _ht_lines(name):
    """河豚搜索 -> 取「蓝光4K」这条线路的剧集 [(集名, token)]。"""
    if name in _HT_D:
        return _HT_D[name] or None
    if not name or time.time() < _HT_DOWN[0]:
        return None
    o = _ht_obj()
    if not o:
        return None
    try:
        hits = o.search(name) or []
    except Exception:
        _HT_DOWN[0] = time.time() + 600
        _HT_D[name] = False
        return None
    target = _ht_norm(name)
    vid, score0 = '', 0.0
    for v, title in hits:
        other = _ht_norm(title)
        if not other:
            continue
        if other == target:
            vid = str(v)
            break
        if target and (target in other or other in target):
            hit = min(len(target), len(other)) / float(max(len(target), len(other)))
            if hit >= 0.82 and hit > score0:
                vid, score0 = str(v), hit
    if not vid:
        _HT_D[name] = False
        return None
    try:
        lines = o.lines(vid) or []
    except Exception:
        _HT_D[name] = False
        return None
    pick = [kv for kv in lines if '4K' in str(kv[0]).upper()]
    seq = ([kv for kv in pick if '蓝光4K' in str(kv[0])] + pick) if pick else []
    if not seq:
        _HT_D[name] = False
        return None
    flag, eps = seq[0]
    eps = [e for e in eps if e and e[1]]
    if not eps:
        _HT_D[name] = False
        return None
    _HT_D[name] = (flag, eps)
    while len(_HT_D) > 40:
        _HT_D.pop(next(iter(_HT_D)), None)
    return _HT_D[name]


def _ht_play(name, ep):
    got = _ht_lines(name)
    if not got:
        return None
    flag, eps = got
    _epi = int(ep)
    if _epi < 1 or _epi > len(eps):
        return None
    k = _epi - 1
    o = _ht_obj()
    if not o:
        return None
    try:
        r = o.play(flag, eps[k][1])
    except Exception:
        return None
    if not r or not str(r.get('url') or '').startswith('http'):
        return None
    return r


# ---------------- 咖啡4K（咖啡/咕噜 4K 同源 GuluSpiderV2）：详情页第 4 条「咖啡·4K」 ----------------
_KF_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/co4k.py')
_KF_OBJ = {'o': None}
_KF_D = {}
_KF_NOISE = re.compile(r"[\u300a\u300b()\uff08\uff09\\[\\]\u3010\u3011:\uff1a\u00b7,\uff0c\u3001!\uff01?\uff1f'\"\s]")
_KF_LAB = ('咖啡4K超清', '咖啡4K', '玫瑰4K', '新咕噜4K', '咕噜4K-2', '咕噜4K', '鲸宝4K')


def _kf_obj():
    if _KF_OBJ['o'] is not None:
        return _KF_OBJ['o'] or None
    _KF_OBJ['o'] = False
    try:
        src = _xmf_get(_KF_URL)
        ns = {'__name__': 'kf_emb'}
        exec(compile(src, 'kf_emb.py', 'exec'), ns)
        cl = ns['GuluSpiderV2']()
        try:
            cl.init('')
        except Exception:
            pass
        _KF_OBJ['o'] = cl
        return cl
    except Exception:
        return None


def _kf_norm(t):
    return _KF_NOISE.sub('', str(t or '')).lower()


def _kf_lines(name):
    """咖啡4K：按片名取「咖啡4K超清/玫瑰4K」草的剧集 [(集名, 原始串)]"""
    if name in _KF_D:
        return _KF_D[name] or None
    cl = _kf_obj()
    if not cl or not name:
        return None
    try:
        res = cl.searchContent(name, False) or {}
    except Exception:
        _KF_D[name] = False
        return None
    target = _kf_norm(name)
    vid = ''
    best = 0.0
    for c in (res.get('list') or [])[:20]:
        other = _kf_norm(c.get('vod_name'))
        if not other or not c.get('vod_id'):
            continue
        if other == target:
            vid = str(c.get('vod_id'))
            break
        if target and (target in other or other in target):
            hit = min(len(target), len(other)) / float(max(len(target), len(other)))
            if hit >= 0.86 and hit > best:
                vid, best = str(c.get('vod_id')), hit
    if not vid:
        _KF_D[name] = False
        return None
    try:
        d = cl.detailContent([vid]) or {}
    except Exception:
        _KF_D[name] = False
        return None
    v = (d.get('list') or [{}])[0]
    fv = str(v.get('vod_play_from') or '').split('$$$')
    uv = str(v.get('vod_play_url') or '').split('$$$')
    pick, other4k = [], []
    for i, lab in enumerate(fv):
        lab = lab.strip()
        if i >= len(uv) or not uv[i].strip():
            continue
        if any(k in lab for k in _KF_LAB):
            pick.append((lab, uv[i]))
        elif '4K' in lab.upper():
            other4k.append((lab, uv[i]))
    order = sorted(pick, key=lambda t: _KF_LAB.index(t[0]) if t[0] in _KF_LAB else 9)
    seq = order or other4k
    if not seq:
        _KF_D[name] = False
        return None
    flag, block = seq[0]
    eps = []
    for j, e in enumerate(str(block).split('#')):
        if '$' not in e:
            continue
        lb, raw = e.split('$', 1)
        raw = raw.strip()
        if raw:
            eps.append((lb or ('第%d集' % (j + 1)), raw))
    if not eps:
        _KF_D[name] = False
        return None
    _KF_D[name] = (flag, eps)
    while len(_KF_D) > 40:
        _KF_D.pop(next(iter(_KF_D)), None)
    return _KF_D[name]


_KF_LIVE = {}


def _kf_ok(url):
    """咖啡4K 后端会吐同一个已 404 的 mp4（全站同一文件），探测不过就退橘汁，别让用户转圈"""
    u = str(url or '')
    if not u.startswith('http'):
        return False
    if u in _KF_LIVE:
        return _KF_LIVE[u]
    ok = False
    try:
        req = urllib.request.Request(u, headers={
            'User-Agent': 'Dalvik/2.1.0 (Linux; U; Android 11; Pixel 4)',
            'Range': 'bytes=0-1023'})
        with urllib.request.urlopen(req, timeout=12) as r:
            head = r.read(1024)
            ok = bool(head) and (head[4:8] == b'ftyp' or head.startswith(b'#EXTM3U')) or str(getattr(r, 'status', 200)) == '200'
            ok = bool(head) and (head[4:8] == b'ftyp' or head.startswith(b'#EXTM3U'))
    except Exception:
        ok = False
    if len(_KF_LIVE) > 200:
        _KF_LIVE.clear()
    _KF_LIVE[u] = ok
    return ok


def _kf_play(name, ep):
    got = _kf_lines(name)
    if not got:
        return None
    flag, eps = got
    _epi = int(ep)
    if _epi < 1 or _epi > len(eps):
        return None
    k = _epi - 1
    cl = _kf_obj()
    if not cl:
        return None
    try:
        r = cl.playerContent(flag, eps[k][1]) or {}
    except Exception:
        return None
    u = str(r.get('url') or '')
    if not u.startswith('http') or not _kf_ok(u):
        return None
    return {'url': u, 'headers': r.get('header') or {}, 'name': eps[k][0], 'flag': flag}


def _xmf_resolve(nm, ep, li):
    code = str(li or '')
    if code in ('m0', 'm1'):
        # 木偶：夸克 / UC 各一条；木偶是 H.265 4K，解不了就退觅盘 H.264，别黑屏
        try:
            r = _mo_play(nm, ep, code)
            if r:
                return r
        except Exception:
            pass
        try:
            return _hj_play(nm, ep) or None
        except Exception:
            return None
    if code.startswith('h'):
        # 觅盘第 N 条线：网盘文件够就用自己的，不够（集数已按官方补齐）就退回官方 4K
        _r = None
        try:
            _r = _hj_play_idx(nm, ep, int(code[1:]))
        except Exception:
            _r = None
        if _r:
            return _r
        for _s in ('mn0', 'mn1', 'jz'):
            try:
                if _s == 'mn0':
                    _r = _mino_play(nm, ep, 0, idx=0)
                elif _s == 'mn1':
                    _r = _mino_play(nm, ep, 1, idx=1)
                else:
                    _r = _jz_play(nm, ep)
                if _r:
                    return _r
            except Exception:
                continue
        return None
    if str(li or '').startswith('t'):
        try:
            _rt = _tx4k_play(nm, ep)
            if _rt:
                return _rt
        except Exception:
            pass
        for _s in ('hj0', 'mn0', 'mn1'):
            try:
                if _s == 'hj0':
                    _rt = _hj_play_idx(nm, ep, 0)
                elif _s == 'mn0':
                    _rt = _mino_play(nm, ep, 0, idx=0)
                else:
                    _rt = _mino_play(nm, ep, 1, idx=1)
                if _rt:
                    return _rt
            except Exception:
                continue
        return None
    if code.startswith('b'):
        _rb = None
        try:
            _rb = _bl_play_idx(nm, ep, int(code[1:]) if code[1:].isdigit() else 0)
        except Exception:
            _rb = None
        if _rb:
            return _rb
        for _s in ('q0', 'hj0', 'mn0', 'mn1'):
            try:
                if _s == 'q0':
                    _rb = _qp_play_idx(nm, ep, 0)
                elif _s == 'hj0':
                    _rb = _hj_play_idx(nm, ep, 0)
                elif _s == 'mn0':
                    _rb = _mino_play(nm, ep, 0, idx=0)
                else:
                    _rb = _mino_play(nm, ep, 1, idx=1)
                if _rb:
                    return _rb
            except Exception:
                continue
        return None
    if code.startswith('q'):
        # 趣盘补线：网盘没这一集就退觅盘、再退官方
        _r = None
        try:
            _r = _qp_play_idx(nm, ep, int(code[1:]))
        except Exception:
            _r = None
        if _r:
            return _r
        for _s in ('hj0', 'mn0', 'mn1'):
            try:
                if _s == 'hj0':
                    _r = _hj_play_idx(nm, ep, 0)
                elif _s == 'mn0':
                    _r = _mino_play(nm, ep, 0, idx=0)
                else:
                    _r = _mino_play(nm, ep, 1, idx=1)
                if _r:
                    return _r
            except Exception:
                continue
        return None
    if code.startswith('p'):
        # 旧片帝 id 统一走橘汁
        try:
            return _jz_play(nm, ep)
        except Exception:
            return None
    if code.startswith('y'):
        # 华艺·蓝光4K；没这一集就退觅盘/橘汁
        _r = None
        try:
            _r = _hy_play(nm, ep)
        except Exception:
            _r = None
        if _r:
            return _r
        for _s in ('mn0', 'mn1'):
            try:
                _r = _mino_play(nm, ep, 0 if _s == 'mn0' else 1, idx=0 if _s == 'mn0' else 1)
                if _r:
                    return _r
            except Exception:
                continue
        try:
            return _jz_play(nm, ep)
        except Exception:
            return None
    if code.startswith('x'):
        # 小苹果·真蓝光4K；它没这一集就退觅盘/官方
        _r = None
        try:
            _r = _xpg_play(nm, ep, int(code[1:]))
        except Exception:
            _r = None
        if _r:
            return _r
        for _s in ('hj0', 'mn0', 'mn1'):
            try:
                if _s == 'hj0':
                    _r = _hj_play_idx(nm, ep, 0)
                elif _s == 'mn0':
                    _r = _mino_play(nm, ep, 0, idx=0)
                else:
                    _r = _mino_play(nm, ep, 1, idx=1)
                if _r:
                    return _r
            except Exception:
                continue
        return None
    try:
        li = int(li)
    except Exception:
        li = 0
    # 每条线「自己的源优先，其余源兜底」，避免某站缺片就只剩空线
    chains = {
        0: ('mn0', 'jz'),
        1: ('mn1', 'jz'),
        2: ('ht', 'jz', 'mn1'),
        3: ('jz', 'hj', 'mn1'),
        4: ('sx',),
    }
    for src in chains.get(li, ('jz', 'hj', 'mn1')):
        try:
            if src == 'mn0':
                r = _mino_play(nm, ep, 0, idx=0)
            elif src == 'mn1':
                r = _mino_play(nm, ep, 1, idx=1)
            elif src == 'ht':
                r = _ht_play(nm, ep)
            elif src == 'hy':
                r = _hy_play(nm, ep)
            elif src == 'pd':
                r = _pd_play(nm, ep)
            elif src == 'jz':
                r = _jz_play(nm, ep)
            elif src == 'sx':
                r = _sx_play(nm, ep)
            else:
                r = _hj_play(nm, ep)
            if r and str(r.get('url') or '').startswith('http'):
                return r
        except Exception:
            continue
    return None



def _dedup_lines(froms, urls):
    """详情页线路去重：同名或同播放地址组的线路只保留第一条"""
    seen_n, seen_u, nf, nu = set(), set(), [], []
    for f, u in zip(froms, urls):
        f, u = (f or '').strip(), (u or '').strip()
        if not f or not u:
            continue
        if f in seen_n or u in seen_u:
            continue
        seen_n.add(f); seen_u.add(u); nf.append(f); nu.append(u)
    return nf, nu


def _xmf_patch_detail(self, ids):
    try:
        _raw = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        if isinstance(_raw, str) and _raw.startswith('XF|'):
            r = _xf_detail(_raw[3:])
            _it = (r.get('list') or [{}])[0]
            if _it:
                _fr = _it.get('vod_play_from') or ''
                _pu = _it.get('vod_play_url') or ''
                _new = []
                for _grp in _pu.split('$$$'):
                    _segs = []
                    for _sg in _grp.split('#'):
                        if '$' in _sg:
                            _t, _sid = _sg.split('$', 1)
                            _segs.append('%s$XF|%s' % (_t, _sid))
                        elif _sg:
                            _segs.append('XF|' + _sg)
                    _new.append('#'.join(_segs))
                _it['vod_play_url'] = '$$$'.join(_new)
                _it['vod_play_from'] = _fr
            return r
    except Exception:
        pass
    r = _XMF_ORIG_DETAIL(self, ids)
    try:
        it = (r.get('list') or [{}])[0]
        nm = str(it.get('vod_name') or '').replace('|', ' ')
        old = (it.get('vod_play_url') or '').split('$$$')[0]
        orig_from = ((it.get('vod_play_from') or '').split('$$$') or [''])[0]
        raw_segs = []
        for seg in [x for x in old.split('#') if x]:
            raw_segs.append(seg.split('$', 1)[-1] if '$' in seg else seg)
        eps = []
        for k, seg in enumerate([s for s in old.split('#') if s], 1):
            t = seg.split('$')[0] if '$' in seg else seg
            t = re.sub(r'\s+', ' ', t).strip()
            if not re.search(r'\d', t):
                t = '第%d集' % k
            eps.append(t)
        if nm and eps:
            parts = []
            _names = []
            for li in range(len(_XMF_LINES) - 1):
                _names.append(_XMF_LINES[li])
                parts.append('#'.join(
                    '%s$XMF|%s|%d|%d' % (t, nm, k + 1, li)
                    for k, t in enumerate(eps)))
            _sxx = []
            try:
                _sxx = _run_to(lambda: _sx_line_list(nm), 5) or []
            except Exception:
                _sxx = []
            _res = _multi({'hj': lambda: _hj_line_list(nm),
                           'xpg': lambda: _xpg_line_list(nm)}, 3.8)
            _hjx = _res.get('hj') or []
            if _sxx:
                for label, idx, cnt in _sxx:
                    _names.append(label)
                    parts.append('#'.join(
                        '第%d集$XMF|%s|%d|4' % (k + 1, nm, k + 1)
                        for k in range(cnt)))
            else:
                _names.append('双星·夸克4K')
                parts.append('#'.join(
                    '第%d集$XMF|%s|%d|4' % (k + 1, nm, k + 1) for k in range(len(eps))))
            if _hjx:
                for label, idx, cnt in _hjx:
                    if cnt < len(eps):
                        cnt = len(eps)
                    _names.append(label)
                    parts.append('#'.join(
                        '第%d集$XMF|%s|%d|h%d' % (k + 1, nm, k + 1, idx)
                        for k in range(cnt)))
            else:
                _names.append(_XMF_LINES[-1])
                parts.append('#'.join(
                    '%s$XMF|%s|%d|h0' % (t, nm, k + 1)
                    for k, t in enumerate(eps)))
            # 趣盘单独给更长预算：它要搜分享+扫全部文件，塞在 3.8 秒里会被整块丢掉
            _qpx = _run_to(lambda: _bl_line_list(nm), 8.0) or []  # 八零：八零站云盘 -> 夸克文件
            _xpx = _res.get('xpg') or []
            # 华艺·蓝光4K：常驻一条（和真蓝光一样，先挂线，点开再解析片源）
            _names.append(_HY_LAB)
            parts.append('#'.join(
                '第%d集$XMF|%s|%d|y' % (k + 1, nm, k + 1)
                for k in range(len(eps))))
            for label, idx, cnt in _xpx:
                _names.append(label)
                parts.append('#'.join(
                    '第%d集$XMF|%s|%d|x%d' % (k + 1, nm, k + 1, idx)
                    for k in range(cnt)))
            for label, idx, cnt in _qpx:
                if cnt < len(eps) and len(eps) >= 5:
                    cnt = len(eps)
                _names.append(label)
                parts.append('#'.join(
                    '第%d集$XMF|%s|%d|b%d' % (k + 1, nm, k + 1, idx)
                    if '八零' in str(label) else
                    '第%d集$XMF|%s|%d|q%d' % (k + 1, nm, k + 1, idx)
                    for k in range(cnt)))
            _fl, _ul = _dedup_lines(_names, parts)
            # 趣盘提到第 2 条：线太多时它排在最后，壳的线路栏根本滑不到
            for _i2 in range(2, len(_fl)):
                if '趣盘' in _fl[_i2]:
                    _fl.insert(1, _fl.pop(_i2))
                    _ul.insert(1, _ul.pop(_i2))
                    break
            # 真蓝光/华艺固定靠前：线一多，壳的线路栏滑不到就等于没有
            for _kw in ('真蓝光', '华艺', '八零'):
                for _i4 in range(1, len(_fl)):
                    if _kw in _fl[_i4]:
                        _pos = {'真蓝光': 1, '华艺': 2, '八零': 3}.get(_kw, 3)
                        if _i4 > _pos:
                            _fl.insert(_pos, _fl.pop(_i4))
                            _ul.insert(_pos, _ul.pop(_i4))
                        break
            it['vod_play_from'] = '$$$'.join(_fl)
            it['vod_play_url'] = '$$$'.join(_ul)
    except Exception:
        pass
    return r


def _xmf_patch_play(self, flag, id, vipFlags):
    try:
        if isinstance(id, str) and id.startswith('ORIG|'):
            parts = id.split('|', 2)
            of = parts[1] if len(parts) > 1 else ''
            oid = parts[2] if len(parts) > 2 else ''
            return _XMF_ORIG_PLAY(self, of, oid, vipFlags)
    except Exception:
        pass
    try:
        if isinstance(id, str) and id.startswith('XF|'):
            r = _xf_play(flag, id[3:])
            if r:
                return r
    except Exception:
        pass
    try:
        if isinstance(id, str) and id.startswith('XMF|'):
            _, nm, ep, li = id.split('|', 3)
            r = _xmf_resolve(nm, int(ep), li)
            if r:
                return r
    except Exception:
        pass
    return _XMF_ORIG_PLAY(self, flag, id, vipFlags)




def _pd_line_list(nm):
    """片帝·4K：只挂它自家的 4K 官方线（独立 CDN，不与其他线重合）"""
    ls = _pd_lines(nm)
    if not ls:
        return []
    for f, u in ls:
        if '4K' in str(f).upper() and '专享' not in str(f):
            n = len([x for x in str(u).split('#') if x])
            if n:
                return [('片帝·4K', 0, n)]
    return []


_XF_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
           'gaijinxiang/wmz-five-src/main/src/xifan_agg.py')
_XF_OBJ = {'o': None}


def _xf_q(fn, *a, **k):
    import contextlib
    import io
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*a, **k)
    except Exception:
        return None


def _xf_obj():
    """稀饭聚合（Kishuto 多源）：只借用它的搜索/详情/播放"""
    if _XF_OBJ['o'] is not None:
        return _XF_OBJ['o'] or None
    _XF_OBJ['o'] = False
    try:
        import requests as _rq
        src = None
        _loc = __import__('os').environ.get('XF_SRC')
        if _loc and __import__('os').path.exists(_loc):
            src = open(_loc, encoding='utf-8').read()
        if not src:
            src = _rq.get(_XF_URL, timeout=40).text
        ns = {'__name__': 'xf_emb'}
        exec(compile(src, 'xf_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _XF_OBJ['o'] = o
        return o
    except Exception:
        return None


def _xf_search(kw, limit=6):
    kw = re.sub(r'[&=]+', ' ', str(kw or '')).strip()
    if not kw:
        return []
    o = _xf_obj()
    if not o:
        return []
    r = _xf_q(o.searchContent, kw, False, '1')
    if not isinstance(r, dict):
        return []
    out = []
    _seen = set()
    for it in (r.get('list') or [])[:limit * 3]:
        nm = str(it.get('vod_name') or '').strip()
        vid = str(it.get('vod_id') or '').strip()
        if not nm or not vid:
            continue
        if nm in _seen:
            continue
        if '咕噜' in str(it.get('vod_remarks') or ''):
            continue
        _seen.add(nm)
        it = dict(it)
        it['vod_id'] = 'XF|' + vid
        it['vod_name'] = nm + '·4K聚合'
        it['vod_remarks'] = str(it.get('vod_remarks') or '')
        out.append(it)
        if len(out) >= limit:
            break
    _k = re.sub(r'\s+', '', kw)

    def _rk(it):
        _n = re.sub(r'\s+', '', str(it.get('vod_name') or '').replace('·4K聚合', ''))
        return 0 if _n == _k else (1 if _n.startswith(_k) or _k.startswith(_n) else 2)
    out = [x for x in out if _k in re.sub(r'\s+', '', str(x.get('vod_name') or ''))]
    out.sort(key=_rk)
    return out[:3]


def _xf_detail(vid):
    o = _xf_obj()
    if not o:
        return {'list': []}
    r = _xf_q(o.detailContent, [vid])
    if not isinstance(r, dict):
        return {'list': []}
    # 搜索页面不要咕噜：聚合详情里带「咕噜」的线路整条剔掉
    try:
        it = (r.get('list') or [{}])[0]
        fl = str(it.get('vod_play_from') or '').split('$$$')
        ul = str(it.get('vod_play_url') or '').split('$$$')
        keep_f, keep_u = [], []
        for i, f in enumerate(fl):
            if '咕噜' in f:
                continue
            keep_f.append(f)
            keep_u.append(ul[i] if i < len(ul) else '')
        if keep_f:
            it['vod_play_from'] = '$$$'.join(keep_f)
            it['vod_play_url'] = '$$$'.join(keep_u)
    except Exception:
        pass
    return r


def _xf_play(flag, sid):
    o = _xf_obj()
    if not o:
        return None
    r = _xf_q(o.playerContent, flag, sid, None)
    if not isinstance(r, dict):
        return None
    if str(r.get('url') or '').startswith('http'):
        r.setdefault('jx', 0)
        return r
    return None

_XPG_URL = ('https://gh-proxy.com/https://raw.githubusercontent.com/'
            'gaijinxiang/wmz-five-src/main/src/xpg4k.py')
_XPG_OBJ = {'o': None}


def _xpg_obj():
    if _XPG_OBJ['o'] is not None:
        return _XPG_OBJ['o'] or None
    _XPG_OBJ['o'] = False
    try:
        import requests as _rq
        src = None
        _loc = __import__('os').environ.get('XPG_SRC')
        if _loc and __import__('os').path.exists(_loc):
            src = open(_loc, encoding='utf-8').read()
        if not src:
            src = _rq.get(_XPG_URL, timeout=30).text
        ns = {'__name__': 'xpg_emb'}
        exec(compile(src, 'xpg_emb.py', 'exec'), ns)
        o = ns['Spider']()
        try:
            o.init('')
        except Exception:
            pass
        _XPG_OBJ['o'] = o
        return o
    except Exception:
        return None


_XPG_D = {}
_XPG_TTL = 240


def _xpg_detail(nm):
    """小苹果：按片名取详情 -> (对象, 线路名, 选集串)"""
    now = time.time()
    c = _XPG_D.get(nm)
    if c and now - c[0] < _XPG_TTL:
        return c[1], c[2], c[3]
    o = _xpg_obj()
    if not o:
        return None, [], []
    cands = [nm]
    m = re.search(r'《([^》]{1,30})》', nm)
    if m:
        cands.append(m.group(1).strip())
    t = re.split(r'[，,。：:！!？?\s]+', nm)[0].strip()
    if t and t not in cands:
        cands.append(t)
    lst = []
    for cn in cands:
        try:
            r = o.searchContent(cn, False, '1')
        except Exception:
            r = None
        if isinstance(r, dict) and (r.get('list') or []):
            lst = r.get('list') or []
            break
    if not lst:
        _XPG_D[nm] = (now, None, [], [])
        return None, [], []
    key = re.sub(r'\s+', '', nm)
    pick = None
    for it in lst[:6]:
        if re.sub(r'\s+', '', str(it.get('vod_name') or '')) == key:
            pick = it
            break
    if pick is None:
        pick = lst[0]
    try:
        d = o.detailContent([pick.get('vod_id')]) or {}
        v = (d.get('list') or [None])[0]
    except Exception:
        v = None
    if not v:
        _XPG_D[nm] = (now, None, [], [])
        return None, [], []
    frs = [x for x in (v.get('vod_play_from') or '').split('$$$') if x]
    urs = (v.get('vod_play_url') or '').split('$$$')
    if len(_XPG_D) > 40:
        _XPG_D.clear()
    _XPG_D[nm] = (now, o, frs, urs)
    return o, frs, urs


def _xpg_k4(f):
    s = str(f).upper()
    return ('4K' in s) or ('2160' in s)


def _xpg_line_list(nm):
    """真蓝光4K：优先站点自带的「真蓝光4K」，没有才退 4K 专线"""
    o, frs, urs = _xpg_detail(nm)
    out = []
    if not frs:
        return out
    picks = [i for i, f in enumerate(frs) if '真蓝光' in str(f)]
    if picks:
        for i in picks[:2]:
            n = len([x for x in str(urs[i]).split('#') if x]) if i < len(urs) else 0
            if n:
                out.append(('真蓝光4K', i, n))
        return out
    # 站点这版没挂「真蓝光4K」时，用它的 4K 专线顶上，但线名固定叫真蓝光4K
    for i, f in enumerate(frs):
        if _xpg_k4(f):
            n = len([x for x in str(urs[i]).split('#') if x]) if i < len(urs) else 0
            if n:
                out.append(('真蓝光4K', i, n))
                break
    return out


def _xpg_ok(url, hdr=None):
    try:
        import requests as _rq
        r = _rq.get(url, headers=dict(hdr or {}), timeout=5, stream=True)
        ok = r.status_code < 400
        try:
            r.close()
        except Exception:
            pass
        return ok
    except Exception:
        return False


def _xpg_play(nm, ep, idx=None):
    o, frs, urs = _xpg_detail(nm)
    if not frs:
        return None
    cand = []
    if idx is not None and 0 <= idx < len(frs):
        cand.append(idx)
    for i, f in enumerate(frs):
        if i not in cand and _xpg_k4(f):
            cand.append(i)
    for i in cand[:4]:
        segs = [x for x in str(urs[i]).split('#') if x] if i < len(urs) else []
        _epi = int(ep)
        if not segs or _epi < 1 or _epi > len(segs):
            continue
        seg = segs[_epi - 1].split('$', 1)[-1]

        def _call(_f=frs[i], _s=seg):
            try:
                return o.playerContent(_f, _s, None) or {}
            except Exception:
                return {}

        try:
            res = _run_to(_call, 8) or {}
        except Exception:
            res = {}
        url = str(res.get('url') or '')
        if not url.startswith('http'):
            continue
        hdr = res.get('header') or {}
        if _xpg_ok(url, hdr):
            res.setdefault('parse', 0)
            res.setdefault('jx', 0)
            return res
    return None

_XF_ORIG_SEARCH = Spider.searchContent


def _xf_patch_search(self, key, quick=False, pg='1'):
    base = {}
    try:
        base = _XF_ORIG_SEARCH(self, key, quick, pg) or {}
    except Exception:
        base = {}
    try:
        has = base.get('list') or []
        if len(has) < 5:
            extra = _xf_search(key)
            if extra:
                base.setdefault('list', [])
                known = set(str(x.get('vod_name') or '').strip() for x in base['list'])
                for it in extra:
                    nm = str(it.get('vod_name') or '')
                    if nm in known:
                        continue
                    known.add(nm)
                    base['list'].append(it)
                base.setdefault('page', 1)
                base.setdefault('pagecount', 1)
                base.setdefault('limit', 20)
                base.setdefault('total', len(base['list']))
    except Exception:
        pass
    return base


Spider.searchContent = _xf_patch_search
_XMF_ORIG_DETAIL = Spider.detailContent
_XMF_ORIG_PLAY = Spider.playerContent
Spider.detailContent = _xmf_patch_detail
Spider.playerContent = _xmf_patch_play
