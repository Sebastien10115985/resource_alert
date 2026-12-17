# -*- coding: utf-8 -*-
"""招标信息文件缓存：采集结果落盘到 data/bidding_cache.json。

作用：
1. 每次采集（run_bidding.py）把所有源抓到的条目 + 时间戳写入缓存文件；
2. API 在数据库为空时从缓存读取兜底，保证"抓到过就有得看"；
3. 缓存文件是纯 JSON，可直接打开核对数据真伪。

缓存结构：
{
  "updated_at": "2026-12-17T10:30:00",
  "sources": {"bidding_huaan": {"count": 45, "new_count": 2, "reachable": true,
                               "status": "ok", "reason": "", "block_reason": "", "error": ""}, ...},
  "items": [ {...BiddingNotice.to_dict()...}, ... ]
}
"""
import json
import os

from common import ROOT, now_iso


def cache_path() -> str:
    return os.path.join(ROOT, "data", "bidding_cache.json")


def load_cache() -> dict:
    p = cache_path()
    if not os.path.exists(p):
        return {"updated_at": "", "sources": {}, "items": []}
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d.setdefault("updated_at", "")
        d.setdefault("sources", {})
        d.setdefault("items", [])
        return d
    except Exception:
        return {"updated_at": "", "sources": {}, "items": []}


def save_cache(items: list, sources: dict | None = None) -> dict:
    """用本轮采集结果整体覆盖缓存。items 为 BiddingNotice 或 dict。"""
    rows = []
    for it in items:
        rows.append(it.to_dict() if hasattr(it, "to_dict") else dict(it))
    data = {
        "updated_at": now_iso(),
        "sources": sources or {},
        "items": rows,
    }
    p = cache_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return data
