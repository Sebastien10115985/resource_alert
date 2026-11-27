# -*- coding: utf-8 -*-
"""多客户订阅者回归测试：数据库 CRUD、分类过滤、独立去重、测试消息关键词。"""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common import Listing
from db.store import Store
from pipeline import notifier


def _listing(cat="B"):
    return Listing(source="test", external_id=cat, title="测试标的", category=cat,
                   score=90, asset_type="房产", url="https://example.com")


class SubscriberStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "t.db"))

    def tearDown(self):
        self.store.conn.close()
        self.tmp.cleanup()

    def test_crud_and_normalization(self):
        sid = self.store.add_subscriber({
            "name": "甲方", "channel": "dingtalk", "webhook": "https://x/send?access_token=1",
            "secret": "SECxxx", "categories": ["C", "B"],
        })
        sub = self.store.get_subscriber(sid)
        self.assertEqual(sub["categories"], "C,B")
        self.assertEqual(sub["enabled"], 1)
        self.assertTrue(self.store.update_subscriber(sid, {"enabled": 0, "secret": ""}))
        sub = self.store.get_subscriber(sid)
        self.assertEqual(sub["enabled"], 0)
        self.assertEqual(sub["secret"], "")  # 显式空串会清空；API 层会先剔除空 secret
        self.assertEqual(len(self.store.list_subscribers(enabled_only=True)), 0)
        self.assertTrue(self.store.delete_subscriber(sid))
        self.assertIsNone(self.store.get_subscriber(sid))

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            self.store.add_subscriber({"name": "", "webhook": "x"})
        with self.assertRaises(ValueError):
            self.store.add_subscriber({"name": "x", "webhook": "x", "channel": "telegram"})

    def test_config_code_bind_isolation(self):
        a = self.store.add_subscriber({"name": "甲", "webhook": ""}, allow_empty_webhook=True)
        b = self.store.add_subscriber({"name": "乙", "webhook": ""}, allow_empty_webhook=True)
        ca = self.store.get_subscriber(a)["config_code"]
        cb = self.store.get_subscriber(b)["config_code"]
        self.assertTrue(ca.startswith("RA-") and cb.startswith("RA-"))
        self.assertNotEqual(ca, cb)
        # 甲用甲的码绑定，只改到甲自己的记录
        self.assertTrue(self.store.bind_by_code(ca, {"webhook": "https://a/send", "secret": "SEC_a"}))
        self.assertEqual(self.store.get_subscriber(a)["webhook"], "https://a/send")
        self.assertEqual(self.store.get_subscriber(b)["webhook"], "")
        # 无效码查不到
        self.assertIsNone(self.store.get_subscriber_by_code("RA-INVALID"))
        # 解绑清空凭证但保留码
        self.assertTrue(self.store.unbind_by_code(ca))
        row = self.store.get_subscriber(a)
        self.assertEqual(row["webhook"], "")
        self.assertEqual(row["enabled"], 0)
        self.assertEqual(row["config_code"], ca)
        # 换码后旧码失效
        new_code = self.store.regenerate_config_code(a)
        self.assertNotEqual(new_code, ca)
        self.assertIsNone(self.store.get_subscriber_by_code(ca))
        self.assertIsNotNone(self.store.get_subscriber_by_code(new_code))


class NotifierTest(unittest.TestCase):
    def setUp(self):
        self.by_cat = {"B": [_listing("B")], "C": [_listing("C")]}

    def test_markdown_category_filter(self):
        only_b = notifier.build_daily_markdown("2026-11-26", self.by_cat, ["B"])
        self.assertIn("企业类", only_b)
        self.assertNotIn("个人类", only_b)
        self.assertIn("resource", only_b)

    def test_push_dedup_and_sub_channel(self):
        subs = [{"id": "abc", "name": "甲", "channel": "dingtalk",
                 "webhook": "https://x/send", "secret": "", "categories": "C",
                 "keyword": "resource", "enabled": 1}]
        sent = []
        with patch.object(notifier, "_send_to_sub", side_effect=lambda sub, md, title: sent.append(md) or True):
            cfg = {"push": {"enabled": True, "channels": {}}}
            pushed = set()
            already = lambda d, ch: ch in pushed
            r = notifier.push_daily(cfg, "2026-11-26", self.by_cat,
                                    already_pushed_fn=already, subscribers=subs)
            self.assertTrue(r["sub:abc"])
            self.assertEqual(len(sent), 1)
            self.assertIn("个人类", sent[0])
            self.assertNotIn("企业类", sent[0])
            # 第二次：模拟已推送，应跳过
            pushed.add("sub:abc")
            r2 = notifier.push_daily(cfg, "2026-11-26", self.by_cat,
                                     already_pushed_fn=already, subscribers=subs)
            self.assertNotIn("sub:abc", r2)
            self.assertEqual(len(sent), 1)

    def test_test_message_has_keyword(self):
        seen = {}
        def fake(sub, md, title):
            seen.update(md=md, title=title)
            return True
        with patch.object(notifier, "_send_to_sub", side_effect=fake):
            self.assertTrue(notifier.send_test_message({"name": "甲", "channel": "dingtalk",
                                                        "keyword": "resource"}))
        self.assertIn("resource", seen["title"])
        self.assertIn("resource", seen["md"])


if __name__ == "__main__":
    unittest.main()
