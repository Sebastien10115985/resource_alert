# -*- coding: utf-8 -*-
"""华安基金 采购项目公示页 —— 公开静态页，标题+正文同一页，无登录/验证码。

页面结构（实测 2026-12-17）：
  <a href="javascript:void(0);" onclick="aClick(2062)">【2026-11-20】算力卡采购公告</a>
  <ul id="2062" style="display:none"> ...正文... </ul>
每条公告的 id 即 external_id，正文直接内嵌，无需二次请求。
"""
import re

from .base import BiddingBaseCollector


class HuaanCollector(BiddingBaseCollector):
    name = "bidding_huaan"

    def __init__(self, config: dict):
        super().__init__(config)
        self.url = config.get("url", "https://www.huaan.com.cn/purchase_disclosure.html")
        self.purchaser = config.get("purchaser", "华安基金管理有限公司")
        self.fund_company = config.get("fund_company", "华安基金")
        self.max_items = int(config.get("max_items", 60))

    def _strip_tags(self, s: str) -> str:
        s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
        s = re.sub(r"<[^>]+>", " ", s)
        s = s.replace("&nbsp;", " ").replace("&amp;", "&")
        return re.sub(r"\s+", " ", s).strip()

    def collect(self):
        self.last_block_reason = ""
        html = self.get(self.url)
        if not html:
            self.last_block_reason = "华安基金页面返回空"
            return []
        if "频繁" in html and "采购" not in html:
            self.last_block_reason = "命中限流页，优雅降级"
            return []

        # 抓 <a onclick="aClick(ID)">标题</a> ... <ul id="ID">正文</ul>
        anchors = re.findall(
            r'<a[^>]*onclick=["\']aClick\((\d+)\)["\'][^>]*>(.*?)</a>',
            html, re.S | re.I,
        )
        bodies = dict(re.findall(r'<ul[^>]*id=["\'](\d+)["\'][^>]*>(.*?)</ul>', html, re.S | re.I))

        out = []
        for aid, anchor in anchors:
            if len(out) >= self.max_items:
                break
            title = self._strip_tags(anchor)
            m = re.match(r"【(20\d{2}-\d{2}-\d{2})】\s*(.*)", title)
            pub, name = "", title
            if m:
                pub, name = m.group(1), m.group(2).strip()
            content = self._strip_tags(bodies.get(aid, ""))[:2000]
            n = self._make(
                f"{self.url}#{aid}", name,
                notice_type="采购公告",
                purchaser=self.purchaser,
                publish_date=pub,
                content=content,
                raw=f"huaan_id={aid}",
            )
            if n:
                # 华安公示一定是基金公司采购，强制标注基金领域与公司名
                if "基金" not in n.domains:
                    n.domains = ["基金"] + n.domains
                n.fund_company = self.fund_company
                out.append(n)
        return out
