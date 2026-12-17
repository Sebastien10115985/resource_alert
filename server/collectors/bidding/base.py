# -*- coding: utf-8 -*-
"""招标采集器基类：继承通用 BaseCollector 的限速/重试，产出 BiddingNotice。"""
import re
import hashlib
from html.parser import HTMLParser

from common import BiddingNotice, clean_text, to_yuan
from ..base import BaseCollector
from .filter import classify_domains, detect_fund_company, is_result_notice


class _TextLinkParser(HTMLParser):
    """从 HTML 抽出 (href, 锚文本) 列表，标准库实现，零第三方依赖。"""

    def __init__(self):
        super().__init__()
        self.links = []
        self._href = None
        self._buf = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._buf = []

    def handle_data(self, data):
        if self._href is not None:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            text = clean_text("".join(self._buf))
            if text:
                self.links.append((self._href, text))
            self._href = None
            self._buf = []


def extract_links(html: str) -> list[tuple[str, str]]:
    p = _TextLinkParser()
    try:
        p.feed(html or "")
    except Exception:
        pass
    return p.links


class BiddingBaseCollector(BaseCollector):
    """招标采集器基类。config 从 config.yaml 的 bidding.sources.<name> 传入。"""

    name = "bidding_base"

    def __init__(self, config: dict):
        super().__init__(config)
        self.cfg = config
        self.last_block_reason = ""

    def _make(
        self, href: str, title: str, *, notice_type: str = "招标公告",
        purchaser: str = "", agency: str = "", budget_text: str = "",
        province: str = "", city: str = "", deadline: str = "",
        publish_date: str = "", content: str = "", raw: str = "",
        external_id_override: str | None = None,
    ) -> BiddingNotice | None:
        """统一构造 + 领域打标 + 结果类过滤；不符合关注领域返回 None。"""
        title = clean_text(title)
        if not title or is_result_notice(title):
            return None
        domains = classify_domains(title, content, purchaser)
        if not domains:
            return None
        ext = external_id_override or hashlib.md5(href.encode("utf-8")).hexdigest()[:20]
        return BiddingNotice(
            source=self.name,
            external_id=ext,
            title=title,
            url=href,
            notice_type=clean_text(notice_type),
            domains=domains,
            purchaser=clean_text(purchaser),
            agency=clean_text(agency),
            budget_yuan=to_yuan(None, budget_text) if budget_text else None,
            budget_text=budget_text,
            province=clean_text(province),
            city=clean_text(city),
            deadline=deadline,
            publish_date=publish_date,
            fund_company=detect_fund_company(purchaser, title),
            content=content[:2000],
            raw=raw[:1500],
        )

    def collect(self) -> list[BiddingNotice]:
        raise NotImplementedError
