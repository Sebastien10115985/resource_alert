# -*- coding: utf-8 -*-
"""中国政府采购网 search.ccgp.gov.cn —— 公开搜索页，免登录。

合规：只请求匿名公开搜索页；请求间隔由 config 控制（默认 ≥4s）；
命中 VAPTCHA/风控页时优雅降级返回 0 条并记录原因，不识别/不绕过验证码。

说明：ccgp 搜索页 `bxsearch` 的 HTML 结构历史上多次改版，本采集器用"链接+锚文本"
的通用解析并靠领域关键词收敛，能抓多少抓多少；若改版导致选择器失效，
表现为返回 0 条而非报错——这正是"不硬闯、不伪造"的设计。
"""
import re
import urllib.parse

from common import clean_text
from .base import BiddingBaseCollector, extract_links


class CcgpCollector(BiddingBaseCollector):
    name = "bidding_ccgp"

    def __init__(self, config: dict):
        super().__init__(config)
        self.base = config.get("base", "https://search.ccgp.gov.cn").rstrip("/")
        self.keywords = config.get("keywords", ["物联网", "信息化", "软件", "基金"])
        self.pages = int(config.get("pages", 1))

    def _search_url(self, kw: str, page: int) -> str:
        q = {
            "searchtype": "1", "page_index": str(page), "bidSort": "0",
            "pinMu": "0", "bidType": "0", "dbselect": "bidx", "kw": kw,
        }
        return f"{self.base}/bxsearch?{urllib.parse.urlencode(q)}"

    def collect(self):
        self.last_block_reason = ""
        out = []
        seen = set()
        for kw in self.keywords:
            for page in range(1, self.pages + 1):
                html = self.get(
                    self._search_url(kw, page),
                    headers={"Referer": "https://www.ccgp.gov.cn/"},
                )
                if not html:
                    self.last_block_reason = "搜索页返回空"
                    break
                if ("验证码" in html or "频繁访问" in html or "访问过于" in html) and "bxsearch" not in html:
                    self.last_block_reason = "命中验证码/限流页，优雅降级"
                    break
                links = extract_links(html)
                got = 0
                for href, title in links:
                    if "ccgp.gov.cn" not in href and not href.startswith("/"):
                        continue
                    if not re.search(r"/(cggg|zfcg|ggxx)/", href):
                        continue
                    url = urllib.parse.urljoin("https://www.ccgp.gov.cn", href)
                    if url in seen:
                        continue
                    # 列表页通常在锚文本后附日期，这里从标题里拆出 YYYY-MM-DD
                    m = re.search(r"(20\d{2})[-./年](\d{1,2})[-./月](\d{1,2})", title)
                    pub = ""
                    if m:
                        pub = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
                        title = re.sub(r"20\d{2}[-./年]\d{1,2}[-./月]\d{1,2}日?", "", title).strip()
                    n = self._make(url, title, publish_date=pub,
                                   notice_type="招标公告", raw=f"kw={kw}")
                    if n:
                        seen.add(url)
                        out.append(n)
                        got += 1
                self.polite_sleep()
                if got == 0:
                    break  # 该关键词无命中，不深翻
        return out
