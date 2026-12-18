import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

import app.main as m

ROOT = Path(__file__).resolve().parent.parent


def client(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "DATA", tmp_path)
    return TestClient(m.app)


def test_aucune_donnee_fictive_par_defaut(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    r = c.get("/?year=2025")
    assert r.status_code == 200
    assert "Doe" not in r.text and "Acme" not in r.text and "Banque Exemple" not in r.text
    d = json.loads(m.load_draft(2025))
    assert d == {"periode_fiscale": 2025, "reference": "", "enfants": [], "salaires": [], "transports": [],
                 "assurances_vie": [], "comptes": [], "actions": [], "fonds": [], "cryptos": [], "frais_medicaux": []}


def test_ancien_brouillon_exemple_ignore(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    m.draft_path(2025).write_text((ROOT / "samples/john_doe.json").read_text("utf-8"), "utf-8")
    assert "Doe" not in c.get("/?year=2025").text


def test_depot_dossiers_et_nombreux_fichiers(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    files = [("files", (f"r{i}.pdf", b"%PDF", "application/pdf")) for i in range(60)]
    paths = [("paths", f"Banques/UBS/r{i}.pdf") for i in range(60)]
    r = c.post("/upload", data={"year": "2025", "paths": [p for _, p in paths]}, files=files)
    assert r.status_code == 200 and len(r.json()["saved"]) == 60
    assert (tmp_path / "2025/justificatifs/Banques/UBS/r59.pdf").exists()
    assert len(m.list_files(2025)) == 60
    # chemins malveillants neutralisés
    r = c.post("/upload", data={"year": "2025", "paths": ["../../evil.pdf"]}, files=[("files", ("x.pdf", b"x"))])
    assert r.json()["saved"] == ["evil.pdf"]


def test_reprise_n1(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    vt = (ROOT / "samples/exemple_fictif_PF2025.vaudtax").read_bytes()
    r = c.post("/import-n1", data={"year": 2026}, files={"fichier": ("n1.vaudtax", vt)}, follow_redirects=False)
    assert r.status_code == 303 and "error" not in r.headers["location"]
    d = json.loads(m.load_draft(2026))
    assert d["periode_fiscale"] == 2026
    assert d["contribuable1"]["prenom"] == "John" and d["identification"]["etat_civil"] == "DIVORCE"
    assert d["enfants"][0]["prenom"] == "Jane" and "frais_garde" not in d["enfants"][0]
    assert d["comptes"] == [] and d["salaires"] == []  # aucun montant N-1 recopié
    reprise = json.loads((tmp_path / "2026/reprise_n1.json").read_text("utf-8"))
    assert reprise["positions_31_12"] == {"IE00BK5BQT80": "35", "CH0038863350": "20"}


def test_generation_declaration_vide_et_erreur(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    r = c.post("/generate", data={"year": 2025, "declaration": m.load_draft(2025)})
    assert r.status_code == 200 and r.headers["content-type"] == "application/vaudtax"
    assert zipfile.ZipFile(io.BytesIO(r.content)).namelist()[0].startswith("CTB_PF2025_")
    assert c.post("/generate", data={"year": 2025, "declaration": "{}"}).status_code == 400
