# -*- coding: utf-8 -*-
"""招标信息 API（独立于标的库接口）：查询只读，后台扫描为手动触发。

App 端：/api/bidding/notices, /api/bidding/notices/{id}, /api/bidding/stats
后台端：/api/admin/bidding/notices, /api/admin/bidding/stats, /api/admin/bidding/scan
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, Query
from common import load_config, ROOT
from db.store import Store
from bidding_cache import load_cache
from run_bidding import collect_bidding

router = APIRouter()
_cfg = load_config()
DB_PATH = os.path.join(ROOT, _cfg.get("storage", {}).get("db_path", "data/listings.db"))


def _store() -> Store:
    return Store(DB_PATH)


def _cache_items() -> list[dict]:
    """数据库为空时，从缓存文件读取条目（字段与 bidding_notices 一致）。"""
    return load_cache().get("items", [])


def _filter_cache(items: list[dict], domain: str, source: str, fund_company: str,
                  keyword: str, days: int) -> list[dict]:
    import datetime
    out = []
    for x in items:
        if domain and domain not in (x.get("domains") or []):
            continue
        if source and x.get("source") != source:
            continue
        if fund_company and fund_company not in (x.get("fund_company") or ""):
            continue
        if keyword:
            hay = f"{x.get('title','')} {x.get('purchaser','')} {x.get('content','')}"
            if keyword not in hay:
                continue
        if days:
            pub = (x.get("publish_date") or "")[:10]
            if not pub:
                continue
            try:
                d = datetime.date.fromisoformat(pub)
                if (datetime.date.today() - d).days > days:
                    continue
            except Exception:
                continue
        out.append(x)
    return out


def _paginate(items: list[dict], page: int, page_size: int) -> dict:
    start = (page - 1) * page_size
    return {
        "items": items[start:start + page_size],
        "total": len(items), "page": page, "page_size": page_size,
    }


@router.get("/api/bidding/notices")
def bidding_notices(
    domain: str = Query(default="", description="领域：通信/软件/基金/工业物联网"),
    source: str = Query(default=""),
    fund_company: str = Query(default=""),
    keyword: str = Query(default=""),
    days: int = Query(default=0, ge=0, le=365),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
):
    result = _store().bidding_notices(
        domain=domain, source=source, fund_company=fund_company,
        keyword=keyword, days=days, page=page, page_size=page_size,
    )
    if result["total"] == 0:
        # 数据库为空：从缓存文件兜底（上次成功采集的数据）
        cached = _filter_cache(_cache_items(), domain, source, fund_company, keyword, days)
        cached.sort(key=lambda x: (x.get("publish_date") or x.get("collected_at") or ""), reverse=True)
        result = _paginate(cached, page, page_size)
    return result


@router.get("/api/bidding/notices/{notice_id}")
def bidding_detail(notice_id: str):
    d = _store().bidding_detail(notice_id)
    if d:
        return d
    for x in _cache_items():
        if x.get("id") == notice_id:
            return x
    return {"error": "not found"}


@router.get("/api/bidding/stats")
def bidding_stats():
    stats = _store().bidding_stats()
    if stats["total"] == 0:
        cache = load_cache()
        items = cache.get("items", [])
        by_domain = {}
        for x in items:
            for dom in (x.get("domains") or []):
                by_domain[dom] = by_domain.get(dom, 0) + 1
        by_source = {}
        for x in items:
            s = x.get("source", "")
            by_source[s] = by_source.get(s, 0) + 1
        stats = {
            "total": len(items),
            "by_domain": by_domain,
            "by_source": [{"source": s, "n": n} for s, n in by_source.items()],
            "last_collected": cache.get("updated_at", ""),
        }
    return stats


@router.get("/api/admin/bidding/notices")
def admin_bidding_notices(
    domain: str = Query(default=""),
    source: str = Query(default=""),
    fund_company: str = Query(default=""),
    keyword: str = Query(default=""),
    days: int = Query(default=0, ge=0, le=365),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
):
    # 直接复用 App 端逻辑（含缓存兜底），避免两处 filter 不一致
    return bidding_notices(
        domain=domain, source=source, fund_company=fund_company,
        keyword=keyword, days=days, page=page, page_size=page_size,
    )


@router.get("/api/admin/bidding/stats")
def admin_bidding_stats():
    return bidding_stats()


@router.post("/api/admin/bidding/scan")
def admin_bidding_scan():
    """手动扫描招标信源：返回逐源可达性、抓取条数和新增条数。"""
    result = collect_bidding(_cfg, _store())
    return {
        "ok": not result.get("skipped", False),
        "skipped": result.get("skipped", False),
        "reason": result.get("reason", ""),
        "new": result.get("new", 0),
        "total": result.get("total", 0),
        "by_domain": result.get("by_domain", {}),
        "sources": result.get("sources", []),
    }
