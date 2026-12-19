# -*- coding: utf-8 -*-
"""把咕噜咕噜的列表+详情抓成静态镜像（供国内免翻墙直连）。

输出到 ../mirror/：
  index.json     列表索引（片名/分类/年代/简介/主演/评分/id）
  d/<n>.json.gz  详情分桶（按 id 哈希分桶，源端按需只拉一个桶）

用法：
  python3 mirror_build.py --pages 6 --cats 1,2,3,4,5
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import glgl_relay as gulu  # noqa: E402

OUT = os.path.abspath(os.path.join(HERE, "..", "mirror"))
SHARDS = 16
# 详情里保留的线路（按优先级），其余丢弃以控制体积
KEEP_LINE_MARKS = ("4K", "蓝光", "暴风", "自建", "VIP", "神话")
MAX_LINES = 6

_lock = threading.Lock()
_stat = {"list": 0, "detail": 0, "fail": 0}


def build_spider():
    sp = gulu.Spider()
    sp.init("")
    sp.protocol.timeout = 12
    sp.searchContent("测试", False, "1")  # 触发 boot，顺便预热
    return sp


def grab_lists(sp, cats, pages):
    """抓分类列表，返回 {id: item}"""
    items = {}
    for tid in cats:
        for pg in range(1, pages + 1):
            try:
                res = sp.categoryContent(tid, str(pg), False, "")
            except Exception as e:
                print("  list %s p%s ERR %s" % (tid, pg, str(e)[:60]))
                continue
            lst = res.get("list") or []
            if not lst:
                break
            for it in lst:
                vid = str(it.get("vod_id") or "")
                if vid and vid not in items:
                    it["vod_type_id"] = tid
                    items[vid] = it
            print("  list %s p%s -> %d (总 %d)" % (tid, pg, len(lst), len(items)))
            if len(lst) < 20:
                break
    _stat["list"] = len(items)
    return items


def slim_detail(d, keep_ids):
    """裁剪详情：只留必要字段 + 前几条线路"""
    froms = (d.get("vod_play_from") or "").split("$$$")
    urls = (d.get("vod_play_url") or "").split("$$$")
    pairs = list(zip(froms, urls))
    # 按优先级排序后截断
    def rank(p):
        nm = p[0]
        for i, mk in enumerate(KEEP_LINE_MARKS):
            if mk in nm:
                return i
        return 99
    pairs = [p for p in pairs if p[0] and p[1]]
    pairs.sort(key=rank)
    pairs = pairs[:MAX_LINES]
    out = {k: d.get(k) for k in (
        "vod_id", "vod_name", "vod_pic", "vod_year", "vod_area", "vod_lang",
        "vod_remarks", "vod_actor", "vod_director", "vod_content", "type_name")}
    out["vod_play_from"] = "$$$".join(p[0] for p in pairs)
    out["vod_play_url"] = "$$$".join(p[1] for p in pairs)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=6)
    ap.add_argument("--cats", default="1,2,3,4,5")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    cats = [c for c in args.cats.split(",") if c]

    t0 = time.time()
    sp = build_spider()
    print("boot ok %0.1fs" % (time.time() - t0))
    items = grab_lists(sp, cats, args.pages)
    print("列表 %d 部，开始抓详情" % len(items))

    details = {}

    def work(vid):
        for attempt in range(3):
            try:
                r = sp.detailContent([vid])
                d = (r.get("list") or [None])[0]
                if d:
                    with _lock:
                        details[vid] = slim_detail(d, items)
                        _stat["detail"] += 1
                        if _stat["detail"] % 50 == 0:
                            print("  详情 %d/%d  %0.0fs" % (
                                _stat["detail"], len(items), time.time() - t0))
                    return
            except Exception:
                time.sleep(0.8 * (attempt + 1))
        with _lock:
            _stat["fail"] += 1

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(work, list(items.keys())))

    os.makedirs(os.path.join(OUT, "d"), exist_ok=True)
    index = []
    shards = {i: {} for i in range(SHARDS)}
    for vid, it in items.items():
        d = details.get(vid)
        if not d:
            continue
        index.append({
            "id": vid,
            "name": it.get("vod_name") or "",
            "remarks": it.get("vod_remarks") or "",
            "pic": it.get("vod_pic") or "",
            "year": it.get("vod_year") or "",
            "area": it.get("vod_area") or "",
            "type_name": it.get("type_name") or "",
            "type_id": it.get("vod_type_id") or "",
            "actor": (it.get("vod_actor") or "")[:60],
            "director": (it.get("vod_director") or "")[:40],
            "score": it.get("vod_score") or "",
        })
        shards[int(vid) % SHARDS if vid.isdigit() else hash(vid) % SHARDS][vid] = d

    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": int(time.time()), "count": len(index),
                   "shards": SHARDS, "list": index}, f, ensure_ascii=False)

    total = 0
    for n, bucket in shards.items():
        raw = json.dumps(bucket, ensure_ascii=False).encode("utf-8")
        p = os.path.join(OUT, "d", "%d.json.gz" % n)
        with gzip.open(p, "wb", compresslevel=9) as f:
            f.write(raw)
        total += os.path.getsize(p)
    print("完成：列表 %d / 详情 %d / 失败 %d，分桶体积 %.1fMB，耗时 %0.0fs" % (
        _stat["list"], _stat["detail"], _stat["fail"], total / 1048576, time.time() - t0))


if __name__ == "__main__":
    main()
