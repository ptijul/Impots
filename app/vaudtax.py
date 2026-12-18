"""Génération d'un fichier .vaudtax (ZIP contenant un XML) à partir d'une Declaration."""
from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal
from xml.etree import ElementTree as ET

from .model import DEVISES, Declaration

NS = "http://www.vd.ch/fiscalite/vaudtax"

# Noms de pays tels qu'affichés par VaudTax (shortNameFr). Compléter au besoin.
PAYS = {
    "CH": "Suisse",
    "IE": "Irlande",
    "FR": "France",
    "DE": "Allemagne",
    "LU": "Luxembourg",
    "NL": "Pays-Bas",
    "GB": "Royaume-Uni",
    "US": "Etats-Unis",
}

_GUIDED_NAV = (
    "identification mandataire ctb1 ctb2 enfants personnesACharge activitesSalariees fraisTransport "
    "fraisRepas fraisResidence fraisProfessionnels fraisInterruption activitesIndependantes autresRevenus "
    "perteGain rentes questionsRentes pensions assurances etatTitres actions obligations fonds releves "
    "creances participations gain excedents fraisAdministration numeraire successions autos assurancesVie "
    "objetsImmobiliers autreFortune immeubles droitsHabitation interetsDettes fraisFormation rentesDurables "
    "pensionsAlimentaires deductionLogement fraisMedicaux fraisHandicap dons prestations versements "
    "revenuNoir revenuAutreEtat donationsAvancesHoiries infosComplementaires acomptes"
).split()


def _fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return format(v, "f")
    return str(v)


def _dec(v: Decimal, places: int) -> str:
    return format(Decimal(v).quantize(Decimal(1).scaleb(-places)), "f")


class _B:
    """Petit constructeur d'arbre XML qui ignore les valeurs None."""

    def __init__(self, parent: ET.Element):
        self.el = parent

    def add(self, tag: str, value=None, **_):
        if value is None:
            return None
        e = ET.SubElement(self.el, tag)
        e.text = _fmt(value)
        return e

    def sub(self, tag: str) -> "_B":
        return _B(ET.SubElement(self.el, tag))

    def pays(self, tag: str, iso2: str):
        p = self.sub(tag)
        p.add("iso2Id", iso2)
        p.add("shortNameFr", PAYS.get(iso2, iso2))

    def empty(self, tag: str):
        self.sub(tag).add("isInitialized", False)


def build_xml(d: Declaration) -> bytes:
    ET.register_namespace("", NS)
    root = ET.Element("vaudTaxData", xmlns=NS)
    r = _B(root)
    r.add("fiscalPeriod", d.periode_fiscale)
    r.add("lastGesdemReference", d.reference or None)

    # Identification
    i = r.sub("identification")
    if d.identification:
        i.add("isInitialized", True)
        i.add("maritalStatus", d.identification.etat_civil)
        i.add("isAloneWithChildren", d.identification.seul_avec_enfants)
    else:
        i.add("isInitialized", False)
    i.sub("address").pays("country", "CH")
    if d.identification:
        c = i.sub("communeFiscale")
        c.add("nomOfficiel", d.identification.commune.nom)
        c.add("numeroOfs", d.identification.commune.numero_ofs)
        c.add("sigleCanton", "VD")
        c.add("estUneCommuneFaitiere", False)
        c.add("estUneFraction", False)
        c.add("oid", d.identification.commune.oid)

    rep = r.sub("representative")
    rep.add("isInitialized", False)
    rep.add("hasRepresentative", False)
    rep.sub("address")

    t = d.contribuable1
    p1 = r.sub("taxpayerPersonalData1")
    if t:
        p1.add("isInitialized", True)
        p1.add("civility", t.civilite)
        p1.add("lastName", t.nom)
        p1.add("birthdate", t.date_naissance)
        p1.add("profession", t.profession)
        p1.add("workingLocation", t.lieu_activite)
        p1.add("firstName", t.prenom)
        p1.add("workingSituations", t.situation)
    else:
        p1.add("isInitialized", False)
        p1.add("civility", 2)
    r.empty("taxpayerPersonalData2")
    r.empty("autoMoto")

    # Primes d'assurance, 3a
    pr = r.sub("primesEtCotisationsAssurance")
    if d.primes:
        pr.add("isInitialized", True)
        pr.add("montantPrimesBrutes", d.primes.primes_maladie)
        pr.add("montantSubsides", d.primes.subsides)
        pr.add("formesReconnuesPrevoyanceIndividuelleContribuable1", d.primes.pilier_3a)
        pr.add("hasVerseCotisationsPrevoyanceProfessionnelleContribuable1", d.primes.cotise_lpp)
        pr.add("hasVerseCotisationsPrevoyanceProfessionnelleContribuable2", False)
    else:
        pr.add("isInitialized", False)
    r.empty("fraisResidence")

    af = r.sub("autresFraisEtFraisActiviteSalarialeAccessoire")
    af.add("isInitialized", False)
    for n in ("contribuable1", "contribuable2"):
        x = af.sub(n)
        x.add("autresFraisDeductionType", "FORFAIT")
        x.add("activiteAccessoireIsForfait", True)

    for k, s in enumerate(d.salaires, 1):
        e = r.sub("activiteSalarieeRevenus")
        e.add("employeur", s.employeur)
        e.add("type", s.type)
        e.add("tauxActivite", s.taux_activite)
        e.add("dateDebut", s.date_debut)
        e.add("dateFin", s.date_fin)
        e.add("salaireNet", s.salaire_net)
        e.add("cotisationOrdinaire", s.cotisation_lpp)
        e.add("rachatAssurance", s.rachat_lpp)
        e.add("transportGratuit", s.transport_gratuit)
        e.add("contributionFraisRepas", s.contribution_repas)
        e.add("fraisForfaitaire", s.frais_forfaitaires)
        e.add("contributionPerfectionnement", s.contribution_perfectionnement)
        e.add("droitParticipation", s.droits_participation)
        e.add("trackingIndex", k)
        e.add("isContribuable1", True)

    for k, f in enumerate(d.transports, 1):
        e = r.sub("fraisTransport")
        e.add("noLigne", k)
        e.add("moyenTransport", f.moyen.value)
        e.add("domicile", f.domicile)
        e.add("lieuTravail", f.lieu_travail)
        e.add("dateDebut", f.date_debut)
        e.add("dateFin", f.date_fin)
        e.add("nbJours", f.nb_jours)
        e.add("nbKilometres", f.km_simple_course)
        e.add("isForfait", True)
        e.add("justification", f.justification)
        e.add("trackingIndex", k)
        e.add("isContribuable1", True)

    r.empty("objetsMobiliers")
    fa = r.sub("fraisAdministrationTitres")
    fa.add("isInitialized", False)
    fa.add("isPrivate", True)
    r.empty("deductionSocialeLogement")

    # Comptes bancaires. Une monnaie dont l'identifiant VaudTax est inconnu est déclarée en CHF,
    # le montant d'origine et le cours figurant dans le libellé.
    for k, a in enumerate(d.comptes, 1):
        devise = a.devise if a.devise in DEVISES and DEVISES[a.devise].id else "CHF"
        libelle = a.etablissement
        if devise != a.devise:
            libelle += f" ({a.devise} {_dec(a.solde_devise, 2)} au cours de {a.cours.normalize():f})"
        e = r.sub("etatTitres")
        e.add("isPrivate", True)
        e.add("contribuable", "CTB1")
        e.add("etablissement", libelle)
        e.pays("country", a.pays_iso2)
        e.add("iban", a.iban)
        e.add("numCompte", a.numero_compte)
        dv = DEVISES[devise]
        de = e.sub("devise")
        de.add("id", dv.id)
        de.add("label", dv.libelle)
        de.add("coefficient", 1)
        if devise != "CHF":
            e.add("soldeCompteDevise", _dec(a.solde_devise, 2))
            e.add("coursMonetaire", _dec(a.cours, 6))
        e.add("soldeCompteCHF", a.solde_chf)
        if a.interets_soumis_ia:
            e.add("rendementSoumisIA", _dec(a.interets_soumis_ia, 2))
        if a.interets_non_soumis_ia:
            e.add("rendementNonSoumisIA", _dec(a.interets_non_soumis_ia, 2))  # balise à confirmer
        e.add("trackingIndex", k)
        e.add(
            "rendementType",
            "OUI_SOUMIS_IA" if a.interets_soumis_ia
            else "OUI_NON_SOUMIS_IA" if a.interets_non_soumis_ia  # valeur à confirmer
            else "NON",
        )

    # Crypto-actifs : le formulaire dédié n'est pas décodé, ils sont repris comme avoirs en CHF
    for k, x in enumerate(d.cryptos, len(d.comptes) + 1):
        e = r.sub("etatTitres")
        e.add("isPrivate", True)
        e.add("contribuable", "CTB1")
        e.add("etablissement", f"Crypto-actif {x.quantite.normalize():f} {x.code} {x.depositaire}".strip())
        e.pays("country", "CH")
        de = e.sub("devise")
        de.add("id", DEVISES["CHF"].id)
        de.add("label", DEVISES["CHF"].libelle)
        de.add("coefficient", 1)
        e.add("soldeCompteCHF", _dec(x.valeur_chf, 2))
        e.add("trackingIndex", k)
        e.add("rendementType", "NON")

    r.empty("complementRentePension")

    for k, ch in enumerate(d.enfants, 1):
        e = r.sub("enfants")
        e.add("lastName", ch.nom)
        e.add("firstName", ch.prenom)
        e.add("birthDate", ch.date_naissance)
        e.add("activite", ch.activite)
        e.add("menageCommunAvecEnfant", ch.menage_commun)
        e.add("trackingIndex", k)
        e.add("enfACharge", ch.a_charge)
        e.add("enfPensionVersee", ch.pension_versee)
        e.add("enfFraisGarde", ch.frais_garde)

    for tag in ("autresRevenusExoneresImposesSource", "revenuImposeAutreEtat", "infoAutoriteFiscale"):
        r.empty(tag)

    for k, v in enumerate(d.assurances_vie, 1):
        e = r.sub("assurancesVie")
        e.add("isContribuable1", True)
        e.add("isPrivate", True)
        e.add("trackingIndex", k)
        e.add("avSociete", v.societe)
        e.add("avNumeroPolice", v.numero_police)
        e.add("avConclusion", v.annee_conclusion)
        e.add("avSommeAssuree", v.somme_assuree)
        e.add("avRachat", v.valeur_rachat)

    for k, m in enumerate(d.frais_medicaux, 1):
        e = r.sub("fraisMedicauxDentaires")
        e.add("concerne", "CTB1")
        e.add("trackingIndex", k)
        e.add("etabliPar", m.etabli_par)
        e.add("datePaiement", m.date_paiement)
        e.add("montantBrut", m.montant_brut)
        e.add("participationTiers", m.participation_tiers)
        e.add("montantFrais", m.montant_frais)

    r.add("piecesJustificativesSubFormInitialized", False)

    for k, f in enumerate(d.fonds, 1):
        e = r.sub("fondsDePlacement")
        e.add("trackingIndex", k)
        e.add("contribuable", "CTB1")
        e.add("isPrivate", True)
        e.add("numeroValeur", f.isin)
        e.add("numeroCompte", f.compte_depot)
        e.pays("paysFonds", f.pays_iso2)
        e.add("nomEtablissement", f.designation)
        e.add("nombrePartsInitial", _dec(f.nombre_debut_effectif, 7))
        if f.pays_retenue_iso2:
            e.add("questionRevenus", "SOUMIS_A_LIMPOT_ETRANGER")
            e.pays("paysRetenuImpotEtranger", f.pays_iso2)
            ie = e.sub("infosImpotEtranger")
            ie.pays("paysRetenu", f.pays_retenue_iso2)
            ie.add("valeurNominaleFinale", _dec(f.nombre_fin, 7))
            ie.add("rendementsBruts", _dec(f.revenus_bruts or 0, 2))
            ie.add("montantImpotEtranger", _dec(f.impot_etranger or 0, 2))
        else:
            # Cas sans revenu : balises à confirmer sur un exemple réel
            e.add("questionRevenus", "PAS_DE_REVENU")
            e.add("valeurNominaleFinale", _dec(f.nombre_fin, 7))

    for k, a in enumerate(d.actions, 1):
        e = r.sub("actionPartSociale")
        e.add("trackingIndex", k)
        e.add("contribuable", "CTB1")
        e.add("isPrivate", True)
        e.add("designation", a.designation)
        e.add("numeroValeur", a.isin)
        e.add("numeroCompte", a.compte_depot)
        e.pays("country", a.pays_iso2)
        e.add("typeImpotSoumis", "SOUMIS_A_LIMPOT_ANTICIPE")
        e.add("valeurNominaleInitiale", _dec(a.nombre_debut_effectif, 7))
        inn = e.sub("infosImpotNational")
        inn.add("valeurNominaleFinale", _dec(a.nombre_fin, 7))
        inn.add("rendementsBruts", _dec(a.dividendes_bruts or 0, 2))

    r.empty("infosComplementairesIes")
    ai = r.sub("activitesIndependantes")
    ai.add("isInitialized", False)
    for ctb in ("activitesIndependantesCtb1", "activitesIndependantesCtb2"):
        x = ai.sub(ctb)
        for n in ("principale", "accessoire", "societeNomCollectif"):
            x.sub(n).add("isPrivate", False)
        pc = x.sub("perteCommercialeNonCompensee")
        pc.add("isPrivate", False)
        pc.add("isResultatBenefice", False)
    for tag in ("successionHoirieDonation", "prestationsEnCapital"):
        r.empty(tag)

    gn = r.sub("guidedNav")
    gn.add("isInitialized", True)
    gn.add("displayAll", True)
    ds = gn.sub("displayedSubForms")
    for n in _GUIDED_NAV:
        ds.add(n, True)

    ET.indent(root, space="    ")
    body = ET.tostring(root, encoding="unicode", xml_declaration=False)
    # ElementTree ajoute un préfixe ns0 si le namespace n'est pas géré : on force le défaut.
    body = body.replace(f' xmlns="{NS}" xmlns="{NS}"', f' xmlns="{NS}"')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + body + "\n").encode("utf-8")


def build_vaudtax(d: Declaration, ref: str | None = None, today: date | None = None) -> tuple[str, bytes]:
    """Retourne (nom_de_fichier, contenu .vaudtax)."""
    today = today or date.today()
    ref = ref or d.reference or "LOCAL"
    xml_name = f"CTB_PF{d.periode_fiscale}_{ref}_{today.isoformat()}.xml"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(xml_name, build_xml(d))
    return xml_name.replace(".xml", ".vaudtax"), buf.getvalue()
