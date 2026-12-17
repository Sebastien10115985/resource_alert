# -*- coding: utf-8 -*-
"""公共工具：配置加载、数值解析、统一 Schema、时间。"""
import os
import re
import json
import yaml
from dataclasses import dataclass, asdict, field
from typing import Any, Optional

ROOT = os.path.dirname(os.path.abspath(__file__))


def load_config(path: Optional[str] = None) -> dict:
    path = path or os.path.join(ROOT, "config.yaml")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def num(s: Any) -> Optional[float]:
    """从 '580万元' / '1,234.5' / '面议' 中抽数值；无则返回 None。"""
    if s is None:
        return None
    m = re.search(r"([\d,]+(?:\.\d+)?)", str(s))
    return float(m.group(1).replace(",", "")) if m else None


def to_yuan(value: Any, text: str = "") -> Optional[float]:
    """把价格统一换算成元。'580万元'→5,800,000；'1.33亿'→133,000,000。"""
    v = num(value if value not in (None, "") else text)
    if v is None:
        return None
    s = f"{value} {text}"
    if "亿" in s:
        return v * 100_000_000
    if "万" in s:
        return v * 10_000
    return v


def now_iso() -> str:
    from datetime import datetime
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class Listing:
    """统一标的 Schema，与开发文档 §4.1 及 Android 端 Listing.kt 对齐。"""
    source: str
    external_id: str
    title: str
    category: str = "C"                 # B=企业, C=个人, BC=企业+个人双推
    asset_type: str = ""
    province: str = ""
    city: str = ""
    district: str = ""
    area_sqm: Optional[float] = None
    price_yuan: Optional[float] = None
    price_text: str = ""
    appraisal_yuan: Optional[float] = None
    unit_price: Optional[float] = None
    discount_rate: Optional[float] = None
    deadline: str = ""
    seller: str = ""
    seller_grade: str = ""
    second_listing: bool = False
    has_defect_note: bool = False
    use_type: str = ""
    url: str = ""
    published_at: str = ""
    collected_at: str = field(default_factory=now_iso)
    score: int = 0
    score_reasons: list = field(default_factory=list)
    # v2 评分明细（性价比/权属/安全/挂牌方/时效，0-100）
    value_score: float = 0
    title_score: float = 0
    risk_score: float = 0
    seller_score: float = 0
    time_score: float = 0
    score_detail: dict = field(default_factory=dict)
    market_basis: str = ""
    scoring_version: str = "v1"
    raw: str = ""

    @property
    def key(self):
        return (self.source, self.external_id)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = f"{self.source}:{self.external_id}"
        return d


@dataclass
class BiddingNotice:
    """招标信息 Schema —— 独立于 Listing（标的是在挂资产，招标是待投标线索）。

    domains: 关注领域列表，取值 通信/软件/基金/工业物联网，可多选。
    """
    source: str
    external_id: str
    title: str
    url: str = ""
    notice_type: str = ""           # 招标公告/询比公告/资格预审/采购计划...
    domains: list = field(default_factory=list)
    purchaser: str = ""             # 采购人/招标人
    agency: str = ""                # 招标代理
    budget_yuan: Optional[float] = None
    budget_text: str = ""
    province: str = ""
    city: str = ""
    deadline: str = ""              # 投标截止/开标时间
    publish_date: str = ""
    fund_company: str = ""
    content: str = ""
    collected_at: str = field(default_factory=now_iso)
    raw: str = ""

    @property
    def key(self):
        return (self.source, self.external_id)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = f"{self.source}:{self.external_id}"
        return d


def clean_text(s: Any) -> str:
    return re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", str(s or ""))).strip()
