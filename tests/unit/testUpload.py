from fastapi.testclient import TestClient

from deepio.api import app as api


class FakeSettings:
    def __init__(self, raw):
        self.raw = raw

    def path(self, key):
        return self.raw


def makeClient(monkeypatch, tmp_path, maxBytes):
    monkeypatch.setattr(api, "loadSettings", lambda: FakeSettings(tmp_path))
    monkeypatch.setattr(api, "MAX_BYTES", maxBytes)
    monkeypatch.setattr(api, "CHUNK_BYTES", 4)
    monkeypatch.setattr(api, "_runIngest", lambda jobId, paths: None)
    return TestClient(api.app)


def testLimitIs200Mb():
    assert api.MAX_MB == 200 and api.MAX_BYTES == 200 * 1024 * 1024


def testUploadWithinLimitIsSavedWhole(monkeypatch, tmp_path):
    client = makeClient(monkeypatch, tmp_path, 20)
    r = client.post("/api/documents", files=[("files", ("a.txt", b"0123456789", "text/plain"))])
    body = r.json()
    assert r.status_code == 200 and body["files"] == ["a.txt"] and not body["rejected"]
    assert (tmp_path / "a.txt").read_bytes() == b"0123456789"
    assert not list(tmp_path.glob(".*.part"))


def testUploadOverLimitIsRejectedAndKeepsOldFile(monkeypatch, tmp_path):
    (tmp_path / "b.txt").write_bytes(b"old")
    client = makeClient(monkeypatch, tmp_path, 8)
    r = client.post("/api/documents", files=[("files", ("b.txt", b"0123456789", "text/plain"))])
    body = r.json()
    assert body["files"] == [] and body["rejected"][0]["reason"] == "Tệp lớn hơn 200 MB"
    assert (tmp_path / "b.txt").read_bytes() == b"old"
    assert not list(tmp_path.glob(".*.part"))
