"""Analyse de tous les justificatifs et report dans la déclaration.

Les éléments lus portent leur fichier `source` et sont recalculés à chaque analyse.
Les éléments sans `source` (saisie manuelle, reprise N-1) ne sont jamais modifiés.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .. import cours as cours_afc
from ..model import (ActiviteSalariee, AssuranceVie, CompteBancaire, CryptoActif, Declaration,
                     FondsPlacement, FraisMedical, PrimesAssurances)
from .extracteurs import LIBELLES, Champ, Document, _francs, extraire
from .texte import lire_pages

ATTENDUS = {"salaire": "Certificat de salaire", "maladie": "Attestation d'assurance maladie",
            "3a": "Attestation 3a", "garde": "Attestation de garde"}


def _entier(v) -> Decimal:
    return Decimal(v).quantize(Decimal(1), ROUND_HALF_UP)


def _mots(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return set(re.findall(r"[a-z]{2,}", s))


def _meilleure(essais: list[Document]) -> Document:
    """Garde la lecture la plus complète et signale les montants lus différemment selon la résolution."""
    def score(d: Document):
        return (d.type == "inconnu", any(c.section == "Document" for c in d.champs),
                sum(c.statut == "manquant" for c in d.champs), sum(c.statut == "à vérifier" for c in d.champs))

    choix = min(essais, key=score)
    for c in choix.champs:
        # même note = même façon d'obtenir la valeur ; sinon la différence est normale
        autres = {x.valeur for e in essais for x in e.champs if x.valeur
                  and (x.section, x.libelle, x.note) == (c.section, c.libelle, c.note)} - {c.valeur}
        if c.valeur and autres:
            c.statut = "à vérifier"
            c.note = "; ".join(filter(None, [c.note, "LECTURE INCERTAINE, autre lecture : " + ", ".join(sorted(autres))]))
    return choix


def lire_documents(racine: Path, annee: int) -> list[Document]:
    docs, vus = [], {}
    for p in sorted(x for x in racine.rglob("*") if x.is_file()):
        nom = p.relative_to(racine).as_posix()
        empreinte = hashlib.sha256(p.read_bytes()).hexdigest()
        if empreinte in vus:
            docs.append(Document(nom, "doublon", annee, [Champ("Document", "Fichier en double", "", "ignoré",
                                                               f"identique à {vus[empreinte]}")]))
            continue
        vus[empreinte] = nom
        if p.suffix.lower() != ".pdf":
            docs.append(Document(nom, champs=[Champ("Document", f"Format {p.suffix or 'inconnu'}", "", "ignoré",
                                                    "seuls les PDF sont lus pour l'instant")]))
            continue
        try:
            lectures, ocr = lire_pages(p)
            d = _meilleure([extraire(nom, pages, annee) for pages in lectures])
        except Exception as e:  # un fichier défectueux ne doit pas bloquer les autres
            docs.append(Document(nom, champs=[Champ("Document", "Lecture impossible", "", "ignoré",
                                                    type(e).__name__)]))
            continue
        if ocr:
            for c in d.champs:
                if c.statut == "trouvé":
                    c.statut = "à vérifier"
                    c.note = "; ".join(filter(None, [c.note, "lu par reconnaissance de texte (document scanné)"]))
        docs.append(d)
    return docs


def analyser(dossier: Path, decl: Declaration) -> tuple[Declaration, list[dict]]:
    """`dossier` = data/<année>. Retourne la déclaration complétée et le tableau de contrôle."""
    annee = decl.periode_fiscale
    docs = lire_documents(dossier / "justificatifs", annee)
    n1 = dossier / "reprise_n1.json"
    reprise = json.loads(n1.read_text("utf-8")) if n1.exists() else {}
    d = decl.model_copy(deep=True)
    generaux = Document("", "general", annee)

    # On retire ce qui venait de l'analyse précédente
    for liste in ("salaires", "assurances_vie", "comptes", "actions", "fonds", "cryptos", "frais_medicaux"):
        setattr(d, liste, [x for x in getattr(d, liste) if not x.source])
    for e in d.enfants:
        if e.source:
            e.frais_garde = e.source = None
    if d.primes and d.primes.source:
        d.primes = None

    def elements(section):
        return [(doc, x) for doc in docs for x in doc.donnees.get(section, [])]

    cles_vues: dict[str, str] = {}

    def nouveau(cle: str, doc: Document, libelle: str) -> bool:
        if cle in cles_vues:
            doc.champs.append(Champ("Document", libelle, "", "ignoré", f"déjà lu dans {cles_vues[cle]}"))
            return False
        cles_vues[cle] = doc.fichier
        return True

    # Salaire
    for doc, x in elements("salaires"):
        for k in ("salaire_net", "cotisation_lpp", "rachat_lpp"):
            if x.get(k) is not None:
                x[k] = _entier(x[k])
        if nouveau(f"salaire {x['employeur']} {x['date_debut']} {x['salaire_net']}", doc, "Certificat"):
            d.salaires.append(ActiviteSalariee(source=doc.fichier, **x))

    # Primes et 3a
    p = {s: elements(s) for s in ("primes", "subsides", "3a")}
    if any(p.values()):
        if d.primes:
            generaux.trouve("Assurance maladie", "Primes et 3a", "", "saisie manuelle conservée", "à vérifier")
        else:
            def total(s):
                return _entier(sum(x["montant"] for _, x in p[s])) if p[s] else None
            d.primes = PrimesAssurances(
                source=", ".join(dict.fromkeys(doc.fichier for v in p.values() for doc, _ in v)),
                primes_maladie=total("primes"), subsides=total("subsides"), pilier_3a=total("3a"),
                cotise_lpp=True if any(s.cotisation_lpp for s in d.salaires) else None)
            if p["primes"]:
                generaux.trouve("Assurance maladie", "Total des primes repris", _francs(total("primes")),
                                f"somme de {len(p['primes'])} attestation(s)")
            if not p["subsides"]:
                generaux.manque("Assurance maladie", "Subsides", "aucun subside lu : à saisir si tu en reçois")
            if d.primes.cotise_lpp is None:
                generaux.manque("3a", "Affiliation LPP", "à confirmer dans VaudTax : le plafond 3a en dépend")

    # 3b
    for doc, x in elements("assurances_vie"):
        if nouveau("3b " + x["numero_police"], doc, f"Police {x['numero_police']}"):
            d.assurances_vie.append(AssuranceVie(source=doc.fichier, **x))

    # Garde
    for doc, x in elements("garde"):
        corr = [e for e in d.enfants if _mots(e.prenom) & _mots(x["enfant"])]
        enfant = corr[0] if len(corr) == 1 else d.enfants[0] if len(d.enfants) == 1 and not x["enfant"] else None
        if enfant is None:
            generaux.manque("Garde", "Enfant concerné", "montant lu mais NON repris : importe ta déclaration "
                            f"{annee - 1} (étape 1) ou ajoute l'enfant, puis relance l'analyse")
        elif enfant.frais_garde is not None and not enfant.source:
            generaux.trouve("Garde", enfant.prenom, "", "saisie manuelle conservée", "à vérifier")
        else:
            enfant.frais_garde = _entier((enfant.frais_garde or 0) + x["montant"])
            enfant.source = ", ".join(filter(None, [enfant.source, doc.fichier]))

    # Frais médicaux
    for doc, x in elements("frais_medicaux"):
        x["montant_brut"] = _entier(x["montant_brut"])
        d.frais_medicaux.append(FraisMedical(source=doc.fichier, **x))

    _comptes(d, dossier, annee, docs, elements, nouveau, generaux, reprise)
    _titres(d, annee, elements, generaux, reprise)

    # Ce qui manque
    if not d.contribuable1 or not d.identification:
        generaux.manque("Identité", "Données personnelles, état civil, commune",
                        f"importe ta déclaration {annee - 1} (étape 1) ou remplis ces pages dans VaudTax")
    lus = {doc.type for doc in docs if doc.donnees}
    for genre, libelle in ATTENDUS.items():
        if genre not in lus:
            generaux.manque("Document", f"{libelle} {annee}", "aucun document exploitable de cette année")
    if not d.transports:
        generaux.manque("Transport", "Frais de déplacement", "aucun justificatif possible : à saisir (trajet, jours, moyen)")

    controle = [asdict(c) | {"source": doc.fichier, "type": LIBELLES.get(doc.type, "")}
                for doc in [*docs, generaux] for c in doc.champs]
    ordre = {"manquant": 0, "à vérifier": 1, "trouvé": 2, "ignoré": 3}
    return d, sorted(controle, key=lambda c: (ordre[c["statut"]], c["section"]))


def _comptes(d, dossier, annee, docs, elements, nouveau, generaux, reprise) -> None:
    lus: list[tuple[Document, dict]] = list(elements("comptes"))

    # Yuh : solde dans l'extrait, intérêts dans le décompte ; on les réunit par monnaie
    yuh: dict[tuple, dict] = {}
    for doc, x in elements("yuh_soldes"):
        yuh[(x.get("iban"), x["devise"])] = {"doc": doc, "solde": x["solde"], "interets": None, "ia": False}
    for doc, x in elements("yuh_interets"):
        c = yuh.setdefault((x.get("iban"), x["devise"]), {"doc": doc, "solde": None, "interets": None, "ia": False})
        c["interets"], c["ia"] = x["interets"] or None, x["ia"]
        if c["solde"] is None:
            c["solde"] = x.get("solde")
    for (ib, dev), c in yuh.items():
        if c["solde"] is None:
            if c["interets"]:
                generaux.manque("Comptes", f"Yuh {dev} : solde au 31.12.{annee}", "intérêts lus mais pas le solde")
            else:
                generaux.trouve("Comptes", f"Yuh {dev}", "", "ni solde ni intérêts dans les documents : non repris",
                                "ignoré")
            continue
        lus.append((c["doc"], {"etablissement": "Yuh / Swissquote Bank SA", "iban": ib, "devise": dev,
                               "solde_devise": c["solde"],
                               "interets_soumis_ia": c["interets"] if c["ia"] else None,
                               "interets_non_soumis_ia": None if c["ia"] else c["interets"]}))

    cryptos = elements("cryptos")
    etrangeres = any(x["devise"] != "CHF" for _, x in lus)
    taux, erreur = cours_afc.charger(dossier, annee) if etrangeres or cryptos else ({}, None)
    if erreur:
        generaux.manque("Cours", f"Cours AFC au 31.12.{annee}", erreur)

    manuels = {re.sub(r"\W", "", v) for c in d.comptes for v in (c.iban, c.numero_compte) if v}
    retenus: dict[str, CompteBancaire] = {}
    for doc, x in lus:
        ident = re.sub(r"\W", "", x.get("iban") or x.get("numero_compte") or x["etablissement"])
        libelle = f"{x['etablissement']} ({x['devise']})"
        if ident in manuels:
            generaux.trouve("Comptes", libelle, "", "saisie manuelle conservée", "à vérifier")
            continue
        deja = retenus.get(ident + x["devise"])
        if deja:
            if deja.solde_devise != x["solde_devise"]:
                generaux.trouve("Comptes", libelle, "", f"soldes différents entre {deja.source} et {doc.fichier}",
                                "à vérifier")
            for k in ("interets_soumis_ia", "interets_non_soumis_ia"):
                if getattr(deja, k) is None:
                    setattr(deja, k, x.get(k))
            nouveau("compte " + ident + x["devise"], doc, f"Compte {libelle}")
            continue
        if x["devise"] != "CHF":
            if x["devise"] not in taux:
                generaux.manque("Cours", f"{x['devise']} au 31.12.{annee}",
                                f"compte {x['etablissement']} NON ajouté : saisis le cours puis relance l'analyse")
                continue
            x["cours"] = taux[x["devise"]]
            for k in ("interets_soumis_ia", "interets_non_soumis_ia"):
                if x.get(k):
                    x[k] = (x[k] * x["cours"]).quantize(Decimal("0.01"))
        nouveau("compte " + ident + x["devise"], doc, libelle)
        c = retenus[ident + x["devise"]] = CompteBancaire(source=doc.fichier, **x)
        d.comptes.append(c)
    for dev in sorted({c.devise for c in d.comptes if c.devise != "CHF"} & taux.keys()):
        generaux.trouve("Cours", f"{dev} au 31.12.{annee}", taux[dev], "cours officiel AFC (ou ta saisie)")

    for doc, x in cryptos:
        if not nouveau(f"crypto {x['code']}", doc, f"Crypto {x['code']}"):
            continue
        if x["code"] in taux:
            valeur, note, statut = x["quantite"] * taux[x["code"]], "quantité × cours AFC", "trouvé"
        else:
            valeur, note, statut = x["valeur_releve"], "pas de cours AFC : valeur du relevé reprise", "à vérifier"
        valeur = valeur.quantize(Decimal("0.01"))
        generaux.trouve("Crypto", f"Valeur {x['code']} au 31.12.{annee}", _francs(valeur), note, statut)
        d.cryptos.append(CryptoActif(source=doc.fichier, code=x["code"], depositaire="(Yuh / Swissquote)",
                                     quantite=x["quantite"], valeur_chf=valeur))

    connus = {re.sub(r"\W", "", v) for c in d.comptes for v in (c.iban, c.numero_compte) if v}
    for c in reprise.get("comptes_connus", []):
        if c.get("iban") and re.sub(r"\W", "", c["iban"]) not in connus:
            generaux.manque("Comptes", f"{c.get('etablissement') or 'Compte'} (déclaré en {annee - 1})",
                            "aucun relevé lu : dépose-le, ou ignore si le compte est fermé")


def _titres(d, annee, elements, generaux, reprise) -> None:
    """ETF : nombre au 01.01 (déclaration N-1) + achats − ventes = nombre au 31.12."""
    debut = {k: Decimal(v) for k, v in reprise.get("positions_31_12", {}).items()}
    mouvements: dict[str, dict] = {}
    for doc, x in elements("operations"):
        if not x.get("isin"):
            continue  # crypto : la quantité vient du portefeuille
        m = mouvements.setdefault(x["isin"], {"titre": x["titre"], "net": Decimal(0), "doc": doc})
        m["net"] += x["quantite"]
    en_portefeuille = {i for _, x in elements("portefeuille") for i in x["isins"]}
    manuels = {t.isin for t in [*d.fonds, *d.actions]}
    for isin, m in mouvements.items():
        fin = debut.get(isin, Decimal(0)) + m["net"]
        if isin in manuels:
            generaux.trouve("Titres", m["titre"], "", "saisie manuelle conservée", "à vérifier")
        elif fin == 0:
            generaux.trouve("Titres", m["titre"], "0 au 31.12",
                            f"acheté et revendu en {annee} : rien à déclarer dans la fortune", "trouvé")
        elif fin < 0:
            generaux.manque("Titres", f"{m['titre']} ({isin})", "ventes supérieures aux achats lus : il manque un "
                            "extrait ou la déclaration précédente")
        else:
            generaux.trouve("Titres", f"{m['titre']} ({isin})", f"{fin.normalize():f} au 31.12",
                            "calculé : 01.01 + achats − ventes ; distributions à vérifier", "à vérifier")
            d.fonds.append(FondsPlacement(
                source=m["doc"].fichier, designation=m["titre"], isin=isin, pays_iso2=isin[:2],
                compte_depot="Yuh / Swissquote", nombre_debut=debut.get(isin, Decimal(0)), nombre_fin=fin))
    for isin, nombre in debut.items():
        if isin not in mouvements and isin not in manuels and nombre and isin not in en_portefeuille:
            generaux.manque("Titres", isin, f"déclaré au 31.12.{annee - 1} mais absent des documents {annee}")
