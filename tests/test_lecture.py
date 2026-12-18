"""Lecture des justificatifs, avec des PDF entièrement synthétiques créés par les tests."""
import io
import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

import app.main as m
from app import cours
from app.lecture.extracteurs import extraire, iban
from app.lecture.montants import nombre, normaliser
from app.lecture.texte import ocr_disponible
from app.model import Contribuable, Declaration, Enfant, Identification
from app.vaudtax import build_xml

IBAN_1, IBAN_2 = "CH93 0076 2011 6238 5295 7", "CH56 0483 5012 3456 7800 9"


def pdf(*pages: str) -> bytes:
    """PDF minimal : une ligne de texte Helvetica par ligne."""
    objets = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
              b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    enfants = []
    for p in pages:
        lignes = "".join(f"({x.translate({40: chr(92) + '(', 41: chr(92) + ')'})}) Tj T*\n" for x in p.strip().split("\n"))
        flux = f"BT /F1 9 Tf 12 TL 40 800 Td\n{lignes}ET".encode("cp1252")
        objets.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(flux), flux))
        objets.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
                      b"/Contents %d 0 R >>" % len(objets))
        enfants.append(b"%d 0 R" % len(objets))
    objets[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(enfants), b" ".join(enfants))
    out, pos = io.BytesIO(b""), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objets, 1):
        pos.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (i, o))
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1) + b"".join(b"%010d 00000 n \n" % x for x in pos))
    out.write(b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objets) + 1, xref))
    return out.getvalue()


SALAIRE = """Lohnausweis - Certificat de salaire
D {a} E 01.01.{a} 31.12.{a} G Repas à la cantine
8. Salaire brut total = 110 000
10. Prévoyance professionnelle Cotisations ordinaires - contributi - 6 500
2e pilier Cotisations pour le rachat - contributi - 2 000
11. Salaire net / Rente - Net income / pension = 95 000
I Ort und Datum - Lieu et date
Acme Exemple SA"""
UBS = f"""UBS Switzerland AG
Compte personnel UBS CHF
IBAN {IBAN_1}
Attestation 01.01.2025 - 31.12.2025
Solde du compte au 31.12.2025 12 500.50
Intérêts créancier 25.00"""
CARTE = """UBS Switzerland AG
Compte de carte UBS CHF
Solde du compte au 31.12.2025 en notre faveur 321.00"""
FRANCE = """CAISSE D'EPARGNE
Votre relevé de comptes NO 47 au 07/01/2026
LIV.A EN CPTE NO 11111 22222 3333 4444444 Solde au 07/01/2026 + 1 300,00
PEL NO 11111 22222 33333333333 Solde au 07/01/2026 + 10 000,00
SOLDE CREDITEUR AU 07/10/2025 + 1 000,00
31/12/2025 31/12/2025 INTERETS 2025 + 50,00
05/01/2026 05/01/2026 REMISE CHEQUE + 250,00
SOLDE CREDITEUR AU 07/01/2026 + 1 300,00"""
YUH_INT = [f"""Yuh
IBAN : {IBAN_2.replace(' ', '')} - Devise : {dev}
Décompte des intérêts du 01.01.2025 au 31.12.2025
Total {v} 0.00 0.00 0.00 {v}""" for dev, v in (("CHF", "1.20"), ("EUR", "0.00"), ("USD", "2.00"))]
YUH_EXTRAIT = f"""Yuh
IBAN : {IBAN_2}
Extrait de compte en CHF
Solde reporté au 31.12.2025 80.00 CHF
Extrait de compte en USD
Solde reporté au 31.12.2025 100.00 USD
03.02.2025 Achat 111 500.00 03.02.2025 10.00
World Exemple ETF (WRLD)
Quantité: 5.5000
ISIN: IE00BK5BQT80
04.03.2025 Vente 112 100.00 04.03.2025 10.00
World Exemple ETF (WRLD)
Quantité: 1.5000
ISIN: IE00BK5BQT80
05.03.2025 Achat 113 100.00 05.03.2025 10.00
NESTLE N (NESN)
Quantité: 1.0000
ISIN: CH0038863350
06.04.2025 Vente 114 100.00 06.04.2025 10.00
NESTLE N (NESN)
Quantité: 1.0000
ISIN: CH0038863350"""
YUH_PF = """Yuh
Performance du portefeuille au 31.12.2025
SWQ Position en SWQ 100.0 0.0100000 1.00 1.00
XBT Position en XBT 0.01000 70'000.000000 700.0 99.00"""
TROIS_A = """Attestation concernant les cotisations de prévoyance
Année 2025
123.456.789 2010 2050 7258.00
7258.00
r Total des cotisations au pilier 3a"""
TROIS_B = """Swiss Life SA
Attestation de la valeur fiscale au 31.12.2025
Police n° 111.222.333
Valeur de rachat Participation Valeur fiscale
2010 2045 100 000 14 000 500 14 500"""
MALADIE = """CSS Assurance
Personne assurée: Doe, John (Numéro client: 1)
Primes et coûts pour l'impôt fiscale 2025
Assurance de base (LAMal) 4'800.40
Total des primes facturées 4'800.40
Total des frais facturés 1'250.00"""
GARDE = """Attestation de frais de garde 2025
Frais de garde pour: Doe Jane (123)
Janvier 500.00CHF
Février 700.00CHF
Total: 1'200.00CHF"""


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "DATA", tmp_path)
    monkeypatch.setattr(cours, "telecharger", lambda a: {"EUR": "0.93", "USD": "0.80", "BTC": "70000"})
    (tmp_path / "2025/justificatifs").mkdir(parents=True)
    return tmp_path / "2025"


def depose(dossier, **docs):
    for nom, pages in docs.items():
        (dossier / "justificatifs" / f"{nom}.pdf").write_bytes(pdf(*([pages] if isinstance(pages, str) else pages)))


def analyse(declaration=None):
    texte = (declaration or Declaration(periode_fiscale=2025)).model_dump_json(exclude_computed_fields=True)
    r = TestClient(m.app).post("/analyser", data={"year": 2025, "declaration": texte}, follow_redirects=False)
    assert r.status_code == 303 and "error" not in r.headers["location"]
    return m.load_declaration(2025), json.loads((m.DATA / "2025/controle.json").read_text("utf-8"))


def test_parcours_complet(dossier):
    depose(dossier, salaire=SALAIRE.format(a=2025), ubs=UBS, carte=CARTE, france=FRANCE, yuh1=YUH_INT, yuh2=YUH_EXTRAIT,
           yuh3=YUH_PF, a3=TROIS_A, b3=TROIS_B, css=MALADIE, garde=GARDE)
    (dossier / "reprise_n1.json").write_text('{"positions_31_12": {"IE00BK5BQT80": "2"}, "comptes_connus": []}')
    base = Declaration(periode_fiscale=2025, identification=Identification(etat_civil="DIVORCE"),
                       contribuable1=Contribuable(nom="Doe", prenom="John", date_naissance="1985-06-15"),
                       enfants=[Enfant(nom="Doe", prenom="Jane", date_naissance="2018-03-10")])
    d, controle = analyse(base)

    [s] = d.salaires
    assert (s.salaire_net, s.cotisation_lpp, s.rachat_lpp, s.employeur) == (95000, 6500, 2000, "Acme Exemple SA")
    assert (d.primes.primes_maladie, d.primes.pilier_3a, d.primes.cotise_lpp) == (4800, 7258, True)
    assert d.primes.subsides is None  # non trouvé : jamais inventé
    assert (d.assurances_vie[0].valeur_rachat, d.assurances_vie[0].somme_assuree) == (14500, 100000)
    assert d.enfants[0].frais_garde == 1200
    assert d.frais_medicaux[0].montant_brut == 1250

    comptes = {(c.etablissement.split(" – ")[-1], c.devise): c for c in d.comptes}
    assert comptes["Compte personnel", "CHF"].solde_devise == Decimal("12500.50")
    assert comptes["LIV.A EN CPTE", "EUR"].solde_devise == 1050  # mouvement de janvier 2026 exclu
    assert comptes["LIV.A EN CPTE", "EUR"].interets_non_soumis_ia == Decimal("46.50")
    assert comptes["PEL", "EUR"].pays_iso2 == "FR"
    assert comptes["Yuh / Swissquote Bank SA", "USD"].solde_chf == 80
    assert len(d.comptes) == 5  # la carte de crédit est une dette, Yuh EUR est vide

    [etf] = d.fonds  # 2 au 01.01 + 5.5 − 1.5 ; Nestlé acheté puis revendu : absent
    assert (etf.isin, etf.nombre_debut, etf.nombre_fin) == ("IE00BK5BQT80", 2, 6)
    assert {c.code: c.valeur_chf for c in d.cryptos} == {"BTC": 700, "SWQ": 1}

    statuts = {(c["section"], c["statut"]) for c in controle}
    assert ("Dettes", "à vérifier") in statuts and ("Transport", "manquant") in statuts
    xml = build_xml(d).decode()
    assert xml.count("<etablissement>") == 7 and "Crypto-actif 0.01 BTC" in xml and "(USD 100.00 au cours de 0.8)" in xml

    d2, _ = analyse(d)  # relancer l'analyse ne duplique rien
    assert d2 == d


def test_mauvaise_annee_doublon_et_inconnu_sont_signales(dossier):
    depose(dossier, a=SALAIRE.format(a=2024), b=UBS, c=UBS, d="Bonjour, ceci est une lettre sans rapport avec les impots")
    d, controle = analyse()
    assert d.salaires == [] and len(d.comptes) == 1
    notes = " | ".join(c["note"] for c in controle if c["statut"] == "ignoré")
    assert "concerne 2024, pas 2025" in notes and "identique à b.pdf" in notes and "format encore inconnu" in notes


def test_saisie_manuelle_conservee(dossier):
    depose(dossier, ubs=UBS)
    d, _ = analyse()
    d.comptes[0].source, d.comptes[0].solde_devise = None, Decimal("99")
    d, _ = analyse(d)
    assert [c.solde_devise for c in d.comptes] == [99]


def test_garde_sans_enfant_connu_non_reprise(dossier):
    depose(dossier, garde=GARDE)
    d, controle = analyse()
    assert d.enfants == []
    assert any(c["section"] == "Garde" and c["statut"] == "manquant" for c in controle)


def test_cours_indisponibles_puis_saisis(dossier, monkeypatch):
    def panne(annee):
        raise TimeoutError
    monkeypatch.setattr(cours, "telecharger", panne)
    depose(dossier, yuh=YUH_EXTRAIT)
    d, controle = analyse()
    assert [c.devise for c in d.comptes] == ["CHF"]
    assert any(c["section"] == "Cours" and c["statut"] == "manquant" for c in controle)
    TestClient(m.app).post("/cours", data={"year": 2025, "code": "usd", "valeur": "0,8"})
    d, _ = analyse(d)
    assert {c.devise: c.solde_chf for c in d.comptes} == {"CHF": 80, "USD": 80}


def test_solde_illisible_nest_pas_invente():
    d = extraire("x.pdf", [UBS.replace("12 500.50", "??")], 2025)
    assert "comptes" not in d.donnees
    assert any(c.statut == "manquant" for c in d.champs)


def test_nombres_et_iban():
    assert [nombre(x) for x in ("1'234.50", "1 234,50", "12.00-")] == [Decimal("1234.50"), Decimal("1234.50"), -12]
    assert normaliser("Intérêts o.oo") == "Intérêts 0.00"
    assert iban(f"IBAN {IBAN_1.replace(' ', '')}") == IBAN_1
    assert iban("IBAN CH93 0076 2011 6238 5295 8") is None  # clé de contrôle fausse


@pytest.mark.skipif(not ocr_disponible(), reason="OCR Windows indisponible")
def test_document_scanne(dossier):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1654, 2339), "white")
    ImageDraw.Draw(im).multiline_text((120, 150), UBS, fill="black", font=ImageFont.truetype("arial.ttf", 34), spacing=24)
    im.save(dossier / "justificatifs/scan.pdf", resolution=200)
    d, controle = analyse()
    assert d.comptes[0].solde_devise == Decimal("12500.50")
    assert all(c["statut"] != "trouvé" for c in controle if c["source"] == "scan.pdf")
