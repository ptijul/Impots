"""Reprise de la déclaration de l'année précédente (.vaudtax ou .xml).

On reprend ce qui ne change pas d'une année à l'autre : identification, contribuable,
enfants (sans les montants), ainsi que les positions de titres au 31.12 N-1, qui
deviennent le nombre au 01.01 de l'année N. Aucun montant N-1 n'est recopié dans
la déclaration N.
"""
from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal
from xml.etree import ElementTree as ET

from .model import Commune, Contribuable, Enfant, Identification
from .vaudtax import NS

_N = {"v": NS}


def _xml_bytes(data: bytes) -> bytes:
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".xml")]
            if not names:
                raise ValueError("Aucun XML dans le fichier .vaudtax")
            return z.read(names[0])
    return data


def _t(el, path, default=None):
    if el is None:
        return default
    x = el.find(path, _N)
    return x.text.strip() if x is not None and x.text else default


def _b(el, path) -> bool:
    return _t(el, path, "false") == "true"


def _num(v: str) -> str:
    d = Decimal(v).normalize()
    return format(d, "f")


def lire_declaration(data: bytes) -> dict:
    root = ET.fromstring(_xml_bytes(data))
    if root.tag != f"{{{NS}}}vaudTaxData":
        raise ValueError("Ce fichier n'est pas une déclaration VaudTax")
    periode = int(_t(root, "v:fiscalPeriod"))
    out: dict = {"periode_n1": periode}

    ident = root.find("v:identification", _N)
    if ident is not None and _t(ident, "v:maritalStatus"):
        com = ident.find("v:communeFiscale", _N)
        commune = Commune()
        if com is not None and _t(com, "v:nomOfficiel"):
            commune = Commune(nom=_t(com, "v:nomOfficiel"), numero_ofs=int(_t(com, "v:numeroOfs", "0")),
                              oid=int(_t(com, "v:oid", "0")))
        out["identification"] = Identification(
            etat_civil=_t(ident, "v:maritalStatus"),
            seul_avec_enfants=_b(ident, "v:isAloneWithChildren"),
            commune=commune,
        )

    tp = root.find("v:taxpayerPersonalData1", _N)
    if tp is not None and _t(tp, "v:lastName"):
        out["contribuable1"] = Contribuable(
            civilite=int(_t(tp, "v:civility", "2")),
            nom=_t(tp, "v:lastName"),
            prenom=_t(tp, "v:firstName", ""),
            date_naissance=date.fromisoformat(_t(tp, "v:birthdate")),
            profession=_t(tp, "v:profession"),
            lieu_activite=_t(tp, "v:workingLocation"),
            situation=_t(tp, "v:workingSituations", "SALARIE"),
        )

    enfants = []
    for e in root.findall("v:enfants", _N):
        if not _t(e, "v:lastName"):
            continue
        enfants.append(Enfant(
            nom=_t(e, "v:lastName"),
            prenom=_t(e, "v:firstName", ""),
            date_naissance=date.fromisoformat(_t(e, "v:birthDate")),
            activite=_t(e, "v:activite", "ECOLIER"),
            a_charge=_b(e, "v:enfACharge"),
            menage_commun=_b(e, "v:menageCommunAvecEnfant"),
            pension_versee=_b(e, "v:enfPensionVersee"),
        ))
    out["enfants"] = enfants

    # Positions au 31.12 N-1 => nombre au 01.01 N, indexées par ISIN / n° de valeur
    positions: dict[str, str] = {}
    for a in root.findall("v:actionPartSociale", _N):
        isin = _t(a, "v:numeroValeur")
        fin = _t(a, "v:infosImpotNational/v:valeurNominaleFinale") or _t(a, ".//v:valeurNominaleFinale")
        if isin and fin:
            positions[isin] = _num(fin)
    for f in root.findall("v:fondsDePlacement", _N):
        isin = _t(f, "v:numeroValeur")
        fin = _t(f, ".//v:valeurNominaleFinale")
        if isin and fin:
            positions[isin] = _num(fin)
    out["positions_31_12"] = positions

    # Comptes connus (sans solde) : servira à repérer les relevés manquants
    out["comptes_connus"] = [
        {"etablissement": _t(c, "v:etablissement"), "iban": _t(c, "v:iban"), "devise": _t(c, "v:devise/v:label")}
        for c in root.findall("v:etatTitres", _N)
    ]
    return out
