import io
import zipfile

from fastapi.testclient import TestClient

import app.main as m


def test_parcours_complet(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "DATA", tmp_path)
    c = TestClient(m.app)
    r = c.get("/?year=2025")
    assert r.status_code == 200 and "John" in r.text
    r = c.post("/upload", data={"year": 2025}, files=[("files", ("cert.pdf", b"%PDF-1.4", "application/pdf"))],
               follow_redirects=False)
    assert r.status_code == 303 and (tmp_path / "2025/justificatifs/cert.pdf").exists()
    draft = m.load_draft(2025)
    r = c.post("/generate", data={"year": 2025, "declaration": draft})
    assert r.status_code == 200 and r.headers["content-type"] == "application/vaudtax"
    assert zipfile.ZipFile(io.BytesIO(r.content)).namelist()[0].startswith("CTB_PF2025_")
    r = c.post("/generate", data={"year": 2025, "declaration": "{}"})
    assert r.status_code == 400
