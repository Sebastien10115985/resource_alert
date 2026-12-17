# -*- coding: utf-8 -*-
"""通用静态页招标采集器：配置化 URL 列表 + 链接锚文本解析。

适用于 jzcg.pbc.gov.cn（人民银行集采）、基金公司官网采购公示栏等静态 HTML 页面。
只需在 config.yaml 配 urls（栏目页地址）与 link_contains（链接过滤词），
无需为每个站点写一个类。抓不到就返回 0 条，不伪造。
"""
import re
import urllib.parse

from .base import BiddingBaseCollector, extract_links


class GenericBiddingCollector(BiddingBaseCollector):
    name = "bidding_generic"

    def __init__(self, config: dict):
        super().__init__(config)
        self.urls = config.get("urls", [])
        self.link_contains = config.get("link_contains", [])
        self.notice_type = config.get("notice_type", "采购公告")
        self.purchaser = config.get("purchaser", "")

    def collect(self):
        self.last_block_reason = ""
        out, seen = [], set()
        for url in self.urls:
            html = self.get(url)
            if not html:
                continue
            for href, anchor in extract_links(html):
                if self.link_contains and not any(k in href for k in self.link_contains):
                    continue
                full = urllib.parse.urljoin(url, href)
                if full in seen:
                    continue
                m = re.search(r"(20\d{2})[-./年](\d{1,2})[-./月](\d{1,2})", anchor)
                pub = ""
                title = anchor
                if m:
                    pub = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
                    title = re.sub(r"20\d{2}[-./年]\d{1,2}[-./月]\d{1,2}日?", "", anchor).strip()
                n = self._make(
                    full, title, notice_type=self.notice_type,
                    purchaser=self.purchaser, publish_date=pub,
                )
                if n:
                    seen.add(full)
                    out.append(n)
            self.polite_sleep()
        return out
