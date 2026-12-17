# -*- coding: utf-8 -*-
"""中国人民银行集中采购中心 jzcg.pbc.gov.cn —— 公开 JSON 接口（实测 2026-12-17）。

首页/栏目页只是导航壳，公告由前端 AJAX 调此接口渲染：
  GET /freecms/rest/v1/notice/selectInfoMoreChannel.do?siteId=...&channel=...&...
返回 {code:'200', total, data:[{title, pageurl, fieldValues:{f_purchaser, f_budget,
f_agency, f_openTenderTime, f_regionName, f_noticeTypeName, ...}}]}
无需登录/验证码。免爬，礼貌间隔由 config 控制。

注意：purchasingtype=1（总行）/2（分支机构），channel 对两者不同；分别请求。
"""
import json
import urllib.parse

from common import to_yuan
from .base import BiddingBaseCollector


# 实测有效参数（2026-12-17）；若站点改版 siteId/channel 可能变化，需重新抓包校准
DEFAULTS = {
    "site_id": "9e9a312c-e98f-4516-95ff-74af73e2f6c4",
    "channel_head": "4081b14c-c0a5-4585-ae0f-60c72b29beb0",  # purchasingtype=1 总行
    "channel_branch": "4081b14c-c0a5-4585-ae0f-60c72b29beb0",  # 实测 code=2 用同 channel 也返回数据
}


class JzcgCollector(BiddingBaseCollector):
    name = "bidding_jzcg"

    def __init__(self, config: dict):
        super().__init__(config)
        self.base = config.get("base", "https://jzcg.pbc.gov.cn").rstrip("/")
        self.api = f"{self.base}/freecms/rest/v1/notice/selectInfoMoreChannel.do"
        self.pages = int(config.get("pages", 2))
        self.page_size = int(config.get("page_size", 20))
        self.site_id = config.get("site_id", DEFAULTS["site_id"])
        self.channels = config.get("channels", {"1": DEFAULTS["channel_head"],
                                                "2": DEFAULTS["channel_branch"]})

    def _fetch(self, purchasingtype: str, page: int) -> dict:
        q = {
            "siteId": self.site_id,
            "channel": self.channels.get(purchasingtype, DEFAULTS["channel_head"]),
            "noticeType": "00101,001052,001053",
            "currPage": str(page), "pageSize": str(self.page_size),
            "operationStartTime": "", "operationEndTime": "",
            "title": "", "purchaseManner": "",
            "purchasingtype": purchasingtype,
            "selectTimeName": "noticeTime",
        }
        raw = self.get(self.api + "?" + urllib.parse.urlencode(q),
                       headers={"Referer": self.base + "/"})
        try:
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    def collect(self):
        self.last_block_reason = ""
        out, seen = [], set()
        for ptype in ("1", "2"):  # 总行 / 分支机构
            for page in range(1, self.pages + 1):
                data = self._fetch(ptype, page)
                if str(data.get("code")) != "200":
                    if not data:
                        self.last_block_reason = "jzcg 接口返回空"
                    break
                rows = data.get("data") or []
                if not rows:
                    break
                for r in rows:
                    fv = r.get("fieldValues") or {}
                    title = (r.get("title") or fv.get("f_noticeName") or "").strip()
                    pageurl = r.get("pageurl") or ""
                    if not title or not pageurl:
                        continue
                    url = urllib.parse.urljoin(self.base, pageurl)
                    if url in seen:
                        continue
                    ext = str(r.get("id") or "").strip()
                    if ext:
                        # 用接口 id 作 external_id，保证稳定；若缺失退回 url hash
                        pass
                    budget_text = str(fv.get("f_budget") or "").strip()
                    pub = str(fv.get("f_noticeTime") or r.get("noticeTime") or "")[:10].replace("/", "-")
                    n = self._make(
                        url, title,
                        external_id_override=ext or None,
                        notice_type=fv.get("f_noticeTypeName") or "采购公告",
                        purchaser=fv.get("f_purchaser") or "",
                        agency=fv.get("f_agency") or "",
                        budget_text=budget_text,
                        province="", city=fv.get("f_regionName") or "",
                        deadline=str(fv.get("f_openTenderTime") or "")[:16],
                        publish_date=pub,
                        content="",  # 列表接口 content 为空，字段已结构化
                        raw=json.dumps(fv, ensure_ascii=False)[:1500],
                    )
                    if n:
                        seen.add(url)
                        out.append(n)
                self.polite_sleep()
        return out
