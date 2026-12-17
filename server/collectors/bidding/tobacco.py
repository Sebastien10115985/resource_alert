# -*- coding: utf-8 -*-
"""中烟电子采购平台 cgjy.tobacco.com.cn —— 公开静态栏目页（实测 2026-12-17）。

栏目页（静态 HTML，无需登录）：
  /zcfwzb/index.jhtml  服务招标
  /zbhwzb/index.jhtml  货物招标
  /zchwzb/index.jhtml  其他货物招标
每条公告是 <a href="/zcfwzb/104967.jhtml">标题 发布日期: ... 详情</a>，
锚文本前面带"服务/货物"业务类型字样、后面带日期与"详情"，需清洗。
"""
import re
import urllib.parse

from .base import BiddingBaseCollector


class TobaccoCollector(BiddingBaseCollector):
    name = "bidding_tobacco"

    def __init__(self, config: dict):
        super().__init__(config)
        self.base = config.get("base", "https://cgjy.tobacco.com.cn").rstrip("/")
        self.columns = config.get("columns", ["zcfwzb", "zbhwzb", "zchwzb"])
        self.max_per_col = int(config.get("max_per_col", 15))

    def _clean_title(self, anchor: str):
        t = re.sub(r"\s+", " ", anchor).strip()
        # 去掉开头的业务类型字样（服务/货物/工程 招标 等）
        t = re.sub(r"^(服务|货物|工程)\s+", "", t)
        pub = ""
        m = re.search(r"(20\d{2})[-./年](\d{1,2})[-./月](\d{1,2})", t)
        if m:
            pub = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            t = t[:m.start()].strip()
        # 截掉尾部"详情/查看详情"等
        t = re.split(r"\s*(详情|查看详情|发布日期)\s*$", t)[0].strip()
        return t, pub

    def collect(self):
        self.last_block_reason = ""
        out, seen = [], set()
        for col in self.columns:
            url = f"{self.base}/{col}/index.jhtml"
            html = self.get(url)
            if not html:
                continue
            got = 0
            # 标题在 <span title="..."> 属性里，锚文本解析拿不到；直接按 <li> 块提取
            blocks = re.findall(r"<li[^>]*>(.*?)</li>", html, re.S | re.I)
            for block in blocks:
                if got >= self.max_per_col:
                    break
                m_href = re.search(rf'href="(/{col}/\d+\.jhtml)"', block, re.I)
                if not m_href:
                    continue
                # 优先取 span 的 title 属性，其次取 span 文本
                m_title = re.search(r'<span[^>]*title="([^"]{8,})"', block, re.I)
                if not m_title:
                    m_title = re.search(r'<span[^>]*>([^<]{8,})</span>', block, re.I)
                if not m_title:
                    continue
                title = m_title.group(1).strip()
                m_date = re.search(r"(20\d{2})[-./年](\d{1,2})[-./月](\d{1,2})", block)
                pub = (f"{m_date.group(1)}-{int(m_date.group(2)):02d}-{int(m_date.group(3)):02d}"
                       if m_date else "")
                full = urllib.parse.urljoin(self.base, m_href.group(1))
                if full in seen:
                    continue
                n = self._make(full, title, notice_type="招标公告",
                               publish_date=pub, raw=f"column={col}")
                if n:
                    seen.add(full)
                    out.append(n)
                    got += 1
            self.polite_sleep()
        return out
