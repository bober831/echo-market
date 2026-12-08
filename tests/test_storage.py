from app.storage import Store


def test_record_price_only_when_changed(tmp_path):
    store = Store(str(tmp_path / "echo.db"))
    store.initialize()
    item = {"price": 10, "currency": "TON"}
    assert store.record_price("gift:1", item) is True
    assert store.record_price("gift:1", item) is False
    assert store.record_price("gift:1", {"price": 12, "currency": "TON"}) is True


def test_source_initialization_is_persistent(tmp_path):
    store = Store(str(tmp_path / "echo.db"))
    store.initialize()
    assert store.source_initialized("feed.example") is False
    assert store.mark_source_initialized("feed.example") is True
    assert store.source_initialized("feed.example") is True
    assert store.mark_source_initialized("feed.example") is False


def test_analytics_uses_latest_price_per_item(tmp_path):
    store = Store(str(tmp_path / "echo.db"))
    store.initialize()
    store.record_price("gift:1", {"price": 10, "currency": "TON"})
    store.record_price("gift:1", {"price": 20, "currency": "TON"})
    total, priced, rows = store.analytics()
    assert total == 0
    assert priced == 1
    assert rows[0][2:] == (20.0, 20.0, 20.0)
