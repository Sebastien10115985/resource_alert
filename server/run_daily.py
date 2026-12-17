# -*- coding: utf-8 -*-
"""统一采集入口（一个命令同时拉取标的更新 + 招标信息）：
  标的库：采集 → 分类评分 → 入库/变更检测 → 优选 → 推送
  招标信息：采集 → 入库(bidding_notices) → 写缓存(含限流降级记录)
两者数据完全独立（独立表/采集器/API/Tab），只是共用这一个启动入口与去重基础设施。
用法：
  python run_daily.py            # 跑完整流程（两者都采集 + 推送）
  python run_daily.py --no-push  # 两者都采集，不推送
  python run_daily.py --dry      # 不采集，只用库里已有数据重算优选
  python run_daily.py --only-listings  # 只跑标的库（scheduler 标的 job 用，跳过招标段）
单独只跑招标（调试用）：python run_bidding.py
"""
import argparse
import sys
import os
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import load_config, ROOT
from db.store import Store
from collectors import build_collectors
from collectors.scheduler import CollectionScheduler, THROTTLED
from pipeline.selector import select
from pipeline.notifier import push_daily
from run_bidding import collect_bidding


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--dry", action="store_true", help="不采集，只用库里已有数据重算优选")
    ap.add_argument("--only-listings", action="store_true",
                    help="只跑标的库，跳过招标段（供 scheduler 的标的 job 用，避免招标被重复采集）")
    args = ap.parse_args()

    cfg = load_config()
    db_path = os.path.join(ROOT, cfg.get("storage", {}).get("db_path", "data/listings.db"))
    store = Store(db_path)
    today = date.today().isoformat()

    if not args.dry:
        collectors = build_collectors(cfg)
        if not collectors:
            print("警告：没有启用的数据源，请检查 config.yaml sources.*.enabled")

        def on_result(r):
            """每抓完一个站点即时入库，并打印分组/冷却信息。"""
            tag = "反爬组" if r.group == THROTTLED else "免爬组"
            extra = f" 已冷却 {r.waited_sec:.0f}s" if r.waited_sec > 1 else ""
            print(f"\n[采集][{tag}] {r.collector} 第{r.attempt}次: {len(r.items)} 条{extra}",
                  flush=True)
            if r.error:
                print(f"  失败: {r.error[:120]}", flush=True)
            block = r.block_reason
            changed = 0
            for it in r.items:
                if store.upsert_listing(it):
                    changed += 1
            status = "ok" if not r.error else f"error: {r.error[:60]}"
            if block and not r.items:
                status = f"blocked: {block[:60]}"
                print(f"  风控降级: {block[:120]}（{extra or '冷却后重试'}）", flush=True)
            store.mark_source(r.collector, status, len(r.items))
            print(f"  新增/变更 {changed} 条", flush=True)

        scheduler = CollectionScheduler(collectors, cfg, on_result=on_result)
        scheduler.run()
    else:
        rows = store.recommendations(date="")  # 触发读取；实际全量需从 listings 查
        print("[dry] 跳过采集，使用库中数据", flush=True)

    # 全量重算优选（从库里读所有标的）
    import sqlite3
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    from common import Listing
    all_rows = [dict(r) for r in conn.execute("SELECT * FROM listings")]
    conn.close()
    listings = []
    for r in all_rows:
        l = Listing(
            source=r["source"], external_id=r["external_id"], title=r["title"] or "",
            category=r["category"] or "C", asset_type=r["asset_type"] or "",
            province=r["province"] or "", city=r["city"] or "", district=r["district"] or "",
            area_sqm=r["area_sqm"], price_yuan=r["price_yuan"], price_text=r["price_text"] or "",
            appraisal_yuan=r["appraisal_yuan"], unit_price=r["unit_price"], discount_rate=r["discount_rate"],
            deadline=r["deadline"] or "", seller=r["seller"] or "", seller_grade=r["seller_grade"] or "",
            second_listing=bool(r["second_listing"]), has_defect_note=bool(r["has_defect_note"]),
            use_type=r["use_type"] or "", url=r["url"] or "", published_at=r["published_at"] or "",
            collected_at=r["collected_at"] or "", score=r["score"] or 0,
            score_reasons=[], raw=r["raw"] or "",
            value_score=r["value_score"] if "value_score" in r.keys() else 0,
            title_score=r["title_score"] if "title_score" in r.keys() else 0,
            risk_score=r["risk_score"] if "risk_score" in r.keys() else 0,
            seller_score=r["seller_score"] if "seller_score" in r.keys() else 0,
            time_score=r["time_score"] if "time_score" in r.keys() else 0,
            market_basis=r["market_basis"] if "market_basis" in r.keys() else "",
            scoring_version=r["scoring_version"] if "scoring_version" in r.keys() else "v1",
        )
        listings.append(l)

    by_cat = select(listings, cfg)
    store.save_recommendations(today, by_cat)
    print(f"\n[优选] {today}  企业类 {len(by_cat['B'])} 条 / 个人类 {len(by_cat['C'])} 条")
    for cat in ("B", "C"):
        for i, l in enumerate(by_cat[cat][:3], 1):
            print(f"  [{cat}] {i}. {l.score}分 {l.title[:36]}")

    # ---- 招标信息采集（独立数据，与标的库共用本启动入口）----
    # 异常隔离：招标采集失败不影响标的库的优选/推送主流程。
    # --only-listings：scheduler 的标的 job 用，跳过本段，招标由 07:35 的独立 job 跑。
    if not args.dry and not args.only_listings:
        print("\n" + "=" * 50, flush=True)
        print("[统一入口] 开始招标信息采集（独立表/采集器，数据隔离）", flush=True)
        try:
            br = collect_bidding(cfg, store)
            if br.get("skipped"):
                print(f"[招标] 跳过：{br['reason']}", flush=True)
            else:
                print(f"[招标] 本轮新增 {br['new']} 条，招标库共 {br['total']} 条，"
                      f"领域分布 {br['by_domain']}", flush=True)
        except Exception as e:
            print(f"[招标] 采集异常已隔离（标的库流程继续）：{str(e)[:150]}", flush=True)
    else:
        print("[dry] 跳过招标采集", flush=True)

    if args.no_push:
        print("\n[推送] 已跳过（--no-push）")
        return

    subscribers = store.list_subscribers(enabled_only=True)
    results = push_daily(cfg, today, by_cat, already_pushed_fn=store.already_pushed,
                         subscribers=subscribers)
    for ch, ok in results.items():
        store.log_push(today, ch, "ok" if ok else "fail")
    print("\n[推送]", results if results else "未配置推送通道（config.yaml push.enabled=false 或缺少密钥）")


if __name__ == "__main__":
    main()
