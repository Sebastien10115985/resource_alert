# -*- coding: utf-8 -*-
"""后台数据浏览：人类可读的 Web 页面 + 配套只读 API。
访问 http://localhost:8000/admin
"""
import os
import sys
import json
import sqlite3

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, Query, HTTPException
from fastapi.responses import HTMLResponse
from common import load_config, ROOT
from db.store import Store
from pipeline.notifier import send_test_message

router = APIRouter()
_cfg = load_config()
DB_PATH = os.path.join(ROOT, _cfg.get("storage", {}).get("db_path", "data/listings.db"))


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def _row(r):
    d = dict(r)
    try:
        d["score_reasons"] = json.loads(d.get("score_reasons") or "[]")
    except Exception:
        d["score_reasons"] = []
    try:
        d["score_detail"] = json.loads(d.get("score_detail") or "{}")
    except Exception:
        d["score_detail"] = {}
    for k in ("second_listing", "has_defect_note"):
        d[k] = bool(d.get(k))
    return d


@router.get("/api/admin/overview")
def admin_overview():
    c = _conn()
    total = c.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    by_source = [dict(r) for r in c.execute(
        "SELECT source, COUNT(*) n FROM listings GROUP BY source ORDER BY n DESC"
    )]
    by_category = [dict(r) for r in c.execute(
        "SELECT category, COUNT(*) n FROM listings GROUP BY category ORDER BY category"
    )]
    score_ranges = [dict(r) for r in c.execute("""
        SELECT CASE
          WHEN score >= 80 THEN '80+'
          WHEN score >= 60 THEN '60-79'
          WHEN score >= 40 THEN '40-59'
          ELSE '<40'
        END AS bucket, COUNT(*) n FROM listings GROUP BY bucket ORDER BY bucket DESC
    """)]
    changes = c.execute("SELECT COUNT(*) FROM listing_changes").fetchone()[0]
    latest = c.execute("SELECT MAX(date) FROM recommendations").fetchone()[0] or ""
    rec_count = c.execute("SELECT COUNT(*) FROM recommendations").fetchone()[0]
    v2 = c.execute("SELECT COUNT(*) FROM listings WHERE scoring_version='v2'").fetchone()[0]
    avg = c.execute("SELECT ROUND(AVG(score),1) FROM listings").fetchone()[0] or 0
    c.close()
    return {
        "total": total,
        "by_source": by_source,
        "by_category": by_category,
        "score_ranges": score_ranges,
        "changes": changes,
        "latest_date": latest,
        "recommendations": rec_count,
        "v2_count": v2,
        "avg_score": avg,
    }


@router.get("/api/admin/listings")
def admin_listings(
    search: str = Query(default=""),
    source: str = Query(default=""),
    category: str = Query(default=""),
    min_score: int = Query(default=0, ge=0, le=100),
    sort: str = Query(default="score"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
):
    where, args = ["1=1"], []
    if search:
        where.append("(title LIKE ? OR seller LIKE ? OR id LIKE ?)")
        kw = f"%{search}%"
        args += [kw, kw, kw]
    if source:
        where.append("source=?"); args.append(source)
    if category:
        where.append("category=?"); args.append(category)
    if min_score:
        where.append("score>=?"); args.append(min_score)
    w = " AND ".join(where)
    order = {
        "score": "score DESC, collected_at DESC",
        "value": "value_score DESC",
        "risk": "risk_score DESC",
        "title": "title_score DESC",
        "price_asc": "price_yuan ASC",
        "price_desc": "price_yuan DESC",
        "newest": "collected_at DESC",
    }.get(sort, "score DESC")
    c = _conn()
    total = c.execute(f"SELECT COUNT(*) FROM listings WHERE {w}", args).fetchone()[0]
    rows = c.execute(
        f"SELECT * FROM listings WHERE {w} ORDER BY {order} LIMIT ? OFFSET ?",
        args + [page_size, (page - 1) * page_size],
    ).fetchall()
    c.close()
    return {"items": [_row(r) for r in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/api/admin/listings/{listing_id}")
def admin_listing_detail(listing_id: str):
    c = _conn()
    r = c.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
    c.close()
    if not r:
        return {"error": "not found"}
    return _row(r)


@router.get("/api/admin/recommendations")
def admin_recommendations(
    date: str = Query(default=""),
    category: str = Query(default=""),
):
    c = _conn()
    if not date:
        date = c.execute("SELECT MAX(date) FROM recommendations").fetchone()[0] or ""
    w, args = ["r.date=?"], [date]
    if category:
        w.append("r.category=?"); args.append(category)
    rows = c.execute(f"""
        SELECT l.*, r.rank, r.date AS rec_date FROM recommendations r
        JOIN listings l ON l.id=r.listing_id
        WHERE {' AND '.join(w)} ORDER BY r.category, r.rank
    """, args).fetchall()
    dates = [r[0] for r in c.execute("SELECT DISTINCT date FROM recommendations ORDER BY date DESC LIMIT 15")]
    c.close()
    return {"date": date, "dates": dates, "items": [_row(r) for r in rows]}


@router.get("/api/admin/changes")
def admin_changes(limit: int = Query(default=100, ge=1, le=1000)):
    c = _conn()
    rows = c.execute("""
        SELECT c.*, l.title, l.url, l.category FROM listing_changes c
        LEFT JOIN listings l ON l.id=c.listing_id
        ORDER BY c.changed_at DESC LIMIT ?
    """, (limit,)).fetchall()
    c.close()
    return {"items": [dict(r) for r in rows]}


# ---------------- 多客户订阅者 ----------------
def _store() -> Store:
    return Store(DB_PATH)


def _mask(s: str) -> str:
    s = str(s or "")
    if not s:
        return ""
    if len(s) <= 8:
        return s[:2] + "***"
    return s[:6] + "***" + s[-4:]


def _sub_view(s: dict) -> dict:
    """展示用：webhook/secret 脱敏，避免把完整凭证回显到前端。
    config_code 明文返回——它是发给客户绑定的凭证，管理员必须能看到/复制。
    """
    d = dict(s)
    d["webhook_masked"] = _mask(d.get("webhook"))
    d["secret_masked"] = _mask(d.get("secret"))
    d["has_webhook"] = bool(d.get("webhook"))
    d["has_secret"] = bool(d.get("secret"))
    d["enabled"] = bool(d.get("enabled"))
    d.pop("webhook", None)
    d.pop("secret", None)
    return d


@router.get("/api/admin/subscribers")
def admin_subscribers():
    return {"items": [_sub_view(x) for x in _store().list_subscribers()]}


@router.post("/api/admin/subscribers")
def admin_add_subscriber(body: dict):
    try:
        # 管理员可先建客户拿配置码，webhook 留空由客户在 App 自助填
        sid = _store().add_subscriber(body, allow_empty_webhook=True)
        sub = _store().get_subscriber(sid)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"id": sid, "config_code": sub["config_code"], "ok": True}


@router.post("/api/admin/subscribers/{sid}/regenerate-code")
def admin_regenerate_code(sid: str):
    try:
        code = _store().regenerate_config_code(sid)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"config_code": code, "ok": True}


@router.put("/api/admin/subscribers/{sid}")
def admin_update_subscriber(sid: str, body: dict):
    # 前端留空的 secret 表示保留原值，不覆盖已配置密钥
    if not str(body.get("secret") or "").strip():
        body.pop("secret", None)
    if not str(body.get("webhook") or "").strip():
        body.pop("webhook", None)
    if not _store().update_subscriber(sid, body):
        raise HTTPException(status_code=404, detail="订阅者不存在")
    return {"ok": True}


@router.delete("/api/admin/subscribers/{sid}")
def admin_delete_subscriber(sid: str):
    if not _store().delete_subscriber(sid):
        raise HTTPException(status_code=404, detail="订阅者不存在")
    return {"ok": True}


@router.post("/api/admin/subscribers/{sid}/enabled")
def admin_toggle_subscriber(sid: str, enabled: bool = Query(default=True)):
    if not _store().update_subscriber(sid, {"enabled": 1 if enabled else 0}):
        raise HTTPException(status_code=404, detail="订阅者不存在")
    return {"ok": True}


@router.post("/api/admin/subscribers/{sid}/test")
def admin_test_subscriber(sid: str):
    sub = _store().get_subscriber(sid)
    if not sub:
        raise HTTPException(status_code=404, detail="订阅者不存在")
    ok = send_test_message(sub)
    return {"ok": ok}


ADMIN_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>闲置资源优选 · 数据后台</title>
<style>
:root{--bg:#f5f6f8;--card:#fff;--text:#1f2329;--muted:#646a73;--border:#e5e6eb;--primary:#3370ff;--ok:#00b42a;--warn:#ff7d00;--danger:#f53f3f}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--text);font-size:14px;line-height:1.5}
.wrap{max-width:1400px;margin:0 auto;padding:24px}
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:20px}
h1{font-size:22px;font-weight:600}
.sub{color:var(--muted);font-size:13px;margin-top:4px}
button{cursor:pointer;font-family:inherit;font-size:14px;border:1px solid var(--border);background:var(--card);color:var(--text);border-radius:6px;padding:7px 14px;transition:.15s}
button:hover{border-color:var(--primary);color:var(--primary)}
button.primary{background:var(--primary);color:#fff;border-color:var(--primary)}
button.primary:hover{opacity:.9}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin-bottom:20px}
.stat{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:16px 18px}
.stat .label{color:var(--muted);font-size:13px}
.stat .value{font-size:26px;font-weight:600;margin-top:6px}
.stat .hint{color:var(--muted);font-size:12px;margin-top:4px}
.tabs{display:flex;gap:6px;margin-bottom:16px;border-bottom:1px solid var(--border)}
.tabs button{border:none;border-bottom:2px solid transparent;border-radius:0;background:transparent;padding:10px 18px;color:var(--muted)}
.tabs button.active{color:var(--primary);border-bottom-color:var(--primary);font-weight:500}
.panel{display:none}
.panel.active{display:block}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:18px;margin-bottom:16px}
.filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:14px}
.filters input,.filters select{border:1px solid var(--border);border-radius:6px;padding:7px 10px;font-size:14px;font-family:inherit;background:var(--card);color:var(--text)}
.filters input:focus,.filters select:focus{outline:none;border-color:var(--primary)}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--border);vertical-align:top}
th{background:#fafafa;color:var(--muted);font-weight:500;white-space:nowrap;position:sticky;top:0}
tr:hover td{background:#f7f9ff}
.limit{max-width:320px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tag{display:inline-block;padding:2px 8px;border-radius:10px;font-size:12px;white-space:nowrap}
.tag-b{background:#fff3e8;color:#d46b08}
.tag-c{background:#e6f4ff;color:#0958d9}
.tag-bc{background:#f6ffed;color:#389e0d}
.tag-dom{background:#e6f4ff;color:#0958d9;margin-right:4px}
.tag-dom-通信{background:#fff3e8;color:#d46b08}
.tag-dom-软件{background:#e6f4ff;color:#0958d9}
.tag-dom-基金{background:#f9f0ff;color:#722ed1}
.tag-dom-工业物联网{background:#f6ffed;color:#389e0d}
.score{font-weight:600}
.score.high{color:var(--ok)}
.score.mid{color:var(--warn)}
.score.low{color:var(--muted)}
.money{color:var(--danger);font-weight:500;white-space:nowrap}
.muted{color:var(--muted)}
.scan-status-ok{color:var(--ok);font-weight:600}
.scan-status-blocked{color:var(--warn);font-weight:600}
.scan-status-error{color:var(--danger);font-weight:600}
.scan-table td{vertical-align:top}
a{color:var(--primary);text-decoration:none}
a:hover{text-decoration:underline}
.pager{display:flex;justify-content:space-between;align-items:center;margin-top:14px;color:var(--muted);font-size:13px}
.pager .btns{display:flex;gap:8px}
.bar{height:8px;border-radius:4px;background:var(--primary);min-width:2px;display:inline-block;vertical-align:middle}
.dist-row{display:flex;align-items:center;gap:10px;margin:8px 0}
.dist-row .name{width:90px;color:var(--muted)}
.dist-row .num{width:50px;text-align:right;font-variant-numeric:tabular-nums}
.empty{text-align:center;padding:48px;color:var(--muted)}
.modal{display:none;position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:99;align-items:center;justify-content:center;padding:20px}
.modal.show{display:flex}
.modal-box{background:var(--card);border-radius:12px;width:min(760px,100%);max-height:86vh;overflow:auto;padding:24px}
.modal-head{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:16px}
.modal-head h2{font-size:17px;font-weight:600}
.kv{display:grid;grid-template-columns:120px 1fr;gap:10px 16px;font-size:13px;margin-bottom:18px}
.kv .k{color:var(--muted)}
.kv .v{word-break:break-word}
.reasons{display:flex;flex-wrap:wrap;gap:6px}
.reason{background:#f0f5ff;color:#1d39c4;padding:3px 9px;border-radius:12px;font-size:12px}
.dims{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-bottom:18px}
.dim{text-align:center;background:var(--bg);border-radius:8px;padding:10px 6px}
.dim .n{font-size:11px;color:var(--muted)}
.dim .v{font-size:20px;font-weight:600;margin:4px 0}
.dim .track{height:5px;border-radius:3px;background:var(--border);overflow:hidden}
.dim .fill{height:100%;border-radius:3px}
@media(max-width:600px){.dims{grid-template-columns:repeat(3,1fr)}}
@media(max-width:800px){.wrap{padding:12px}.kv{grid-template-columns:90px 1fr}table{font-size:12px}}
</style>
</head>
<body>
<div class="wrap">
<header>
  <div><h1>闲置资源优选 · 数据后台</h1><div class="sub">公开采集数据的人类可读视图 · 只读，不影响 App 接口</div></div>
  <button onclick="loadAll()">刷新数据</button>
</header>
<div class="stats" id="stats"></div>
<div class="tabs">
  <button class="active" data-tab="overview" onclick="switchTab('overview')">总览</button>
  <button data-tab="listings" onclick="switchTab('listings')">标的库</button>
  <button data-tab="recommend" onclick="switchTab('recommend')">每日优选</button>
  <button data-tab="changes" onclick="switchTab('changes')">变更记录</button>
  <button data-tab="bidding" onclick="switchTab('bidding')">招标信息</button>
  <button data-tab="subscribers" onclick="switchTab('subscribers')">推送客户</button>
</div>

<section class="panel active" id="panel-overview">
  <div class="card"><h3>数据来源分布</h3><div id="dist-source"></div></div>
  <div class="card"><h3>评分分布</h3><div id="dist-score"></div></div>
</section>

<section class="panel" id="panel-listings">
  <div class="card">
    <div class="filters">
      <input id="f-search" placeholder="搜索标题 / 卖方 / ID" onkeydown="if(event.key==='Enter')loadListings(1)">
      <select id="f-source" onchange="loadListings(1)"><option value="">全部来源</option></select>
      <select id="f-category" onchange="loadListings(1)"><option value="">全部分类</option><option value="B">企业类 B</option><option value="C">个人类 C</option><option value="BC">双推 BC</option></select>
      <select id="f-score" onchange="loadListings(1)"><option value="0">全部评分</option><option value="60">≥60</option><option value="70">≥70</option><option value="80">≥80</option></select>
      <select id="f-sort" onchange="loadListings(1)"><option value="score">按综合分</option><option value="value">按性价比分</option><option value="risk">按安全分</option><option value="title">按权属分</option><option value="newest">按采集时间</option><option value="price_asc">价格从低到高</option><option value="price_desc">价格从高到低</option></select>
      <button class="primary" onclick="loadListings(1)">查询</button>
    </div>
    <table><thead><tr><th>综合</th><th>性价比</th><th>安全</th><th>分类</th><th>标题</th><th>类型</th><th>价格</th><th>截止</th><th>操作</th></tr></thead><tbody id="tb-listings"></tbody></table>
    <div class="pager"><span id="pg-info"></span><div class="btns"><button onclick="loadListings(page-1)" id="pg-prev">上一页</button><button onclick="loadListings(page+1)" id="pg-next">下一页</button></div></div>
  </div>
</section>

<section class="panel" id="panel-recommend">
  <div class="card">
    <div class="filters">
      <select id="r-date" onchange="loadRecommend()"></select>
      <select id="r-category" onchange="loadRecommend()"><option value="">B + C 全部</option><option value="B">企业类 B（含双推）</option><option value="C">个人类 C（含双推）</option></select>
    </div>
    <table><thead><tr><th>#</th><th>分类</th><th>评分</th><th>标题</th><th>价格</th><th>理由</th><th>操作</th></tr></thead><tbody id="tb-recommend"></tbody></table>
  </div>
</section>

<section class="panel" id="panel-changes">
  <div class="card">
    <div class="filters"><span class="muted">最近变更（最多 100 条）</span><button onclick="loadChanges()">刷新</button></div>
    <table><thead><tr><th>时间</th><th>标的</th><th>字段</th><th>原值</th><th>新值</th></tr></thead><tbody id="tb-changes"></tbody></table>
  </div>
</section>

<section class="panel" id="panel-bidding">
  <div class="card">
    <div class="filters">
      <span class="muted">手动触发一次招标信源扫描；按信源列出可达性、抓取条数与新增条数。</span>
      <button class="primary" id="b-scan-btn" onclick="scanBiddingSources()">扫描信源</button>
    </div>
    <div id="b-scan-result" class="muted" style="margin-top:10px;font-size:13px">尚未扫描。</div>
    <table class="scan-table" style="margin-top:10px"><thead><tr><th>信源</th><th>可达</th><th>状态</th><th>抓到</th><th>新增</th><th>原因 / 限流说明</th></tr></thead><tbody id="tb-scan"><tr><td colspan="6" class="empty" style="padding:18px">点击“扫描信源”后显示结果</td></tr></tbody></table>
  </div>
  <div class="card">
    <div class="filters">
      <select id="b-domain" onchange="loadBidding(1)"><option value="">全部领域</option><option value="通信">通信</option><option value="软件">软件</option><option value="基金">基金</option><option value="工业物联网">工业物联网</option></select>
      <select id="b-source" onchange="loadBidding(1)"><option value="">全部来源</option></select>
      <input id="b-fund" placeholder="基金公司" onkeydown="if(event.key==='Enter')loadBidding(1)">
      <input id="b-search" placeholder="标题 / 采购人 / 关键词" onkeydown="if(event.key==='Enter')loadBidding(1)">
      <select id="b-days" onchange="loadBidding(1)"><option value="0">全部时间</option><option value="7">近7天</option><option value="30">近30天</option><option value="90">近90天</option></select>
      <button class="primary" onclick="loadBidding(1)">查询</button>
    </div>
    <table><thead><tr><th>领域</th><th>类型</th><th>标题</th><th>采购人</th><th>预算</th><th>截止</th><th>来源</th><th>操作</th></tr></thead><tbody id="tb-bidding"></tbody></table>
    <div class="pager"><span id="b-pg-info"></span><div class="btns"><button onclick="loadBidding(bpage-1)" id="b-pg-prev">上一页</button><button onclick="loadBidding(bpage+1)" id="b-pg-next">下一页</button></div></div>
  </div>
</section>

<section class="panel" id="panel-subscribers">
  <div class="card">
    <div class="filters">
      <span class="muted">每客户独立 Webhook / 密钥 / 分类；密钥脱敏显示，留空即保留原值</span>
      <button class="primary" onclick="openSub()">+ 新增客户</button>
      <button onclick="loadSubs()">刷新</button>
    </div>
    <table><thead><tr><th>客户</th><th>配置码</th><th>通道</th><th>Webhook / Key</th><th>加签密钥</th><th>分类</th><th>关键词</th><th>状态</th><th>备注</th><th>操作</th></tr></thead><tbody id="tb-subs"></tbody></table>
    <p class="muted" style="margin-top:12px">配置码发给客户，客户在 App「我的 → 推送设置」输入即可自助绑定，无需你代填密钥；客户只能改自己那条。修改后当日 <code>run_daily.py</code> 执行时生效；「测试」立即发一条含关键词的测试消息。</p>
  </div>
</section>
</div>

<div class="modal" id="modal" onclick="if(event.target===this)closeModal()">
  <div class="modal-box">
    <div class="modal-head"><h2 id="m-title">详情</h2><button onclick="closeModal()">关闭</button></div>
    <div class="dims" id="m-dims"></div>
    <div class="kv" id="m-kv"></div>
    <h3>评分理由</h3><div class="reasons" id="m-reasons"></div>
  </div>
</div>

<div class="modal" id="modal-sub" onclick="if(event.target===this)closeSub()">
  <div class="modal-box">
    <div class="modal-head"><h2 id="s-title">新增推送客户</h2><button onclick="closeSub()">关闭</button></div>
    <div class="kv" style="grid-template-columns:120px 1fr">
      <div class="k">客户名称 *</div><div class="v"><input id="s-name" placeholder="如：XX集团钉钉群" style="width:100%"></div>
      <div class="k">通道</div><div class="v"><select id="s-channel" style="width:100%" onchange="subChannelHint()"><option value="dingtalk">钉钉机器人</option><option value="wecom">企业微信机器人</option><option value="serverchan">Server酱 Turbo</option></select></div>
      <div class="k">Webhook / Key *</div><div class="v"><input id="s-webhook" placeholder="钉钉/企微填完整 Webhook URL；Server酱填 SendKey" style="width:100%"><div class="muted" id="s-whint" style="font-size:12px;margin-top:4px"></div></div>
      <div class="k">加签密钥</div><div class="v"><input id="s-secret" placeholder="钉钉 SEC 开头；留空表示不启用加签 / 保留原值" style="width:100%"></div>
      <div class="k">推送分类</div><div class="v"><select id="s-cats" style="width:100%"><option value="B,C">B + C 全部</option><option value="B">仅企业类 B（含双推）</option><option value="C">仅个人类 C（含双推）</option></select></div>
      <div class="k">关键词</div><div class="v"><input id="s-keyword" value="resource" style="width:100%"><div class="muted" style="font-size:12px;margin-top:4px">钉钉自定义关键词；正文会包含它，默认 resource</div></div>
      <div class="k">备注</div><div class="v"><input id="s-note" style="width:100%"></div>
      <div class="k">启用</div><div class="v"><input type="checkbox" id="s-enabled" checked></div>
    </div>
    <div style="text-align:right"><button class="primary" onclick="saveSub()">保存</button></div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
let page = 1, totalPages = 1, bpage = 1, bTotalPages = 1, cache = {};
async function api(p){ const r = await fetch(p); if(!r.ok) throw new Error(r.status); return r.json(); }
function esc(s){ return String(s??'').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function money(n){ if(n==null||n==='') return '<span class="muted">—</span>'; const v=Number(n); if(!isFinite(v))return esc(n); return '¥'+v.toLocaleString('zh-CN',{maximumFractionDigits:0}); }
function date(s){ return s ? String(s).slice(0,16).replace('T',' ') : '<span class="muted">—</span>'; }
function cut(s,n=46){ s=String(s??''); return s.length>n ? '<span title="'+esc(s)+'">'+esc(s.slice(0,n))+'…</span>' : esc(s); }
function catTag(c){ return c==='B' ? '<span class="tag tag-b">企业 B</span>' : (c==='C' ? '<span class="tag tag-c">个人 C</span>' : (c==='BC' ? '<span class="tag tag-bc">双推 BC</span>' : '<span class="muted">—</span>')); }
function scoreHtml(s){ const n=Number(s)||0; const cls=n>=80?'high':(n>=60?'mid':'low'); return '<span class="score '+cls+'">'+n+'</span>'; }
function switchTab(t){ document.querySelectorAll('.tabs button').forEach(b=>b.classList.toggle('active',b.dataset.tab===t)); document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('active',p.id==='panel-'+t)); }
function loadAll(){ loadOverview(); loadListings(1); loadRecommend(); loadChanges(); loadBidding(1); loadSubs(); }

async function loadOverview(){
  try{
    const d = await api('/api/admin/overview'); cache.overview = d;
    $('stats').innerHTML = [
      ['标的总数', d.total, '来自 '+d.by_source.length+' 个平台'],
      ['企业类 B', (d.by_category.find(x=>x.category==='B')||{}).n||0, '大额资产'],
      ['个人类 C', (d.by_category.find(x=>x.category==='C')||{}).n||0, '房产 / 资产'],
      ['双推 BC', (d.by_category.find(x=>x.category==='BC')||{}).n||0, '≤300万大宗资产'],
      ['变更记录', d.changes, '价格 / 状态变动'],
      ['平均评分', d.avg_score, 'v2 评分 '+d.v2_count+' 条'],
      ['最近优选', d.latest_date||'—', d.recommendations+' 条推荐'],
    ].map(x=>'<div class="stat"><div class="label">'+x[0]+'</div><div class="value">'+x[1]+'</div><div class="hint">'+esc(x[2])+'</div></div>').join('');
    const maxS = Math.max(1,...d.by_source.map(x=>x.n));
    $('dist-source').innerHTML = d.by_source.map(x=>'<div class="dist-row"><span class="name">'+esc(x.source)+'</span><span class="bar" style="width:'+(x.n/maxS*300)+'px"></span><span class="num">'+x.n+'</span></div>').join('') || '<div class="empty">暂无数据</div>';
    const order=['80+','60-79','40-59','<40'];
    $('dist-score').innerHTML = order.map(k=>{const x=d.score_ranges.find(y=>y.bucket===k);const n=x?x.n:0;return '<div class="dist-row"><span class="name">'+k+' 分</span><span class="bar" style="width:'+(n/Math.max(1,d.total)*300)+'px"></span><span class="num">'+n+'</span></div>';}).join('');
  }catch(e){ $('stats').innerHTML='<div class="empty">加载失败：'+esc(e.message)+'</div>'; }
}

async function loadListings(p){
  page = Math.max(1, p||1);
  const q = new URLSearchParams({search:$('f-search').value,source:$('f-source').value,category:$('f-category').value,min_score:$('f-score').value,sort:$('f-sort').value,page:page,page_size:20});
  try{
    const d = await api('/api/admin/listings?'+q);
    totalPages = Math.max(1, Math.ceil(d.total/d.page_size));
    if($('f-source').options.length===1){ d.items.forEach(()=>{}); }
    $('tb-listings').innerHTML = d.items.map(x=>'<tr>'+
      '<td>'+scoreHtml(x.score)+'</td><td>'+scoreHtml(x.value_score)+'</td><td>'+scoreHtml(x.risk_score)+'</td>'+
      '<td>'+catTag(x.category)+'</td>'+
      '<td class="limit">'+cut(x.title)+'</td><td>'+esc(x.asset_type||'—')+'</td>'+
      '<td class="money">'+money(x.price_yuan)+'</td><td>'+date(x.deadline)+'</td>'+
      '<td><button onclick="showDetail(\''+esc(x.id)+'\')">详情</button>'+(x.url?' <a href="'+esc(x.url)+'" target="_blank" rel="noopener">原页</a>':'')+'</td></tr>').join('') || '<tr><td colspan="9" class="empty">没有符合条件的记录</td></tr>';
    $('pg-info').textContent = '第 '+page+' / '+totalPages+' 页 · 共 '+d.total+' 条';
    $('pg-prev').disabled = page<=1; $('pg-next').disabled = page>=totalPages;
  }catch(e){ $('tb-listings').innerHTML='<tr><td colspan="9" class="empty">加载失败</td></tr>'; }
}

async function loadRecommend(){
  const q = new URLSearchParams({date:$('r-date').value,category:$('r-category').value});
  try{
    const d = await api('/api/admin/recommendations?'+q);
    if($('r-date').options.length===1){ d.dates.forEach(x=>{const o=document.createElement('option');o.value=x;o.textContent=x;$('r-date').appendChild(o);}); $('r-date').value=d.date; }
    $('tb-recommend').innerHTML = d.items.map(x=>'<tr><td>'+x.rank+'</td><td>'+catTag(x.category)+'</td><td>'+scoreHtml(x.score)+'</td>'+
      '<td class="limit">'+cut(x.title)+'</td><td class="money">'+money(x.price_yuan)+'</td>'+
      '<td class="limit">'+esc((x.score_reasons||[]).slice(0,3).join('、'))+'</td>'+
      '<td><button onclick="showDetail(\''+esc(x.id)+'\')">详情</button></td></tr>').join('') || '<tr><td colspan="7" class="empty">该日期暂无推荐</td></tr>';
  }catch(e){ $('tb-recommend').innerHTML='<tr><td colspan="7" class="empty">加载失败</td></tr>'; }
}

async function loadChanges(){
  try{
    const d = await api('/api/admin/changes?limit=100');
    $('tb-changes').innerHTML = d.items.map(x=>'<tr><td>'+date(x.changed_at)+'</td><td class="limit">'+cut(x.title)+'</td><td>'+esc(x.field)+'</td><td>'+cut(String(x.old??'—'),30)+'</td><td>'+cut(String(x.new??'—'),30)+'</td></tr>').join('') || '<tr><td colspan="5" class="empty">暂无变更</td></tr>';
  }catch(e){ $('tb-changes').innerHTML='<tr><td colspan="5" class="empty">加载失败</td></tr>'; }
}

// ---------------- 招标信息 ----------------
function domTags(domains){
  return (domains||[]).map(d=>'<span class="tag tag-dom tag-dom-'+esc(d)+'">'+esc(d)+'</span>').join('') || '<span class="muted">—</span>';
}
async function loadBidding(p){
  bpage = Math.max(1, p||1);
  const q = new URLSearchParams({domain:$('b-domain').value,source:$('b-source').value,fund_company:$('b-fund').value,keyword:$('b-search').value,days:$('b-days').value,page:bpage,page_size:20});
  try{
    const d = await api('/api/admin/bidding/notices?'+q);
    bTotalPages = Math.max(1, Math.ceil(d.total/d.page_size));
    $('tb-bidding').innerHTML = d.items.map(x=>'<tr>'+
      '<td>'+domTags(x.domains)+'</td><td>'+esc(x.notice_type||'—')+'</td>'+
      '<td class="limit" title="'+esc(x.title)+'">'+cut(x.title,40)+'</td>'+
      '<td class="limit">'+esc(x.purchaser||x.fund_company||'—')+'</td>'+
      '<td class="money">'+(x.budget_yuan?money(x.budget_yuan):(x.budget_text?esc(x.budget_text):'—'))+'</td>'+
      '<td>'+date(x.deadline)+'</td><td>'+esc(x.source)+'</td>'+
      '<td><button onclick="showBiddingDetail(\''+esc(x.id)+'\')">详情</button>'+(x.url?' <a href="'+esc(x.url)+'" target="_blank" rel="noopener">原页</a>':'')+'</td></tr>').join('') || '<tr><td colspan="8" class="empty">暂无招标数据，请运行 python run_bidding.py 采集</td></tr>';
    $('b-pg-info').textContent = '第 '+bpage+' / '+bTotalPages+' 页 · 共 '+d.total+' 条';
    $('b-pg-prev').disabled = bpage<=1; $('b-pg-next').disabled = bpage>=bTotalPages;
  }catch(e){ $('tb-bidding').innerHTML='<tr><td colspan="8" class="empty">加载失败：'+esc(e.message)+'</td></tr>'; }
}
async function scanBiddingSources(){
  const btn = $('b-scan-btn');
  if(btn.disabled) return;
  const label = btn.textContent;
  btn.disabled = true; btn.textContent = '扫描中…';
  $('b-scan-result').textContent = '正在扫描招标信源，请稍候（各源按配置间隔礼貌请求）…';
  $('tb-scan').innerHTML = '<tr><td colspan="6" class="empty" style="padding:18px">扫描中…</td></tr>';
  try{
    const r = await fetch('/api/admin/bidding/scan', {method:'POST'});
    if(!r.ok) throw new Error('HTTP '+r.status);
    const d = await r.json();
    if(d.skipped || !d.ok){
      $('b-scan-result').textContent = '扫描未执行：' + (d.reason || '未启用招标采集');
    }else{
      const domains = Object.entries(d.by_domain||{}).map(x=>x[0]+' '+x[1]).join('、') || '—';
      $('b-scan-result').innerHTML = '本轮新增 <b>'+d.new+'</b> 条；招标库共 <b>'+d.total+'</b> 条；领域分布：'+esc(domains);
    }
    $('tb-scan').innerHTML = (d.sources||[]).map(x=>{
      const reach = x.reachable ? '<span class="scan-status-ok">是</span>' : '<span class="scan-status-error">否</span>';
      const statusText = x.status==='ok' ? '成功' : (x.status==='blocked' ? '限流/降级' : (x.status==='error' ? '失败' : esc(x.status||'—')));
      const cls = x.status==='ok' ? 'scan-status-ok' : (x.status==='blocked' ? 'scan-status-blocked' : 'scan-status-error');
      const reason = x.reason ? esc(x.reason) : '<span class="muted">—</span>';
      const title = x.reason ? esc(x.reason) : '';
      return '<tr><td>'+esc(x.source)+'</td><td>'+reach+'</td><td class="'+cls+'">'+statusText+'</td><td>'+(x.count||0)+'</td><td>'+(x.new_count||0)+'</td><td class="limit" title="'+title+'">'+reason+'</td></tr>';
    }).join('') || '<tr><td colspan="6" class="empty" style="padding:18px">没有启用中的招标信源</td></tr>';
    loadBidding(1);
  }catch(e){
    $('b-scan-result').textContent = '扫描失败：'+e.message;
    $('tb-scan').innerHTML = '<tr><td colspan="6" class="empty" style="padding:18px">扫描失败：'+esc(e.message)+'</td></tr>';
  }finally{
    btn.disabled = false; btn.textContent = label;
  }
}
let biddingCache = {};
async function showBiddingDetail(id){
  let x; try{ x = await api('/api/bidding/notices/'+encodeURIComponent(id)); }catch(e){ alert('详情加载失败'); return; }
  if(x.error){ alert('未找到该记录'); return; }
  $('m-title').textContent = x.title||'（无标题）';
  $('m-dims').innerHTML = '<div class="dim" style="grid-column:span 5;background:#e6f4ff"><div class="n">关注领域</div><div class="v">'+domTags(x.domains)+'</div></div>';
  const fields = [['ID',x.id],['来源',x.source],['公告类型',x.notice_type],['领域',domTags(x.domains)],['采购人',x.purchaser],['基金公司',x.fund_company],['招标代理',x.agency],['预算',x.budget_yuan?money(x.budget_yuan):esc(x.budget_text||'—')],['地区',[x.province,x.city].filter(Boolean).join(' / ')],['投标截止',x.deadline],['发布日期',x.publish_date],['采集时间',x.collected_at],['原页',x.url?'<a href="'+esc(x.url)+'" target="_blank" rel="noopener">打开链接</a>':'—']];
  $('m-kv').innerHTML = fields.map(f=>'<div class="k">'+f[0]+'</div><div class="v">'+(f[1]||'—')+'</div>').join('');
  $('m-reasons').innerHTML = x.content ? '<div style="white-space:pre-wrap;max-height:220px;overflow:auto;font-size:13px">'+esc(x.content)+'</div>' : '<span class="muted">无正文</span>';
  $('modal').classList.add('show');
}

// ---------------- 推送客户 ----------------
let subCache = {}, editingSubId = '';
async function apiSend(p, method, body){
  const opt = {method: method||'GET'};
  if(body !== undefined){ opt.headers={'Content-Type':'application/json'}; opt.body=JSON.stringify(body); }
  const r = await fetch(p, opt);
  if(!r.ok){ let msg=r.statusText; try{ const j=await r.json(); msg=j.detail||msg; }catch(e){} throw new Error(msg); }
  return r.json();
}
async function loadSubs(){
  try{
    const d = await api('/api/admin/subscribers');
    subCache = {}; d.items.forEach(x=>subCache[x.id]=x);
    $('tb-subs').innerHTML = d.items.map(x=>'<tr>'+
      '<td>'+esc(x.name)+'</td>'+
      '<td><code style="font-size:12px;cursor:pointer" title="点击复制" onclick="copyText(\''+esc(x.config_code)+'\')">'+esc(x.config_code||'—')+'</code></td>'+
      '<td>'+esc(x.channel)+'</td>'+
      '<td class="limit" title="'+esc(x.webhook_masked)+'">'+esc(x.webhook_masked||'—')+'</td>'+
      '<td>'+esc(x.secret_masked||'—')+'</td><td>'+esc(x.categories)+'</td><td>'+esc(x.keyword)+'</td>'+
      '<td>'+(x.enabled?'<span class="tag tag-bc">启用</span>':'<span class="tag">停用</span>')+'</td>'+
      '<td class="limit">'+esc(x.note||'—')+'</td>'+
      '<td><button onclick="editSub(\''+esc(x.id)+'\')">编辑</button> '+
      '<button onclick="regenCode(\''+esc(x.id)+'\')">换码</button> '+
      '<button onclick="testSub(\''+esc(x.id)+'\')">测试</button> '+
      '<button onclick="toggleSub(\''+esc(x.id)+'\','+(!x.enabled)+')">'+(x.enabled?'停用':'启用')+'</button> '+
      '<button onclick="delSub(\''+esc(x.id)+'\')">删除</button></td></tr>').join('') || '<tr><td colspan="10" class="empty">暂无客户，点击「+ 新增客户」</td></tr>';
  }catch(e){ $('tb-subs').innerHTML='<tr><td colspan="10" class="empty">加载失败：'+esc(e.message)+'</td></tr>'; }
}
function copyText(s){
  if(navigator.clipboard) navigator.clipboard.writeText(s).then(()=>alert('配置码已复制：'+s));
  else prompt('复制配置码：',s);
}
async function regenCode(id){
  if(!confirm('重置后旧配置码立即失效，客户需在 App 重新输入新码。继续？')) return;
  try{ const r=await apiSend('/api/admin/subscribers/'+encodeURIComponent(id)+'/regenerate-code','POST');
    alert('新配置码：'+r.config_code+'\n请发给客户'); loadSubs(); }
  catch(e){ alert('重置失败：'+e.message); }
}
function subChannelHint(){
  const c=$('s-channel').value;
  $('s-whint').textContent = c==='serverchan' ? 'Server酱 Turbo：填 SCT 开头的 SendKey（不要带 .send 后缀）' : '填完整的机器人 Webhook URL（含 access_token）';
}
function openSub(id){
  editingSubId = id||'';
  const x = id ? subCache[id] : null;
  $('s-title').textContent = x ? '编辑推送客户' : '新增推送客户';
  $('s-name').value = x?x.name:'';
  $('s-channel').value = x?x.channel:'dingtalk';
  $('s-webhook').value = '';
  $('s-webhook').placeholder = x && x.has_webhook ? ('留空保留原值：'+x.webhook_masked) : '钉钉/企微填完整 Webhook URL；Server酱填 SendKey';
  $('s-secret').value = '';
  $('s-secret').placeholder = x && x.has_secret ? ('留空保留原值：'+x.secret_masked) : '钉钉 SEC 开头；留空表示不启用加签';
  $('s-cats').value = x?x.categories:'B,C';
  $('s-keyword').value = x?x.keyword:'resource';
  $('s-note').value = x?x.note:'';
  $('s-enabled').checked = x?x.enabled:true;
  subChannelHint();
  $('modal-sub').classList.add('show');
}
function closeSub(){ $('modal-sub').classList.remove('show'); }
async function saveSub(){
  const body = {name:$('s-name').value, channel:$('s-channel').value,
    categories:$('s-cats').value, keyword:$('s-keyword').value,
    note:$('s-note').value, enabled:$('s-enabled').checked};
  const wh=$('s-webhook').value.trim(), sec=$('s-secret').value.trim();
  if(wh) body.webhook=wh;
  if(sec) body.secret=sec;
  try{
    if(editingSubId) await apiSend('/api/admin/subscribers/'+encodeURIComponent(editingSubId),'PUT',body);
    else await apiSend('/api/admin/subscribers','POST',body);
    closeSub(); loadSubs(); alert('已保存');
  }catch(e){ alert('保存失败：'+e.message); }
}
async function testSub(id){
  try{ const r=await apiSend('/api/admin/subscribers/'+encodeURIComponent(id)+'/test','POST'); alert(r.ok?'测试消息已发送，请查看钉钉/企微群':'发送失败，请检查 Webhook/加签/关键词，并看服务端日志'); }
  catch(e){ alert('测试失败：'+e.message); }
}
async function toggleSub(id, enabled){
  try{ await apiSend('/api/admin/subscribers/'+encodeURIComponent(id)+'/enabled?enabled='+enabled,'POST'); loadSubs(); }
  catch(e){ alert('操作失败：'+e.message); }
}
async function delSub(id){
  if(!confirm('确定删除这个客户？')) return;
  try{ await apiSend('/api/admin/subscribers/'+encodeURIComponent(id),'DELETE'); loadSubs(); }
  catch(e){ alert('删除失败：'+e.message); }
}

async function showDetail(id){
  let x; try{ x = await api('/api/admin/listings/'+encodeURIComponent(id)); }catch(e){ alert('详情加载失败'); return; }
  if(x.error){ alert('未找到该记录'); return; }
  $('m-title').textContent = x.title||'（无标题）';
  const dimNames = {value:'性价比',title:'权属',risk:'安全',seller:'挂牌方',time:'时效'};
  const detail = x.score_detail || {value:x.value_score,title:x.title_score,risk:x.risk_score,seller:x.seller_score,time:x.time_score};
  $('m-dims').innerHTML = ['value','title','risk','seller','time'].map(k=>{
    const v = Number(detail[k]||0); const cls=v>=75?'high':(v>=55?'mid':'low');
    const color = v>=75?'var(--ok)':(v>=55?'var(--warn)':'var(--danger)');
    return '<div class="dim"><div class="n">'+(dimNames[k]||k)+'</div><div class="v '+cls+'">'+v+'</div><div class="track"><div class="fill" style="width:'+v+'%;background:'+color+'"></div></div></div>';
  }).join('') + '<div class="dim" style="grid-column:span 5;background:#e6f4ff"><div class="n">综合评分</div><div class="v high">'+x.score+'</div><div class="n">市场基准：'+esc(x.market_basis||'—')+'</div></div>';
  const fields = [['ID',x.id],['来源',x.source],['分类',x.category==='B'?'企业类 B':(x.category==='BC'?'双推 BC（企业+个人）':'个人类 C')],['资产类型',x.asset_type],['地区',[x.province,x.city,x.district].filter(Boolean).join(' / ')],['面积',x.area_sqm?x.area_sqm+' ㎡':'—'],['挂牌价',x.price_yuan?money(x.price_yuan):'—'],['价格原文',x.price_text],['评估价',x.appraisal_yuan?money(x.appraisal_yuan):'—'],['折扣率',x.discount_rate?x.discount_rate:'—'],['单价',x.unit_price?x.unit_price+' 元/㎡':'—'],['截止时间',x.deadline],['转让方',x.seller],['转让方等级',x.seller_grade],['二次挂牌',x.second_listing?'是':'否'],['瑕疵说明',x.has_defect_note?'有':'无'],['用途',x.use_type],['发布时间',x.published_at],['采集时间',x.collected_at],['评分版本',x.scoring_version||'v1'],['原页',x.url?'<a href="'+esc(x.url)+'" target="_blank" rel="noopener">打开链接</a>':'—']];
  $('m-kv').innerHTML = fields.map(f=>'<div class="k">'+f[0]+'</div><div class="v">'+(f[1]||'—')+'</div>').join('');
  $('m-reasons').innerHTML = (x.score_reasons||[]).map(r=>'<span class="reason">'+esc(r)+'</span>').join('') || '<span class="muted">无</span>';
  $('modal').classList.add('show');
}
function closeModal(){ $('modal').classList.remove('show'); }

async function bootstrap(){
  try{ const d=await api('/api/admin/overview'); d.by_source.forEach(s=>{const o=document.createElement('option');o.value=s.source;o.textContent=s.source+' ('+s.n+')';$('f-source').appendChild(o);}); }catch(e){}
  try{ const d=await api('/api/admin/bidding/stats'); d.by_source.forEach(s=>{const o=document.createElement('option');o.value=s.source;o.textContent=s.source+' ('+s.n+')';$('b-source').appendChild(o);}); }catch(e){}
  loadAll();
}
bootstrap();
</script>
</body>
</html>
"""


@router.get("/admin", response_class=HTMLResponse)
def admin_page():
    return ADMIN_HTML
