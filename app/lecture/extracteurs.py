"""Classification des justificatifs et extraction des champs, un extracteur par type.

Règle : un champ non trouvé reste absent et est signalé ; rien n'est déduit sans note.
Chaque extracteur reçoit le texte normalisé des pages et remplit un `Document`.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .montants import MONTANT, chercher, nombre, normaliser

IBAN = r"\b([A-Z]{2}\d{2}(?: ?[0-9A-Z]{4}){4}(?: ?[0-9A-Z]{1,4})?)(?![0-9A-Z])"
ISIN = r"\b([A-Z]{2}[0-9A-Z]{9}\d)\b"


@dataclass
class Champ:
    section: str
    libelle: str
    valeur: str = ""
    statut: str = "trouvé"  # trouvé | à vérifier | manquant | ignoré
    note: str = ""


@dataclass
class Document:
    fichier: str
    type: str = "inconnu"
    annee: int | None = None
    champs: list[Champ] = field(default_factory=list)
    donnees: dict[str, list[dict]] = field(default_factory=dict)  # section -> éléments

    def trouve(self, section, libelle, valeur, note="", statut="trouvé"):
        self.champs.append(Champ(section, libelle, str(valeur), statut, note))

    def manque(self, section, libelle, note="à compléter à la main"):
        self.champs.append(Champ(section, libelle, "", "manquant", note))

    def ajoute(self, section, **valeurs):
        self.donnees.setdefault(section, []).append({k: v for k, v in valeurs.items() if v is not None})


# ---------------------------------------------------------------- classification

def classer(t: str) -> str:
    def a(*motifs):
        return all(re.search(m, t, re.I) for m in motifs)

    if a(r"pilier 3a", r"attestation", r"cotisations"):
        return "3a"
    if a(r"certificat de salaire", r"salaire net"):
        return "salaire"
    if a(r"rachat", r"valeur fiscale") or a(r"valeur de rachat", r"police"):
        return "3b"
    if a(r"frais de garde", r"attestation"):
        return "garde"
    if a(r"factur", r"\benfant", r"accueil|garde|cr[eè]che|repas"):
        return "facture_garde"
    if a(r"\b(lamal|lca|caisse.maladie|assurances? maladie)\b", r"\bprimes?\b"):
        return "maladie"
    if a(r"\byuh\b", r"performance du portefeuille"):
        return "yuh_portefeuille"
    if a(r"\byuh\b", r"d[ée]compte des int[ée]r[êe]ts"):
        return "yuh_interets"
    if a(r"\byuh\b", r"extrait de compte"):
        return "yuh_extrait"
    if a(r"caisse d.?[ée]pargne", r"relev[ée] de comptes"):
        return "banque_fr"
    if a(r"\bsolde\b", r"compte"):
        return "banque"
    if a(r"factur|note d'honoraires", r"patient|traitement|m[ée]decin|dentaire|pharmacie"):
        return "facture_medicale"
    return "inconnu"


LIBELLES = {
    "3a": "Attestation 3a", "3b": "Assurance-vie 3b", "salaire": "Certificat de salaire",
    "garde": "Attestation de garde", "facture_garde": "Facture de garde", "maladie": "Assurance maladie",
    "yuh_portefeuille": "Yuh – portefeuille", "yuh_interets": "Yuh – intérêts", "yuh_extrait": "Yuh – extrait",
    "banque": "Relevé bancaire", "banque_fr": "Relevé bancaire (France)",
    "facture_medicale": "Facture médicale", "inconnu": "Non reconnu",
}


def annee_document(genre: str, t: str) -> int | None:
    """Année fiscale à laquelle se rapporte le document."""
    motifs = {
        "salaire": [r"\bE?\s*\d\d\.\d\d\.20\d\d\s+\d\d\.\d\d\.(20\d\d)"],
        "3a": [r"ann[ée]e[^\d\n]{0,60}(20\d\d)\b"],
        "banque_fr": [r"solde cr\S* au \d\d.?\d\d.?(20\d\d)"],
        "facture_garde": [r"(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre"
                          r"|d[ée]cembre) (20\d\d)"],
        "facture_medicale": [r"\d\d\.\d\d\.(20\d\d)"],
    }.get(genre, []) + [r"31[.,]12[.,](20\d\d)", r"31/12/(20\d\d)", r"(?:fiscale|garde) (20\d\d)"]
    for m in motifs:
        if trouves := re.findall(m, t, re.I):
            # Relevé français : la période commence l'année du premier solde, même s'il finit en janvier
            return int(trouves[0] if genre == "banque_fr" else Counter(trouves).most_common(1)[0][0])
    if m := re.search(r"31\.12\.(\d\d)\b(?!\d)", t):
        return 2000 + int(m.group(1))
    return None


# ---------------------------------------------------------------- extracteurs

def _francs(v: Decimal | None) -> str:
    return "" if v is None else f"{v:,.2f}".replace(",", "'")


def salaire(d: Document, t: str) -> None:
    S = "Salaire"
    entier = r"(\d{1,3}(?:[' ]\d{3})+|\d+)(?:[.,]\d\d)?\s*$"

    def ligne(motif):
        m = re.search(motif + r"[^\n]*?[=\-+]\s*" + entier, t, re.I | re.M)
        return nombre(m.group(1)) if m else None

    periode = re.search(r"(\d\d)\.(\d\d)\.(20\d\d)\s+(\d\d)\.(\d\d)\.(20\d\d)", t)
    net = ligne(r"salaire net\b")
    lpp, rachat = ligne(r"cotisations ordinaires"), ligne(r"cotisations pour le rachat")
    m = re.search(r"et date[^\n]*\n(?:[^\n]*\n){0,3}?([^\n]*\b(?:SA|S[àa]rl|AG|GmbH|Fondation|Ville|Commune"
                  r"|[ÉE]tat de|Universit[ée]|Association|Coop[ée]rative)\b[^\n]*)", t)
    employeur = m.group(1).strip() if m else None
    if not periode or net is None:
        d.manque(S, "Période ou salaire net (ch. 11)")
        return
    j1, m1, a1, j2, m2, a2 = map(int, periode.groups())
    debut, fin = date(a1, m1, j1), date(a2, m2, j2)
    d.trouve(S, "Période", f"{debut:%d.%m.%Y} – {fin:%d.%m.%Y}")
    d.trouve(S, "Salaire net (ch. 11)", _francs(net))
    d.trouve(S, "Cotisations LPP (ch. 10.1)", _francs(lpp)) if lpp is not None else d.manque(S, "Cotisations LPP (ch. 10.1)")
    if rachat:
        d.trouve(S, "Rachat LPP (ch. 10.2)", _francs(rachat))
    if employeur:
        d.trouve(S, "Employeur", employeur, "nom lu automatiquement", "à vérifier")
    else:
        d.manque(S, "Employeur")
    d.trouve(S, "Cases F, G et ch. 5, 13.2, 13.3", "non cochées", "les cases ne sont pas lisibles de façon sûre : "
             "compare avec ton certificat", "à vérifier")
    d.ajoute("salaires", employeur=employeur or "À COMPLÉTER", date_debut=debut, date_fin=fin, salaire_net=net,
             cotisation_lpp=lpp, rachat_lpp=rachat or None)


def pilier_3a(d: Document, t: str) -> None:
    lignes = [nombre(x) for x in re.findall(rf"^\d{{3}}[.\d]*\s[^\n]*?({MONTANT})\s*$", t, re.M)]
    seul = re.search(rf"^({MONTANT})\s*\n[^\n]*total des cotisations au pilier 3a", t, re.I | re.M)
    total = nombre(seul.group(1)) if seul else chercher(r"total des cotisations au pilier 3a[^\d\n]*{M}", t)
    if total is None and lignes:
        total = sum(lignes)
    if total is None:
        d.manque("3a", "Total des cotisations")
        return
    ecart = bool(lignes) and sum(lignes) != total
    d.trouve("3a", "Cotisations versées", _francs(total),
             "la somme des lignes diffère du total" if ecart else "", "à vérifier" if ecart else "trouvé")
    d.ajoute("3a", montant=total)


def _decoupages(jetons: list[str], n: int):
    """Façons de regrouper « 12 345 678 90 » en n nombres à milliers séparés par des espaces."""
    if n == 0:
        if not jetons:
            yield []
        return
    for k in range(1, len(jetons) - n + 2):
        tete = jetons[:k]
        if all(len(x) == 3 for x in tete[1:]) and (k == 1 or tete[0] != "0"):
            for reste in _decoupages(jetons[k:], n - 1):
                yield [int("".join(tete)), *reste]


def pilier_3b(d: Document, pages: list[str]) -> None:
    for t in pages:
        police = re.search(r"police n\S* ?([\d.]+\d)", t, re.I)
        ligne = re.search(r"^((?:19|20)\d\d) (20\d\d) ([\d ']+)$", t, re.M)
        if not (police or ligne):
            continue
        # Colonnes : somme assurée, valeur de rachat, participation, valeur fiscale (= rachat + participation)
        possibles = []
        if ligne:
            possibles = [v for v in _decoupages(ligne.group(3).replace("'", "").split(), 4) if v[1] + v[2] == v[3]]
        if len(possibles) != 1 or not police:
            d.manque("3b", f"Valeur de rachat{' police ' + police.group(1) if police else ''}")
            continue
        somme, _, _, fiscale = possibles[0]
        societe = institution(t) or "À COMPLÉTER"
        d.trouve("3b", f"{societe}, police {police.group(1)}", _francs(Decimal(fiscale)),
                 "valeur fiscale = rachat + participation aux excédents")
        d.ajoute("assurances_vie", societe=societe, numero_police=police.group(1),
                 annee_conclusion=int(ligne.group(1)), somme_assuree=somme, valeur_rachat=fiscale)


def garde(d: Document, t: str) -> None:
    total = chercher(r"^total\s*:?\s*(?:CHF )?{M}", t)
    qui = re.search(r"frais de garde pour\s*:?\s*([^\n(]+)", t, re.I)
    if total is None:
        d.manque("Garde", "Total annuel")
        return
    mois = [nombre(x) for x in re.findall(
        rf"^(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)"
        rf"\s+(?:CHF )?({MONTANT})", t, re.I | re.M)]
    ecart = bool(mois) and sum(mois) != total
    d.trouve("Garde", f"Total pour {qui.group(1).strip() if qui else 'un enfant'}", _francs(total),
             "la somme des mois diffère du total" if ecart else "", "à vérifier" if ecart else "trouvé")
    d.ajoute("garde", enfant=qui.group(1).strip() if qui else "", montant=total)


def maladie(d: Document, pages: list[str]) -> None:
    texte = "\n".join(pages)
    assureur = institution(texte) or "Assurance maladie"
    primes = [chercher(r"total des primes[^\d\n]*?{M}", p) for p in pages]
    if not any(p is not None for p in primes):
        primes = [sum(map(nombre, v), Decimal(0)) if (v := re.findall(
            rf"^(?:LCA|LAMal)\b[^\n]*?total ({MONTANT})", p, re.I | re.M)) else None for p in pages]
    primes = [p for p in primes if p is not None]
    qui = re.search(r"personne assur[ée]e\s*:\s*([^\n(]+)", texte, re.I)
    nom = qui.group(1).split(", né")[0].strip(" ,") if qui else ""
    if primes:
        d.trouve("Assurance maladie", f"Primes {assureur} {nom}".strip(), _francs(sum(primes)))
        d.ajoute("primes", montant=sum(primes))
    else:
        d.manque("Assurance maladie", f"Primes {assureur}")
    if subsides := chercher(r"subsides?\s*:?\s*(?:CHF )?-?{M}", texte):
        d.trouve("Assurance maladie", "Subsides", _francs(abs(subsides)))
        d.ajoute("subsides", montant=abs(subsides))
    frais = chercher(r"total des frais (?!non)[^\d\n]*?{M}", texte)
    if frais:
        d.trouve("Frais médicaux", f"Frais à ta charge {assureur} {nom}".strip(), _francs(frais))
        d.ajoute("frais_medicaux", etabli_par=f"{assureur} – frais à charge {d.annee} {nom}".strip(),
                 date_paiement=date(d.annee, 12, 31), montant_brut=frais)
    if non_couverts := chercher(r"^[^\n]*traitement non \w+[^\d\n]*{M}", texte):
        d.trouve("Frais médicaux", f"Traitements non couverts {assureur}", _francs(non_couverts),
                 "NON repris : peut faire doublon avec les frais de l'autre caisse. Ajoute-le si ce n'est pas le cas.",
                 "à vérifier")


INSTITUTIONS = [
    (r"UBS Switzerland", "UBS Switzerland AG"), (r"Banque Migros|MIGROS BANK", "Banque Migros SA"),
    (r"Yuh|Swissquote", "Yuh / Swissquote Bank SA"), (r"Swiss ?Life", "Swiss Life"), (r"\bCSS\b", "CSS"),
    (r"Sanitas", "Sanitas"), (r"Groupe Mutuel", "Groupe Mutuel"), (r"Helsana", "Helsana"), (r"SWICA", "SWICA"),
    (r"Assura\b", "Assura"), (r"Visana", "Visana"), (r"Concordia", "Concordia"),
    (r"Banque Cantonale Vaudoise|\bBCV\b", "Banque Cantonale Vaudoise"), (r"Raiffeisen", "Banque Raiffeisen"),
    (r"PostFinance", "PostFinance SA"), (r"Credit Suisse", "Credit Suisse"), (r"Banque Cler", "Banque Cler"),
    (r"Valiant", "Valiant"), (r"Retraites Populaires", "Retraites Populaires"), (r"Vaudoise", "Vaudoise Assurances"),
    (r"\bAXA\b", "AXA"), (r"Helvetia", "Helvetia"), (r"B[âa]loise", "Bâloise"), (r"Generali", "Generali"),
    (r"Revolut", "Revolut"), (r"Caisse d.?[ÉEée]pargne", "Caisse d'Épargne"),
]


def institution(t: str) -> str | None:
    """Institution citée le plus tôt dans le document (l'en-tête précède le corps)."""
    trouves = [(m.start(), nom) for motif, nom in INSTITUTIONS if (m := re.search(motif, t, re.I))]
    return min(trouves)[1] if trouves else None


def iban(t: str) -> str | None:
    """IBAN suisse ou étranger, validé par sa clé de contrôle (écarte les erreurs d'OCR)."""
    for brut in re.findall(IBAN, t):
        s = brut.replace(" ", "")
        for n in {21 if s[:2] in ("CH", "LI") else len(s)}:
            c = s[:n]
            if len(c) >= 15 and int("".join(str(int(x, 36)) for x in c[4:] + c[:4])) % 97 == 1:
                return " ".join(c[i:i + 4] for i in range(0, len(c), 4))
    return None


def banque(d: Document, pages: list[str]) -> None:
    t = "\n".join(pages)
    a, aa = d.annee, d.annee % 100
    nom = institution(t) or "À COMPLÉTER"
    intitule = re.search(r"^.*?\b(compte (?:d'|de |personnel|priv[ée]|courant|[ée]pargne|jeunesse)[^\n/]{0,40})",
                         t, re.I | re.M)
    if intitule:
        genre = re.sub(r"\b(UBS|CHF|EUR|USD)\b|[^\w' ]", "", intitule.group(1)).strip()
        if not re.search(r"p[ée]riode|\d{3}", genre):
            nom = f"{nom} – {genre}"
    ib = iban(t)
    num = re.search(r"compte n[o°]\s*:?\s*([\d][\d\-. ]+\w*)", t, re.I) or \
        re.search(r"compte no monnaie[^\n]*\n(\d+)", t, re.I)
    devise = re.search(r"\b(CHF|EUR|USD|GBP)\b", t)
    devise = devise.group(1) if devise else "CHF"
    fin = rf"31[.,]12[.,](?:{a}|{aa:02d})"
    if dette := chercher(rf"solde[^\n]*{fin} en notre faveur {{M}}", t):
        d.trouve("Dettes", nom, _francs(dette), "solde en faveur de la banque : c'est une dette (ex. carte de crédit), "
                 "à saisir à la main dans VaudTax", "à vérifier")
        return
    solde = None
    # Sur un document scanné, le montant peut se retrouver seul à la ligne suivante
    for motif in (rf"solde (?:com|du compte)[^\n]*?{fin}[^\d\n]*(?:\n(?:CHF |EUR )?)?{{M}}[ CD]*$",
                  rf"^[^\n]*solde final[^\d\n]*(?:\n(?:CHF |EUR )?)?{{M}}[ CD]*$",
                  rf"solde[^\n]*?{fin}[^\d\n]*{{M}}[ CD]*$",            # Solde au 31.12.2025 1'234.50
                  rf"{fin}[^\n]*\bsolde[^\d\n]*{{M}}"):
        if (solde := chercher(motif, t)) is not None:
            break
    sens = re.search(rf"^solde {fin} {MONTANT} ([CD])\b", t, re.I | re.M)
    if sens and sens.group(1).upper() == "D":
        d.trouve("Dettes", nom, _francs(solde), "solde débiteur, à saisir à la main dans VaudTax", "à vérifier")
        return
    interets = None
    for motif in (r"int[ée]r[êe]ts? cr[ée](?:an|di)\w*[^\d\n]*(?:\n(?=\S+$))?{M}", r"^int[ée]r[êe]t (?!\S*%)(?:brut )?{M}",
                  r"^\d\d\.\d\d\.\d\d int[ée]r[êe]t \d\d\.\d\d\.\d\d {M}"):
        if (interets := chercher(motif, t)) is not None:
            break
    if frais := chercher(r"frais de compte d[ée]ductibles[^\d\n]*{M}", t):
        d.trouve("Frais bancaires", nom, _francs(abs(frais)), "à saisir à la main si tu les déduis "
                 "(Frais d'administration des titres)", "à vérifier")
    if solde is None:
        d.manque("Comptes", f"{nom} : solde au 31.12.{a}",
                 "solde illisible sur le document : compte NON ajouté, à saisir à la main")
        return
    if not (ib or num):
        d.manque("Comptes", f"{nom} : IBAN / n° de compte")
    sans_ia = bool(re.search(r"(sans|non soumis à l')\s*imp[ôo]t anticip", t, re.I))
    _compte(d, nom, devise, solde, interets, sans_ia, iban=ib, numero_compte=num.group(1).strip() if num else None)


def _compte(d, nom, devise, solde, interets, sans_ia, pays="CH", note="", **ids):
    interets = interets if interets and interets > 0 else None
    # Art. 5 al. 1 let. c LIA : pas d'impôt anticipé jusqu'à CHF 200 d'intérêts par compte et par an
    soumis = bool(interets) and not sans_ia and pays == "CH" and interets > 200
    d.trouve("Comptes", f"{nom} ({devise})", f"{_francs(solde)} {devise}", note, "à vérifier" if note else "trouvé")
    if interets:
        d.trouve("Comptes", f"Intérêts {nom} ({devise})", f"{_francs(interets)} {devise}",
                 "impôt anticipé supposé retenu (intérêts > 200)" if soumis else "non soumis à l'impôt anticipé" if sans_ia else
                 "traité comme non soumis à l'impôt anticipé (CHF 200 ou moins)",
                 "à vérifier" if soumis else "trouvé")
    d.ajoute("comptes", etablissement=nom, pays_iso2=pays, devise=devise, solde_devise=solde,
             interets_soumis_ia=interets if soumis else None,
             interets_non_soumis_ia=None if soumis else interets, **ids)


def banque_fr(d: Document, t: str) -> None:
    """Relevé multi-comptes français : soldes à la date du relevé, mouvements du livret."""
    a, nom = d.annee, institution(t) or "Banque française"
    comptes = re.findall(rf"^([^\n]*?)\bN[O°B'][^\d\n]{{0,3}}([\d ]{{8,}}?)\s*solde\D{{0,6}}([\d/ ]{{6,12}})?[^\d+\n]*\+?\s*({MONTANT})",
                         t, re.I | re.M)
    if not comptes:
        d.manque("Comptes", f"{nom} : soldes")
    interets = chercher(rf"int[ée]r[êe]ts?\s*(?:acquis\s*)?(?:ann[ée]e\s*)?{a}[^\d\n]*{{M}}", t)
    livret = _solde_au_31_12(t, a)
    for i, (intitule, numero, jour, montant) in enumerate(comptes):
        genre = re.sub(r"[^\w. ]", "", intitule).strip()
        solde, note = nombre(montant), ""
        if i == 0 and livret is not None:
            solde = livret
        elif (jour or "").strip() != f"31/12/{a}":
            note = (f"solde à la date du relevé ({(jour or '').strip() or 'date illisible'}), pas au 31.12.{a} : "
                    "corrige-le s'il y a eu un mouvement entre-temps")
        _compte(d, f"{nom} – {genre}"[:60], "EUR", solde, interets if i == 0 else None, True, "FR", note,
                numero_compte=re.sub(r"\s+", " ", numero).strip())
    if len(comptes) > 1:
        d.manque("Comptes", f"{nom} : intérêts {a} des comptes autres que le livret",
                 "absents de ce relevé : demande l'imprimé fiscal (IFU) à la banque")


def _solde_au_31_12(t: str, annee: int) -> Decimal | None:
    """Solde recalculé au 31.12 à partir des mouvements, seulement si tout le relevé est cohérent :
    solde de départ + mouvements = solde d'arrivée, et toutes les dates sont lisibles."""
    bornes = re.findall(rf"solde cr\S* au [^\n+]*\+?\s*({MONTANT})\s*$", t, re.I | re.M)
    if len(bornes) != 2:
        return None
    zone = re.split(r"(?im)^[^\n]*solde cr\S* au [^\n]*$", t)[1]
    total = au_31 = nombre(bornes[0])
    for ligne in filter(None, map(str.strip, zone.split("\n"))):
        if not (m := re.search(rf"([+-])\s*({MONTANT})$", ligne)):
            continue
        jour = re.match(r"\d\d/\d\d/(20\d\d)\b", ligne)
        if not jour:
            return None
        v = nombre(m.group(2)) * (1 if m.group(1) == "+" else -1)
        total += v
        if int(jour.group(1)) <= annee:
            au_31 += v
    return au_31 if total == nombre(bornes[1]) else None


def yuh_interets(d: Document, pages: list[str]) -> None:
    for t in pages:
        dev = re.search(r"devise\s*:\s*([A-Z]{3})", t, re.I)
        tot = re.search(rf"^total ((?:{MONTANT}\s*)+)", t, re.I | re.M)
        if not dev or not tot:
            continue
        v = [nombre(x) for x in re.findall(MONTANT, tot.group(1))]
        ids = dict(iban=iban(t), devise=dev.group(1))
        ia = len(v) > 3 and v[3] != 0
        if v[0] > 0:
            d.trouve("Comptes", f"Intérêts Yuh ({dev.group(1)})", f"{_francs(v[0])} {dev.group(1)}",
                     "impôt anticipé retenu" if ia else "non soumis à l'impôt anticipé")
        d.ajoute("yuh_interets", interets=v[0], ia=ia, solde=chercher(r"solde du compte[^\d\n]*{M}", t), **ids)


def yuh_extrait(d: Document, pages: list[str]) -> None:
    t = "\n".join(pages)
    ib = iban(t)
    for dev in re.findall(r"^extrait de compte en ([A-Z]{3})", t, re.I | re.M):
        solde = chercher(rf"^solde \w+ au 31\.12\.{d.annee} {{M}} {dev}", t)
        if solde is None:
            d.manque("Comptes", f"Yuh {dev} : solde au 31.12.{d.annee}")
        else:
            d.trouve("Comptes", f"Yuh ({dev})", f"{_francs(solde)} {dev}")
            d.ajoute("yuh_soldes", iban=ib, devise=dev, solde=solde)
    # Opérations : « Achat … / désignation / Quantité : x / … / ISIN : y »
    for bloc in re.split(r"(?m)^(?=\d\d\.\d\d\.20\d\d )", t):
        op = re.match(r"\d\d\.\d\d\.20\d\d (achat|vente)\b[^\n]*\n([^\n]+)\n", bloc, re.I)
        qte = re.search(r"quantit[ée]\s*:\s*([\d'.,]+)", bloc, re.I)
        if op and qte:
            q = Decimal(qte.group(1).replace("'", "").replace(",", "."))
            isin = re.search(r"ISIN\s*:\s*" + ISIN, bloc)
            sigle = re.search(r"\((\w+)\)\s*$", op.group(2))
            d.ajoute("operations", titre=op.group(2).strip(), isin=isin.group(1) if isin else None,
                     sigle=sigle.group(1) if sigle else None, quantite=q if op.group(1).lower() == "achat" else -q)
        elif op:
            d.manque("Titres", f"Quantité d'une opération sur {op.group(2).strip()}")
        elif re.match(r"\d\d\.\d\d\.20\d\d [^\n]*(dividende|distribution)", bloc, re.I):
            m = re.findall(MONTANT, bloc.split("\n")[0])
            isin = re.search(ISIN, bloc)
            d.trouve("Titres", f"Distribution {isin.group(1) if isin else ''}".strip(), m[0] if m else "",
                     "à reporter à la main sur le titre concerné", "à vérifier")


SIGLES = {"XBT": "BTC"}


def yuh_portefeuille(d: Document, t: str) -> None:
    for sigle, q, taux, valeur in re.findall(
            r"^([A-Z]{3,5}) position en \w+ ([\d'.]+) ([\d'.]+) ([\d'.]+) [\d.]+\s*$", t, re.I | re.M):
        code = SIGLES.get(sigle, sigle)
        d.ajoute("cryptos", code=code, quantite=Decimal(q.replace("'", "")),
                 valeur_releve=Decimal(valeur.replace("'", "")))
        d.trouve("Crypto", f"Quantité {code}", q)
    isins = sorted(set(re.findall(ISIN, t)))
    d.ajoute("portefeuille", isins=isins)
    for i in isins:
        d.manque("Titres", f"Quantité de {i}", "titre présent au portefeuille : quantité à reprendre du relevé")


def extraire(fichier: str, pages: list[str], annee: int) -> Document:
    pages = [normaliser(p) for p in pages]
    t = "\n".join(pages)
    d = Document(fichier, classer(t))
    d.annee = annee_document(d.type, t)
    if d.type == "inconnu":
        d.champs.append(Champ("Document", "Type non reconnu", "", "ignoré",
                              "illisible ou format encore inconnu : à traiter à la main"))
        return d
    if d.annee is None:
        d.champs.append(Champ("Document", LIBELLES[d.type], "", "ignoré", "année introuvable dans le document"))
        return d
    if d.annee != annee:
        d.champs.append(Champ("Document", LIBELLES[d.type], "", "ignoré",
                              f"concerne {d.annee}, pas {annee}"))
        return d
    {
        "3a": lambda: pilier_3a(d, t), "3b": lambda: pilier_3b(d, pages), "salaire": lambda: salaire(d, t),
        "garde": lambda: garde(d, t), "maladie": lambda: maladie(d, pages), "banque": lambda: banque(d, pages),
        "banque_fr": lambda: banque_fr(d, t), "yuh_interets": lambda: yuh_interets(d, pages),
        "yuh_extrait": lambda: yuh_extrait(d, pages), "yuh_portefeuille": lambda: yuh_portefeuille(d, t),
        "facture_garde": lambda: d.champs.append(Champ("Garde", "Facture mensuelle", "", "ignoré",
                                                       "l'attestation annuelle fait foi")),
        "facture_medicale": lambda: facture_medicale(d, t),
    }[d.type]()
    if not d.champs and not d.donnees:
        d.manque(LIBELLES[d.type], "Aucune valeur lue")
    return d


def facture_medicale(d: Document, t: str) -> None:
    total = chercher(r"(?:montant (?:total|d[ûu])|total)[^\d\n]*{M}", t)
    jour = re.search(r"(\d\d)\.(\d\d)\.(20\d\d)", t)
    if total is None or not jour:
        d.manque("Frais médicaux", "Montant ou date")
        return
    j, m, a = map(int, jour.groups())
    d.trouve("Frais médicaux", "Facture", _francs(total), "NON reprise : déjà comprise dans le décompte annuel de la "
             "caisse si tu la lui as envoyée. Sinon, ajoute-la.", "à vérifier")
