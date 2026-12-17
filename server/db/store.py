# -*- coding: utf-8 -*-
"""SQLite 存储层：建表、upsert、变更检测、查询。M1 用本地 SQLite，上量后换云数据库只改这一层。"""
import os
import sys
import sqlite3
import json
import uuid
import secrets

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import Listing, BiddingNotice, now_iso, ROOT
from collectors.filter import is_concluded

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    category TEXT,
    asset_type TEXT,
    title TEXT,
    province TEXT, city TEXT, district TEXT,
    area_sqm REAL, price_yuan REAL, price_text TEXT,
    appraisal_yuan REAL, unit_price REAL, discount_rate REAL,
    deadline TEXT, seller TEXT, seller_grade TEXT,
    second_listing INTEGER DEFAULT 0, has_defect_note INTEGER DEFAULT 0,
    use_type TEXT, url TEXT, published_at TEXT, collected_at TEXT,
    score INTEGER DEFAULT 0, score_reasons TEXT, raw TEXT,
    value_score REAL DEFAULT 0, title_score REAL DEFAULT 0,
    risk_score REAL DEFAULT 0, seller_score REAL DEFAULT 0, time_score REAL DEFAULT 0,
    score_detail TEXT, market_basis TEXT DEFAULT '', scoring_version TEXT DEFAULT 'v1',
    UNIQUE(source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_listings_cat ON listings(category);
CREATE INDEX IF NOT EXISTS idx_listings_score ON listings(score);

CREATE TABLE IF NOT EXISTS listing_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id TEXT, field TEXT, old TEXT, new TEXT, changed_at TEXT
);

CREATE TABLE IF NOT EXISTS recommendations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT, category TEXT, listing_id TEXT, rank INTEGER, score INTEGER
);

CREATE TABLE IF NOT EXISTS push_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT, channel TEXT, status TEXT, detail TEXT
);

CREATE TABLE IF NOT EXISTS sources (
    name TEXT PRIMARY KEY, last_run TEXT, status TEXT, item_count INTEGER
);

-- 多客户订阅者：每个客户一个机器人通道，独立 webhook/密钥/分类偏好
CREATE TABLE IF NOT EXISTS subscribers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'dingtalk',   -- dingtalk / wecom / serverchan
    webhook TEXT NOT NULL DEFAULT '',
    secret TEXT NOT NULL DEFAULT '',            -- 钉钉加签 SEC（明文存本地 db，不进 Git）
    categories TEXT NOT NULL DEFAULT 'B,C',     -- 允许值 B / C / B,C
    keyword TEXT NOT NULL DEFAULT 'resource',   -- 钉钉自定义关键词，正文必须包含
    enabled INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT '',
    config_code TEXT NOT NULL DEFAULT '',       -- 客户自助配置码（App 用；唯一）
    created_at TEXT, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_subscribers_enabled ON subscribers(enabled);

-- 招标信息：独立于 listings 标的库，二者用途不同、互不干扰
CREATE TABLE IF NOT EXISTS bidding_notices (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    notice_type TEXT,
    domains TEXT,                    -- JSON 数组：通信/软件/基金/工业物联网
    title TEXT,
    purchaser TEXT,
    agency TEXT,
    budget_yuan REAL,
    budget_text TEXT,
    province TEXT, city TEXT,
    deadline TEXT,
    publish_date TEXT,
    fund_company TEXT,
    url TEXT,
    content TEXT,
    collected_at TEXT,
    raw TEXT,
    UNIQUE(source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_bidding_publish ON bidding_notices(publish_date);
CREATE INDEX IF NOT EXISTS idx_bidding_source ON bidding_notices(source);
"""

# 参与变更检测的字段
WATCH_FIELDS = ["price_yuan", "deadline", "title"]


class Store:
    def __init__(self, db_path: str):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        # 读写并发：WAL 模式下"写"不阻塞"读"、"读"不阻塞"写"——
        # 采集进程写库时 API/后台仍可查询，这正是两个 job 并发 + 在线服务需要的。
        # busy timeout 兜底多进程并发写（标的/招标两个采集同时写 sources 表）。
        self.conn = sqlite3.connect(db_path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        # journal_mode=WAL 是持久设置（写入 .db 文件头），每个连接都确认一次以防被改回。
        self.conn.execute("PRAGMA journal_mode=WAL")
        # synchronous=NORMAL：WAL 下崩溃最多丢最近事务，采集数据可重抓，换取更少 fsync。
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self):
        """旧库补列：Schema 新增字段时平滑升级，不丢历史数据。"""
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(listings)")}
        additions = {
            "value_score": "REAL DEFAULT 0",
            "title_score": "REAL DEFAULT 0",
            "risk_score": "REAL DEFAULT 0",
            "seller_score": "REAL DEFAULT 0",
            "time_score": "REAL DEFAULT 0",
            "score_detail": "TEXT",
            "market_basis": "TEXT DEFAULT ''",
            "scoring_version": "TEXT DEFAULT 'v1'",
        }
        for name, decl in additions.items():
            if name not in cols:
                self.conn.execute(f"ALTER TABLE listings ADD COLUMN {name} {decl}")
        scols = {r["name"] for r in self.conn.execute("PRAGMA table_info(subscribers)")}
        if "config_code" not in scols:
            self.conn.execute("ALTER TABLE subscribers ADD COLUMN config_code TEXT NOT NULL DEFAULT ''")
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_subscribers_config_code "
            "ON subscribers(config_code) WHERE config_code<>''"
        )

    def upsert_listing(self, listing: Listing) -> bool:
        """写入或更新标的。返回 True 表示有新变更（新增或 WATCH_FIELDS 变化）。"""
        # 兜底：已成交/结果公示类不入库（采集器侧已过滤，这里防其他来源/旧数据混入）
        if is_concluded(listing):
            return False
        d = listing.to_dict()
        lid = d["id"]
        old = self.conn.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()
        changed = False

        if old is None:
            self._insert(d)
            self._log_change(lid, "status", "", "新增", listing.collected_at)
            changed = True
        else:
            for f in WATCH_FIELDS:
                newv = d.get(f)
                oldv = old[f]
                # 数值型按数值比较（容忍浮点/单位差异）
                if f == "price_yuan":
                    if newv is not None and oldv is not None and abs(float(newv) - float(oldv)) > 0.01:
                        self._log_change(lid, f, str(oldv), str(newv), listing.collected_at)
                        changed = True
                elif newv and str(newv) != str(oldv):
                    self._log_change(lid, f, str(oldv), str(newv), listing.collected_at)
                    changed = True
            self._update(d)

        self.conn.commit()
        return changed

    def _insert(self, d: dict):
        d = dict(d)
        # SQLite 不支持 list/dict，JSON 序列化
        for k in ("score_reasons", "score_detail"):
            if isinstance(d.get(k), (list, dict)):
                d[k] = json.dumps(d[k], ensure_ascii=False)
        if isinstance(d.get("raw"), (list, dict)):
            d["raw"] = json.dumps(d["raw"], ensure_ascii=False)
        cols = [k for k in d.keys() if k != "id"]
        cols = ["id"] + cols
        ph = ",".join("?" for _ in cols)
        self.conn.execute(
            f"INSERT OR REPLACE INTO listings ({','.join(cols)}) VALUES ({ph})",
            [d.get(c) for c in cols],
        )

    def _update(self, d: dict):
        self._insert(d)  # INSERT OR REPLACE 即更新

    def _log_change(self, lid, field, old, new, at):
        self.conn.execute(
            "INSERT INTO listing_changes (listing_id,field,old,new,changed_at) VALUES (?,?,?,?,?)",
            (lid, field, old, new, at),
        )

    def save_recommendations(self, date: str, items_by_cat: dict):
        self.conn.execute("DELETE FROM recommendations WHERE date=?", (date,))
        written_scores = set()  # BC 标的会进 B/C 两组，评分明细只回写一次即可
        for cat, items in items_by_cat.items():
            for rank, it in enumerate(items, 1):
                lid = it.to_dict()["id"]
                # recommendations.category 用当前分组 cat：BC 标的在 B、C 各留一条，
                # 这样 App 按 category=B 或 C 查询时都能拉到它
                self.conn.execute(
                    "INSERT INTO recommendations (date,category,listing_id,rank,score) VALUES (?,?,?,?,?)",
                    (date, cat, lid, rank, it.score),
                )
                if lid in written_scores:
                    continue
                written_scores.add(lid)
                # 回写评分与理由到 listings，供 API/App 展示。
                # category 用标的自身的归属（可能是 BC），不能用分组 cat 覆盖。
                self.conn.execute(
                    """UPDATE listings SET score=?, score_reasons=?, category=?,
                       value_score=?, title_score=?, risk_score=?, seller_score=?, time_score=?,
                       score_detail=?, market_basis=?, scoring_version=? WHERE id=?""",
                    (
                        it.score, json.dumps(it.score_reasons, ensure_ascii=False), it.category,
                        getattr(it, "value_score", 0), getattr(it, "title_score", 0),
                        getattr(it, "risk_score", 0), getattr(it, "seller_score", 0),
                        getattr(it, "time_score", 0),
                        json.dumps(getattr(it, "score_detail", {}), ensure_ascii=False),
                        getattr(it, "market_basis", ""), getattr(it, "scoring_version", "v1"),
                        lid,
                    ),
                )
        self.conn.commit()

    def recommendations(self, date: str = "", category: str = "") -> list:
        sql = """SELECT l.* FROM recommendations r JOIN listings l ON l.id=r.listing_id WHERE 1=1"""
        args = []
        if date:
            sql += " AND r.date=?"; args.append(date)
        if category:
            sql += " AND r.category=?"; args.append(category)
        sql += " ORDER BY r.rank ASC"
        return [dict(x) for x in self.conn.execute(sql, args).fetchall()]

    def latest_date(self) -> str:
        r = self.conn.execute("SELECT MAX(date) FROM recommendations").fetchone()
        return r[0] or ""

    def changes(self, days: int = 7) -> list:
        sql = """SELECT c.*, l.title, l.url FROM listing_changes c
                 LEFT JOIN listings l ON l.id=c.listing_id
                 ORDER BY c.changed_at DESC LIMIT ?"""
        return [dict(x) for x in self.conn.execute(sql, (days * 50,)).fetchall()]

    def stats(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
        by_src = {}
        for r in self.conn.execute("SELECT source, COUNT(*) n, MAX(collected_at) t FROM listings GROUP BY source"):
            by_src[r["source"]] = {"item_count": r["n"], "last_run": r["t"]}
        return {"total": total, "sources": by_src}

    def mark_source(self, name: str, status: str, count: int):
        self.conn.execute(
            "INSERT INTO sources (name,last_run,status,item_count) VALUES (?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET last_run=excluded.last_run,status=excluded.status,item_count=excluded.item_count",
            (name, now_iso(), status, count),
        )
        self.conn.commit()

    def already_pushed(self, date: str, channel: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM push_log WHERE date=? AND channel=? AND status='ok' LIMIT 1",
            (date, channel),
        ).fetchone() is not None

    def log_push(self, date: str, channel: str, status: str, detail: str = ""):
        self.conn.execute(
            "INSERT INTO push_log (date,channel,status,detail) VALUES (?,?,?,?)",
            (date, channel, status, detail[:500]),
        )
        self.conn.commit()

    # ---------- 招标信息（独立于标的库） ----------
    def upsert_bidding(self, notice: BiddingNotice) -> bool:
        """写入或更新招标信息。返回 True 表示新增（供统计），重复则更新。"""
        d = notice.to_dict()
        nid = d["id"]
        exists = self.conn.execute(
            "SELECT 1 FROM bidding_notices WHERE id=?", (nid,)
        ).fetchone() is not None
        if isinstance(d.get("domains"), (list, tuple)):
            d["domains"] = json.dumps(d["domains"], ensure_ascii=False)
        if isinstance(d.get("raw"), (list, dict)):
            d["raw"] = json.dumps(d["raw"], ensure_ascii=False)
        cols = ["id"] + [k for k in d.keys() if k != "id"]
        ph = ",".join("?" for _ in cols)
        self.conn.execute(
            f"INSERT OR REPLACE INTO bidding_notices ({','.join(cols)}) VALUES ({ph})",
            [d.get(c) for c in cols],
        )
        self.conn.commit()
        return not exists

    def bidding_notices(
        self, domain: str = "", source: str = "", fund_company: str = "",
        keyword: str = "", days: int = 0, page: int = 1, page_size: int = 50,
    ) -> dict:
        """多条件分页查询。domain 用 LIKE 匹配 JSON 数组内的中文领域词。"""
        where, args = ["1=1"], []
        if domain:
            where.append("domains LIKE ?"); args.append(f'%"{domain}"%')
        if source:
            where.append("source=?"); args.append(source)
        if fund_company:
            where.append("fund_company LIKE ?"); args.append(f"%{fund_company}%")
        if keyword:
            where.append("(title LIKE ? OR purchaser LIKE ? OR content LIKE ?)")
            kw = f"%{keyword}%"; args += [kw, kw, kw]
        if days:
            where.append("date(publish_date) >= date('now', ?)")
            args.append(f"-{int(days)} days")
        w = " AND ".join(where)
        total = self.conn.execute(
            f"SELECT COUNT(*) FROM bidding_notices WHERE {w}", args
        ).fetchone()[0]
        rows = self.conn.execute(
            f"""SELECT * FROM bidding_notices WHERE {w}
                ORDER BY COALESCE(publish_date, collected_at) DESC, collected_at DESC
                LIMIT ? OFFSET ?""",
            args + [page_size, (page - 1) * page_size],
        ).fetchall()
        return {
            "items": [self._bidding_row(r) for r in rows],
            "total": total, "page": page, "page_size": page_size,
        }

    def bidding_detail(self, nid: str):
        r = self.conn.execute("SELECT * FROM bidding_notices WHERE id=?", (nid,)).fetchone()
        return self._bidding_row(r) if r else None

    @staticmethod
    def _bidding_row(r) -> dict:
        d = dict(r)
        try:
            d["domains"] = json.loads(d.get("domains") or "[]")
        except Exception:
            d["domains"] = []
        return d

    def bidding_stats(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) FROM bidding_notices").fetchone()[0]
        by_domain = {}
        for r in self.conn.execute("SELECT domains FROM bidding_notices"):
            for dom in self._bidding_row(r)["domains"]:
                by_domain[dom] = by_domain.get(dom, 0) + 1
        by_source = [dict(r) for r in self.conn.execute(
            "SELECT source, COUNT(*) n FROM bidding_notices GROUP BY source ORDER BY n DESC"
        )]
        latest = self.conn.execute(
            "SELECT MAX(collected_at) FROM bidding_notices"
        ).fetchone()[0] or ""
        return {"total": total, "by_domain": by_domain, "by_source": by_source,
                "last_collected": latest}

    # ---------- 多客户订阅者 ----------
    SUB_FIELDS = ("name", "channel", "webhook", "secret", "categories",
                  "keyword", "enabled", "note")

    # 配置码字母表：去掉易混淆的 O/0/I/1/l，方便口头/截图传达
    _CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

    @classmethod
    def _new_config_code(cls) -> str:
        return "RA-" + "".join(secrets.choice(cls._CODE_ALPHABET) for _ in range(10))

    @staticmethod
    def _norm_sub(data: dict, allow_empty_webhook: bool = False) -> dict:
        """规范化订阅者输入；抛 ValueError 表示字段不合法。"""
        d = dict(data)
        d["name"] = str(d.get("name") or "").strip()
        if not d["name"]:
            raise ValueError("客户名称不能为空")
        d["channel"] = str(d.get("channel") or "dingtalk").strip().lower()
        if d["channel"] not in ("dingtalk", "wecom", "serverchan"):
            raise ValueError("channel 只能是 dingtalk / wecom / serverchan")
        # serverchan 没有 webhook/secret，用 webhook 字段存 sendkey
        d["webhook"] = str(d.get("webhook") or "").strip()
        d["secret"] = str(d.get("secret") or "").strip()
        if not d["webhook"] and not allow_empty_webhook:
            raise ValueError("webhook（Server酱为 sendkey）不能为空")
        cats = d.get("categories", "B,C")
        if isinstance(cats, (list, tuple)):
            cats = ",".join(str(x) for x in cats)
        cats = str(cats or "B,C").upper().replace("，", ",")
        parts = [x.strip() for x in cats.split(",") if x.strip() in ("B", "C")]
        d["categories"] = ",".join(dict.fromkeys(parts)) or "B,C"
        d["keyword"] = str(d.get("keyword") or "resource").strip() or "resource"
        d["enabled"] = 1 if d.get("enabled", True) else 0
        d["note"] = str(d.get("note") or "").strip()
        return d

    def list_subscribers(self, enabled_only: bool = False) -> list:
        sql = "SELECT * FROM subscribers"
        if enabled_only:
            sql += " WHERE enabled=1"
        sql += " ORDER BY created_at, id"
        return [dict(r) for r in self.conn.execute(sql).fetchall()]

    def get_subscriber(self, sid: str):
        r = self.conn.execute("SELECT * FROM subscribers WHERE id=?", (sid,)).fetchone()
        return dict(r) if r else None

    def add_subscriber(self, data: dict, allow_empty_webhook: bool = False) -> str:
        d = self._norm_sub(data, allow_empty_webhook=allow_empty_webhook)
        sid = uuid.uuid4().hex[:12]
        now = now_iso()
        # 配置码唯一，碰撞时重新生成（概率极低）
        code = self._new_config_code()
        while self.conn.execute("SELECT 1 FROM subscribers WHERE config_code=?", (code,)).fetchone():
            code = self._new_config_code()
        self.conn.execute(
            "INSERT INTO subscribers (id,name,channel,webhook,secret,categories,keyword,enabled,note,config_code,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, d["name"], d["channel"], d["webhook"], d["secret"], d["categories"],
             d["keyword"], d["enabled"], d["note"], code, now, now),
        )
        self.conn.commit()
        return sid

    def update_subscriber(self, sid: str, data: dict) -> bool:
        old = self.get_subscriber(sid)
        if not old:
            return False
        merged = dict(old)
        merged.update({k: v for k, v in data.items() if k in self.SUB_FIELDS})
        d = self._norm_sub(merged, allow_empty_webhook=True)
        self.conn.execute(
            "UPDATE subscribers SET name=?,channel=?,webhook=?,secret=?,categories=?,keyword=?,enabled=?,note=?,updated_at=? WHERE id=?",
            (d["name"], d["channel"], d["webhook"], d["secret"], d["categories"],
             d["keyword"], d["enabled"], d["note"], now_iso(), sid),
        )
        self.conn.commit()
        return True

    def delete_subscriber(self, sid: str) -> bool:
        cur = self.conn.execute("DELETE FROM subscribers WHERE id=?", (sid,))
        self.conn.commit()
        return cur.rowcount > 0

    # ---------- 配置码（客户自助绑定，只操作自己那条） ----------
    def get_subscriber_by_code(self, code: str):
        r = self.conn.execute("SELECT * FROM subscribers WHERE config_code=?", (code or "",)).fetchone()
        return dict(r) if r else None

    def bind_by_code(self, code: str, data: dict) -> bool:
        """客户用配置码首次绑定/修改自己的推送配置。配置码本身不可改，只动允许的字段。"""
        sub = self.get_subscriber_by_code(code)
        if not sub:
            return False
        merged = dict(sub)
        merged.update({k: v for k, v in data.items() if k in self.SUB_FIELDS})
        d = self._norm_sub(merged)
        self.conn.execute(
            "UPDATE subscribers SET name=?,channel=?,webhook=?,secret=?,categories=?,keyword=?,enabled=?,updated_at=? WHERE id=?",
            (d["name"], d["channel"], d["webhook"], d["secret"], d["categories"],
             d["keyword"], d["enabled"], now_iso(), sub["id"]),
        )
        self.conn.commit()
        return True

    def unbind_by_code(self, code: str) -> bool:
        """客户自助解绑：清空 webhook/secret 并停用，保留订阅记录和配置码，方便重新绑定。"""
        sub = self.get_subscriber_by_code(code)
        if not sub:
            return False
        self.conn.execute(
            "UPDATE subscribers SET webhook='',secret='',enabled=0,updated_at=? WHERE id=?",
            (now_iso(), sub["id"]),
        )
        self.conn.commit()
        return True

    def regenerate_config_code(self, sid: str) -> str:
        code = self._new_config_code()
        while self.conn.execute("SELECT 1 FROM subscribers WHERE config_code=?", (code,)).fetchone():
            code = self._new_config_code()
        cur = self.conn.execute(
            "UPDATE subscribers SET config_code=?,updated_at=? WHERE id=?", (code, now_iso(), sid))
        if not cur.rowcount:
            raise ValueError("订阅者不存在")
        self.conn.commit()
        return code
