import os
from conftest import make_item, FakeSession
from mio import cli
from mio.http import ApifyHTTP


def test_cli_end_to_end(env, monkeypatch, tmp_path):
    items = [make_item(i, users30=500) for i in range(25)]
    sess = FakeSession(items)
    monkeypatch.setattr(cli, "ApifyHTTP", lambda cfg: ApifyHTTP(cfg, session=sess, sleep=lambda s: None))
    monkeypatch.setattr("mio.config.ROOT", tmp_path)
    for m in ("mio.reports", "mio.audit"):
        monkeypatch.setattr(f"{m}.ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda p=None: env)
    assert cli.main(["baseline"]) == 0
    assert cli.main(["daily"]) == 0
    assert cli.main(["weekly"]) == 0
    assert cli.main(["audit"]) == 0
    assert cli.main(["monthly"]) == 0
    assert list((tmp_path / "reports" / "weekly").glob("*.md"))
    assert list((tmp_path / "reports" / "daily").glob("*.md"))
    assert (tmp_path / "audit" / "manual_verification_sample.csv").exists()
