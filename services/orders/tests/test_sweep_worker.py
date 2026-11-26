import time

from app import sweep_worker


def test_heartbeat_health(tmp_path, monkeypatch):
    hb = tmp_path / "hb"
    monkeypatch.setattr(sweep_worker, "HEARTBEAT", hb)
    assert sweep_worker.healthy() is False
    sweep_worker._beat()
    assert sweep_worker.healthy() is True
    hb.write_text(str(int(time.time()) - 600))
    assert sweep_worker.healthy(max_age=90) is False


def test_sweep_once_swallows_errors(monkeypatch):
    import app.quote_inventory as qi

    def boom(db):
        raise RuntimeError("x")

    monkeypatch.setattr(qi, "sweep_expired_holds", boom)
    assert sweep_worker.sweep_once() == -1
