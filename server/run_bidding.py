# -*- coding: utf-8 -*-
"""招标信息采集（独立表/采集器，数据不与标的库混）。

两种用法：
  1) 统一入口：run_daily.py 会调用本文件的 collect_bidding(cfg, store)，
     一次运行同时完成标的更新 + 招标采集（推荐，日常只需跑 run_daily.py）。
  2) 单独调试：python run_bidding.py [--stats]  只跑招标，不碰标的库。
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import load_config, ROOT
from db.store import Store
from collectors.bidding import build_bidding_collectors
from bidding_cache import save_cache


def collect_bidding(cfg: dict, store: Store | None = None) -> dict:
    """执行一次招标采集：抓取 → 入库(bidding_notices) → 写缓存文件。

    参数 store 由统一入口传入（复用同一个 Store 连接）；单独运行时自建。
    返回统计 dict，便于上层汇总日志。不抛异常：单源失败会被隔离并记录。
    """
    if not cfg.get("bidding", {}).get("enabled", False):
        return {"skipped": True, "reason": "bidding.enabled=false", "new": 0, "total": 0}

    own_store = store is None
    if own_store:
        db_path = os.path.join(ROOT, cfg.get("storage", {}).get("db_path", "data/listings.db"))
        store = Store(db_path)

    collectors = build_bidding_collectors(cfg)
    if not collectors:
        return {"skipped": True, "reason": "no enabled bidding sources", "new": 0, "total": 0}

    total_new = 0
    all_items = []
    source_status = {}
    for c in collectors:
        print(f"\n[招标采集] {c.name} 开始...", flush=True)
        try:
            items = c.collect()
        except Exception as e:
            print(f"  失败: {str(e)[:150]}", flush=True)
            store.mark_source(c.name, f"error: {str(e)[:60]}", 0)
            source_status[c.name] = {"count": 0, "status": "error", "block_reason": str(e)[:200]}
            continue
        new = sum(1 for it in items if store.upsert_bidding(it))
        total_new += new
        block = getattr(c, "last_block_reason", "")
        status = "blocked" if block else "ok"
        if block:
            print(f"  风控降级: {block}", flush=True)
        store.mark_source(c.name, status, len(items))
        source_status[c.name] = {"count": len(items), "status": status, "block_reason": block}
        all_items.extend(items)
        print(f"  抓到 {len(items)} 条，其中新增 {new} 条", flush=True)

    # 本轮结果写入缓存文件（含空采集记录），保证"抓到过就有得看"
    cache = save_cache(all_items, source_status)
    print(f"\n[缓存] 已写入 {len(cache['items'])} 条 → data/bidding_cache.json"
          f"（更新于 {cache['updated_at']}）", flush=True)

    stats = store.bidding_stats()
    return {
        "skipped": False,
        "new": total_new,
        "total": stats["total"],
        "by_domain": stats["by_domain"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stats", action="store_true", help="只打印统计，不采集")
    args = ap.parse_args()

    cfg = load_config()
    db_path = os.path.join(ROOT, cfg.get("storage", {}).get("db_path", "data/listings.db"))
    store = Store(db_path)

    if args.stats:
        import json
        print(json.dumps(store.bidding_stats(), ensure_ascii=False, indent=2))
        return

    r = collect_bidding(cfg, store)
    if r.get("skipped"):
        print(f"招标采集跳过：{r['reason']}")
        return
    print(f"\n[完成] 本轮新增 {r['new']} 条，招标库共 {r['total']} 条")
    print(f"  领域分布: {r['by_domain']}")


if __name__ == "__main__":
    main()
