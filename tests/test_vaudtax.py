"""Le générateur doit reproduire l'exemple fictif sauvegardé par VaudTax."""
import io
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from app.model import Declaration
from app.vaudtax import NS, build_vaudtax

ROOT = Path(__file__).resolve().parent.parent
# Sections recalculées par VaudTax ou purement d'affichage : ignorées dans la comparaison.
IGNORED = {"piecesJustificativesObligatoires", "piecesJustificativesFacultatives", "userProfil"}
# Champ calculé par VaudTax lui-même (forfait autres frais professionnels).
IGNORED_LEAVES = {"autresFraisFraisForfaitaires", "isAutresFraisAffiches"}


def _flatten(el, prefix=""):
    out = []
    for child in el:
        tag = child.tag.replace("{%s}" % NS, "")
        if tag in IGNORED or tag in IGNORED_LEAVES:
            continue
        path = f"{prefix}/{tag}"
        if len(child):
            out.extend(_flatten(child, path))
        else:
            out.append((path, (child.text or "").strip()))
    return out


def test_regenere_exemple_fictif():
    d = Declaration.model_validate(json.loads((ROOT / "samples/john_doe.json").read_text("utf-8")))
    name, data = build_vaudtax(d)
    assert name.endswith(".vaudtax")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        [xml_name] = z.namelist()
        generated = ET.fromstring(z.read(xml_name))
    reference = ET.parse(ROOT / "samples/exemple_fictif_PF2025.xml").getroot()
    assert generated.tag == reference.tag
    assert sorted(_flatten(generated)) == sorted(_flatten(reference))


def test_compte_eur_converti_en_chf():
    from app.model import CompteBancaire
    c = CompteBancaire(etablissement="X", devise="EUR", solde_devise=5000, cours="0.93")
    assert c.solde_chf == 4650
