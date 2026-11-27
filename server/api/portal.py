# -*- coding: utf-8 -*-
"""客户自助接口：客户在手机 App 用配置码绑定/修改自己的推送配置。

安全边界：
- 用 X-Config-Code 请求头携带配置码作为唯一凭证（不进 URL，避免日志泄露）；
- 所有操作只针对该配置码对应的那一条订阅记录，绝不返回他人信息；
- webhook/secret 只回脱敏串，客户端留空即保留原值；
- 推送仍由服务端 run_daily 统一执行，App 不接触其他客户数据。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, Header, HTTPException
from common import load_config, ROOT
from db.store import Store
from pipeline.notifier import send_test_message

router = APIRouter()
_cfg = load_config()
DB_PATH = os.path.join(ROOT, _cfg.get("storage", {}).get("db_path", "data/listings.db"))


def _store() -> Store:
    return Store(DB_PATH)


def _require(code: str | None) -> tuple[Store, dict]:
    """校验配置码；无效则 401。返回 (store, 当前客户的订阅记录)。"""
    if not code:
        raise HTTPException(status_code=401, detail="缺少配置码，请先在 App 输入")
    store = _store()
    sub = store.get_subscriber_by_code(code.strip())
    if not sub:
        raise HTTPException(status_code=401, detail="配置码无效，请联系运营方确认")
    return store, sub


def _view(sub: dict) -> dict:
    """只回脱敏信息与偏好，不回 webhook/secret 明文。"""
    def mask(s):
        s = str(s or "")
        if not s:
            return ""
        return (s[:6] + "***" + s[-4:]) if len(s) > 8 else s[:2] + "***"
    return {
        "id": sub["id"],
        "name": sub["name"],
        "channel": sub["channel"],
        "webhook_masked": mask(sub["webhook"]),
        "secret_masked": mask(sub["secret"]),
        "has_webhook": bool(sub["webhook"]),
        "has_secret": bool(sub["secret"]),
        "categories": sub["categories"],
        "keyword": sub["keyword"],
        "enabled": bool(sub["enabled"]),
    }


@router.get("/api/portal/me")
def portal_me(x_config_code: str | None = Header(default=None)):
    """查询“我是谁”与当前配置（脱敏），供 App 首次进入时展示。"""
    _, sub = _require(x_config_code)
    return {"ok": True, "profile": _view(sub)}


@router.put("/api/portal/me")
def portal_update(body: dict, x_config_code: str | None = Header(default=None)):
    """客户修改自己的推送配置。webhook/secret 留空表示保留原值。"""
    store, sub = _require(x_config_code)
    data = dict(body)
    # 空串视为“不修改”，避免误清空已配置的密钥
    for k in ("webhook", "secret"):
        if not str(data.get(k) or "").strip():
            data.pop(k, None)
    # 不允许客户改配置码、备注、启停以外字段由白名单控制
    data.pop("name", None)  # 名称由运营方在后台维护，客户不改
    data.pop("note", None)
    try:
        store.bind_by_code(x_config_code.strip(), data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "profile": _view(store.get_subscriber_by_code(x_config_code.strip()))}


@router.post("/api/portal/test")
def portal_test(x_config_code: str | None = Header(default=None)):
    """给当前客户发一条测试消息，立即验证 webhook/加签/关键词。"""
    store, sub = _require(x_config_code)
    if not sub["webhook"]:
        raise HTTPException(status_code=400, detail="尚未配置 webhook，请先保存")
    ok = send_test_message(sub)
    store.log_push("TEST", f"sub:{sub['id']}", "ok" if ok else "fail", "客户自助测试")
    return {"ok": ok}


@router.delete("/api/portal/me")
def portal_unbind(x_config_code: str | None = Header(default=None)):
    """客户自助解绑：清空凭证并停用，保留配置码用于日后重新绑定。"""
    store, _ = _require(x_config_code)
    store.unbind_by_code(x_config_code.strip())
    return {"ok": True}
