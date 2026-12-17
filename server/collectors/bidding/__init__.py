# -*- coding: utf-8 -*-
"""招标信息采集器注册与构建（独立于标的库 collectors 注册表）。"""
from .ccgp import CcgpCollector
from .generic import GenericBiddingCollector
from .huaan import HuaanCollector
from .jzcg import JzcgCollector
from .tobacco import TobaccoCollector

REGISTRY = {
    "bidding_ccgp": CcgpCollector,
    "bidding_generic": GenericBiddingCollector,
    "bidding_huaan": HuaanCollector,
    "bidding_jzcg": JzcgCollector,
    "bidding_tobacco": TobaccoCollector,
}


def build_bidding_collectors(config: dict) -> list:
    """从 config.yaml 的 bidding.sources 构建启用的招标采集器。"""
    out = []
    sources = config.get("bidding", {}).get("sources", {})
    for name, cls in REGISTRY.items():
        cfg = sources.get(name, {})
        if cfg.get("enabled", False):
            out.append(cls(cfg))
    return out
