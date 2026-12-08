import asyncio
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from app.web import validate_init_data


def make_init_data(token, user_id=123):
    values = {
        "auth_date": str(int(time.time())),
        "query_id": "test-query",
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def test_valid_telegram_init_data():
    token = "123:example-token"
    assert validate_init_data(make_init_data(token), token) == 123


def test_tampered_telegram_init_data_is_rejected():
    token = "123:example-token"
    data = make_init_data(token).replace("first_name", "last_name")
    assert validate_init_data(data, token) is None


def test_expired_telegram_init_data_is_rejected():
    token = "123:example-token"
    values = {
        "auth_date": str(int(time.time()) - 90000),
        "user": json.dumps({"id": 123}),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    assert validate_init_data(urlencode(values), token) is None


def test_monitor_initializes_a_source_without_notifications(monkeypatch):
    from app import monitor

    class FakeSource:
        last_successful_sources = ["feed.example/listings"]

        async def fetch(self):
            return []

    class FakeStore:
        def __init__(self):
            self.initialized = False
            self.values = {}

        def all_enabled_filters(self):
            return []

        def source_initialized(self, source):
            return self.initialized

        def mark_source_initialized(self, source):
            self.initialized = True

        def process_items(self, items):
            return set()

        def cleanup_old_data(self, days):
            return 0

        def set_monitor_value(self, key, value):
            self.values[key] = value

    class FakeBot:
        async def send_message(self, **kwargs):
            raise AssertionError("No notification should be sent during source initialization")

    class FakeApplication:
        bot = FakeBot()

    store = FakeStore()
    monkeypatch.setattr(monitor, "JsonFeedSource", FakeSource)

    async def stop_after_one_cycle(_delay):
        raise asyncio.CancelledError

    monkeypatch.setattr(monitor.asyncio, "sleep", stop_after_one_cycle)

    async def run():
        try:
            await monitor.monitor_loop(FakeApplication(), store)
        except asyncio.CancelledError:
            pass

    asyncio.run(run())
    assert store.initialized is True
    assert store.values["consecutive_errors"] == 0
