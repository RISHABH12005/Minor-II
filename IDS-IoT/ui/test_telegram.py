"""Offline security regression tests; no real Telegram, MQTT, or hardware."""
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import telegram as bridge

class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "IDS_TELEGRAM_CHAT_ID": "101",
            "IDS_TELEGRAM_ADMIN_ID": "202",
            "IDS_ALLOWED_USERS": '{"11223344":"Demo"}',
        }, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.token = patch.object(bridge, "BOT_TOKEN", "offline-test")
        self.token.start()
        self.addCleanup(self.token.stop)
        bridge.load_config()

    def test_requires_token(self):
        with patch.object(bridge, "BOT_TOKEN", ""):
            with self.assertRaises(ValueError):
                bridge.load_config()

    def test_admin_and_chat_required(self):
        msg = {"from": {"id": 202}, "chat": {"id": 101}, "text": "menu"}
        self.assertTrue(bridge.authorized_message(msg))
        self.assertFalse(bridge.authorized_message(dict(msg, chat={"id": 999})))
        self.assertFalse(bridge.authorized_message(dict(msg, **{"from": {"id": 999}})))
        self.assertFalse(bridge.authorized_message({"text": "menu"}))

    def test_invalid_user_map(self):
        with patch.dict(os.environ, {"IDS_ALLOWED_USERS": "[]"}):
            with self.assertRaises(ValueError):
                bridge.load_config()

    def test_invalid_broker_payloads_ignored(self):
        with patch.object(bridge, "send") as send:
            for topic, payload in [
                ("rfid/scan", b"not json"),
                ("rfid/scan", b"[]"),
                ("rfid/scan", b'{"uid": 3, "status": "OK"}'),
                ("rfid/scan", b'{"uid": "11223344", "status": "INVALID"}'),
                ("rfid/clients", b'{"clients":null}'),
                ("other/topic", b"{}"),
            ]:
                bridge.on_msg(None, None, SimpleNamespace(topic=topic, payload=payload))
            send.assert_not_called()

    def test_unknown_card_cannot_claim_success(self):
        with patch.object(bridge, "send") as send, patch.object(bridge,"history_map",{}), patch.object(bridge,"uid_count",{}), patch.object(bridge,"max_uid_count",{}), patch.object(bridge,"alert_counter",{}):
            payload = json.dumps({"uid": "99887766", "status": "OK"}).encode()
            bridge.on_msg(None, None, SimpleNamespace(topic="rfid/scan", payload=payload))
            self.assertEqual(bridge.history_map["99887766"]["alert"], 1)
            send.assert_called_once()

if __name__ == "__main__":
    unittest.main()
