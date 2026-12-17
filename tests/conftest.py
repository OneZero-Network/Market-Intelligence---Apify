import copy
import pytest
from mio import config as C


def make_item(i, users30=100, **kw):
    it = {"id": f"A{i:04d}", "name": f"tool-{i}", "username": "dev", "title": f"Widget Tool {i}",
          "description": "does things", "categories": ["AUTOMATION"],
          "stats": {"totalUsers": 1000 + i, "totalUsers7Days": 30, "totalUsers30Days": users30,
                    "totalUsers90Days": 200, "totalRuns": 5000, "publicActorRunStats30Days":
                    {"TOTAL": 400, "SUCCEEDED": 300, "FAILED": 90, "TIMED-OUT": 5, "ABORTED": 5}},
          "currentPricingInfo": {"pricingModel": "PRICE_PER_DATASET_ITEM", "pricePerUnitUsd": 0.002, "unitName": "result"}}
    it.update(kw)
    return it


class FakeResp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._b, self.headers = status, body, headers or {}
        self.content = b"x" * 10

    def json(self):
        if self._b is None:
            raise ValueError("bad")
        return self._b


class FakeSession:
    """Serves /store pages from `items`; scripted failures via `fail` {call_no: FakeResp|Exception}."""
    def __init__(self, items, fail=None, total=None):
        self.items, self.fail, self.headers, self.calls = items, fail or {}, {}, []
        self.total = len(items) if total is None else total

    def get(self, url, params=None, timeout=None):
        n = len(self.calls)
        self.calls.append((url, dict(params or {})))
        f = self.fail.get(n)
        if isinstance(f, Exception):
            raise f
        if f is not None:
            return f
        if url.endswith("/store"):
            o, l = params["offset"], params["limit"]
            return FakeResp(200, {"data": {"total": self.total, "count": len(self.items[o:o + l]), "offset": o,
                                           "limit": l, "items": copy.deepcopy(self.items[o:o + l])}})
        if "/builds/default" in url:
            return FakeResp(200, {"data": {"inputSchema": '{"properties":{"q":{"type":"string"}}}'}})
        if "/acts/" in url:
            aid = url.rsplit("/", 1)[-1]
            return FakeResp(200, {"data": {"id": aid, "isPublic": True, "modifiedAt": "2024-01-01T00:00:00Z",
                                           "versions": [{"versionNumber": "0.1"}]}})
        return FakeResp(404, None)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MIO_DATA_DIR", str(tmp_path / "data"))
    cfg = C.load_config()
    cfg["data_origin"] = "fixture"
    cfg["api"]["page_size"] = 10
    cfg["api"]["min_interval_seconds"] = 0
    cfg["collection"]["extra_sorts"] = []
    return cfg
