# -*- coding: utf-8 -*-
"""推送：企业微信/钉钉机器人 + Server酱。密钥从环境变量读取，不写死在代码里。

支持两类接收方：
1. 所有者全局通道（config.yaml / 环境变量）——原行为，通道名 dingtalk/wecom/serverchan；
2. 多客户订阅者（数据库 subscribers 表）——每个客户独立 webhook/密钥/分类，
   通道名 sub:<subscriber_id>，独立按日期去重，互不干扰。
"""
import os
import json
import time
import hmac
import hashlib
import base64
import urllib.parse
import urllib.request
from datetime import datetime

from common import Listing


def _dingtalk_signed_url(webhook: str, secret: str) -> str:
    """按钉钉加签规则生成带 timestamp/sign 的 Webhook。无 secret 时原样返回。

    钉钉加签：string_to_sign = timestamp + "\\n" + secret，用 secret 做 HMAC-SHA256，
    Base64 后 URL 编码，作为 sign 参数，与 timestamp 一起拼到 Webhook 查询串。
    """
    if not secret:
        return webhook
    timestamp = str(round(time.time() * 1000))
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(secret.encode("utf-8"), string_to_sign.encode("utf-8"),
                         digestmod=hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
    sep = "&" if "?" in webhook else "?"
    return f"{webhook}{sep}timestamp={timestamp}&sign={sign}"


def _check_body(raw: str) -> bool:
    """钉钉/企微/Server酱 HTTP 200 也可能在 body 里报业务错误，统一检查 errcode/code。"""
    try:
        j = json.loads(raw)
    except (ValueError, TypeError):
        return True
    if "errcode" in j and j["errcode"] != 0:
        print("  push ERR errcode", j["errcode"], str(j.get("errmsg", ""))[:80])
        return False
    if "code" in j and j["code"] not in (0, "0"):
        print("  push ERR code", j["code"], str(j.get("msg", ""))[:80])
        return False
    if "errno" in j and j["errno"] not in (0, "0"):
        print("  push ERR errno", j["errno"], str(j.get("errmsg", ""))[:80])
        return False
    return True


def _post_json(url: str, payload: dict) -> bool:
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data,
                                     headers={"Content-Type": "application/json; charset=utf-8"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200 and _check_body(r.read().decode("utf-8", "ignore"))
    except Exception as e:
        print("  push ERR", str(e)[:100])
        return False


def _post_serverchan(sendkey: str, title: str, md: str) -> bool:
    try:
        data = urllib.parse.urlencode({"title": title, "desp": md}).encode()
        req = urllib.request.Request(f"https://sctapi.ftqq.com/{sendkey}.send", data=data)
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200 and _check_body(r.read().decode("utf-8", "ignore"))
    except Exception as e:
        print("  serverchan ERR", str(e)[:100])
        return False


def build_daily_markdown(date: str, by_cat: dict[str, list[Listing]],
                         cats=None) -> str:
    """生成日报 Markdown。cats 为 None 时 B/C 全量；否则只输出指定分类（如 ['B']）。"""
    # 标题含小写 resource：钉钉机器人若设了自定义关键词 resource，正文必须包含它才能推送成功
    lines = [f"## resource · 每日资源优选 · {date}"]
    wanted = tuple(cats) if cats else ("B", "C")
    for cat, name in (("B", "企业类"), ("C", "个人类")):
        if cat not in wanted:
            continue
        lines.append(f"\n**{name} Top{len(by_cat.get(cat, []))}**")
        items = by_cat.get(cat, [])[:10]
        if not items:
            lines.append("- 本类暂无符合条件的标的")
        for i, l in enumerate(items, 1):
            price = l.price_text or ("面议" if not l.price_yuan else f"{l.price_yuan:,.0f}元")
            reasons = "、".join(l.score_reasons[:2])
            link = f"[查看]({l.url})" if l.url else ""
            lines.append(f"{i}. {link} {l.title[:40]} — {price} · 评分{l.score}\n   {reasons}")
    lines.append("\n> 国资产权不担保瑕疵，出价前请自行尽调（权属/规划/抵押/环保）。")
    return "\n".join(lines)


def _send_to_sub(sub: dict, md: str, title: str) -> bool:
    """按订阅者通道发送消息。webhook 字段对 Server酱 为 sendkey。"""
    ch = str(sub.get("channel") or "dingtalk").lower()
    webhook = str(sub.get("webhook") or "").strip()
    if not webhook:
        return False
    if ch == "dingtalk":
        secret = str(sub.get("secret") or "").strip()
        return _post_json(_dingtalk_signed_url(webhook, secret),
                          {"msgtype": "markdown", "markdown": {"title": title, "text": md}})
    if ch == "wecom":
        return _post_json(webhook, {"msgtype": "markdown", "markdown": {"content": md}})
    if ch == "serverchan":
        return _post_serverchan(webhook, title, md)
    print("  push ERR unknown channel", ch)
    return False


def _sub_categories(sub: dict) -> tuple:
    raw = str(sub.get("categories") or "B,C").upper()
    parts = tuple(x.strip() for x in raw.split(",") if x.strip() in ("B", "C"))
    return parts or ("B", "C")


def send_test_message(sub: dict) -> bool:
    """给单个订阅者发测试消息。标题与正文都含自定义关键词（默认 resource）。"""
    kw = str(sub.get("keyword") or "resource").strip() or "resource"
    title = f"{kw} · 推送测试"
    md = (f"## {kw} · 推送测试\n\n"
          f"这是一条来自「闲置资源优选」系统的测试消息。\n\n"
          f"- 客户：{sub.get('name', '')}\n"
          f"- 通道：{sub.get('channel', '')}\n"
          f"- 时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
          f"> 收到即表示 Webhook / 加签 / 关键词配置正确。")
    return _send_to_sub(sub, md, title)


def push_daily(config: dict, date: str, by_cat: dict[str, list[Listing]],
               already_pushed_fn=None, subscribers=None) -> dict[str, bool]:
    pcfg = config.get("push", {})
    if not pcfg.get("enabled", False):
        return {"skipped": True}

    md = build_daily_markdown(date, by_cat)
    results = {}
    channels = pcfg.get("channels", {})

    # ---------- 1. 所有者全局通道（原行为，不受订阅者影响） ----------
    wecom = os.environ.get("WECOM_BOT_WEBHOOK") or channels.get("wecom_bot", "")
    if wecom:
        if not (already_pushed_fn and already_pushed_fn(date, "wecom")):
            results["wecom"] = _post_json(wecom, {"msgtype": "markdown", "markdown": {"content": md}})

    ding = os.environ.get("DINGTALK_BOT_WEBHOOK") or channels.get("dingtalk_bot", "")
    if ding:
        if not (already_pushed_fn and already_pushed_fn(date, "dingtalk")):
            secret = os.environ.get("DINGTALK_BOT_SECRET") or channels.get("dingtalk_secret", "")
            results["dingtalk"] = _post_json(
                _dingtalk_signed_url(ding, secret),
                {"msgtype": "markdown", "markdown": {"title": "每日资源优选", "text": md}})

    key = os.environ.get("SERVERCHAN_KEY") or channels.get("serverchan_key", "")
    if key:
        if not (already_pushed_fn and already_pushed_fn(date, "serverchan")):
            results["serverchan"] = _post_serverchan(key, f"每日资源优选 {date}", md)

    # ---------- 2. 多客户订阅者：逐个签名、按分类过滤、独立去重 ----------
    for sub in (subscribers or []):
        if not sub.get("enabled"):
            continue
        ch_key = f"sub:{sub.get('id')}"
        if already_pushed_fn and already_pushed_fn(date, ch_key):
            continue
        sub_md = build_daily_markdown(date, by_cat, _sub_categories(sub))
        results[ch_key] = _send_to_sub(sub, sub_md, f"每日资源优选 {date}")

    return results
