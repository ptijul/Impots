"""Modèle de données d'une déclaration d'impôt vaudoise (personne physique).

Les noms suivent le formulaire VaudTax ; voir docs/format-vaudtax.md pour la
correspondance avec les balises XML.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, computed_field


class EtatCivil(str, Enum):
    MARIE = "MARIE"
    CELIBATAIRE = "CELIBATAIRE"
    SEPARE = "SEPARE"
    VEUF = "VEUF"
    DIVORCE = "DIVORCE"


class Commune(BaseModel):
    nom: str = "Lausanne"
    numero_ofs: int = 5586
    oid: int = 7  # identifiant interne VaudTax (référentiel FIDOR)


class Identification(BaseModel):
    etat_civil: str  # valeur VaudTax : DIVORCE, MARIE, CELIBATAIRE… (voir EtatCivil)
    seul_avec_enfants: bool = False
    commune: Commune = Commune()


class Contribuable(BaseModel):
    civilite: int = 2  # 1 = Madame, 2 = Monsieur
    nom: str
    prenom: str
    date_naissance: date
    profession: Optional[str] = None
    lieu_activite: Optional[str] = None
    situation: str = "SALARIE"


class Enfant(BaseModel):
    nom: str
    prenom: str
    date_naissance: date
    activite: str = "ECOLIER"
    a_charge: bool = True
    menage_commun: bool = True
    pension_versee: bool = False
    frais_garde: Optional[Decimal] = None


class ActiviteSalariee(BaseModel):
    employeur: str
    type: str = "PRINCIPAL"
    taux_activite: int = 100
    date_debut: date
    date_fin: date
    salaire_net: Decimal  # ch. 11 du certificat de salaire
    cotisation_lpp: Optional[Decimal] = None  # ch. 10.1
    rachat_lpp: Optional[Decimal] = None  # ch. 10.2
    transport_gratuit: bool = False  # case F
    contribution_repas: bool = False  # case G
    frais_forfaitaires: bool = False  # ch. 13.2
    contribution_perfectionnement: bool = False  # ch. 13.3
    droits_participation: bool = False  # ch. 5


class MoyenTransport(str, Enum):
    VOITURE = "VOITURE"
    TRANSPORT_PUBLIC = "TRANSPORT_PUBLIC"  # valeur XML à confirmer
    VELO = "VELO"  # valeur XML à confirmer
    MOTO = "MOTO"  # valeur XML à confirmer


class FraisTransport(BaseModel):
    moyen: MoyenTransport
    domicile: str
    lieu_travail: str
    date_debut: date
    date_fin: date
    nb_jours: int = Field(ge=1, le=240)
    km_simple_course: Optional[int] = None
    justification: Optional[str] = None


class PrimesAssurances(BaseModel):
    primes_maladie: Decimal  # montant effectif des primes selon polices
    subsides: Decimal = Decimal(0)
    pilier_3a: Optional[Decimal] = None
    cotise_lpp: bool = True


class AssuranceVie(BaseModel):
    """Pilier 3b (assurance vie) : la valeur de rachat est imposée comme fortune."""
    societe: str
    numero_police: str
    annee_conclusion: Optional[int] = None
    somme_assuree: Optional[Decimal] = None
    valeur_rachat: Decimal


class Devise(BaseModel):
    id: int
    libelle: str


DEVISES = {
    "CHF": Devise(id=1, libelle="CHF - Suisse"),
    "EUR": Devise(id=4, libelle="EUR - Union monétaire européenne"),
}


class CompteBancaire(BaseModel):
    etablissement: str
    pays_iso2: str = "CH"
    iban: Optional[str] = None
    numero_compte: Optional[str] = None
    devise: str = "CHF"
    solde_devise: Decimal  # solde au 31.12 dans la devise du compte
    cours: Optional[Decimal] = None  # cours AFC au 31.12 (requis hors CHF)
    interets_soumis_ia: Optional[Decimal] = None
    interets_non_soumis_ia: Optional[Decimal] = None

    @computed_field
    @property
    def solde_chf(self) -> Decimal:
        if self.devise == "CHF":
            return self.solde_devise
        if self.cours is None:
            raise ValueError(f"Cours de change manquant pour le compte {self.etablissement}")
        return (self.solde_devise * self.cours).quantize(Decimal("1"))


class Action(BaseModel):
    designation: str
    isin: str
    compte_depot: Optional[str] = None
    pays_iso2: str = "CH"
    nombre_fin: Decimal  # nombre au 31.12 (relevé fiscal / état du dépôt)
    # Nombre au 01.01 exigé par VaudTax. Si absent : repris du 31.12 de l'année
    # précédente (déclaration N-1) ou reconstitué depuis les transactions ;
    # à défaut, on suppose qu'il n'y a eu ni achat ni vente.
    nombre_debut: Optional[Decimal] = None

    @property
    def nombre_debut_effectif(self) -> Decimal:
        return self.nombre_fin if self.nombre_debut is None else self.nombre_debut
    dividendes_bruts: Optional[Decimal] = None  # soumis à l'impôt anticipé


class FondsPlacement(BaseModel):
    designation: str
    isin: str
    compte_depot: Optional[str] = None
    pays_iso2: str = "CH"
    nombre_fin: Decimal  # nombre au 31.12 (relevé fiscal / état du dépôt)
    # Nombre au 01.01 exigé par VaudTax. Si absent : repris du 31.12 de l'année
    # précédente (déclaration N-1) ou reconstitué depuis les transactions ;
    # à défaut, on suppose qu'il n'y a eu ni achat ni vente.
    nombre_debut: Optional[Decimal] = None

    @property
    def nombre_debut_effectif(self) -> Decimal:
        return self.nombre_fin if self.nombre_debut is None else self.nombre_debut
    pays_retenue_iso2: Optional[str] = None
    revenus_bruts: Optional[Decimal] = None
    impot_etranger: Optional[Decimal] = None


class FraisMedical(BaseModel):
    etabli_par: str
    date_paiement: date
    montant_brut: Decimal
    participation_tiers: Decimal = Decimal(0)

    @computed_field
    @property
    def montant_frais(self) -> Decimal:
        return self.montant_brut - self.participation_tiers


class Declaration(BaseModel):
    periode_fiscale: int
    reference: str = ""
    identification: Optional[Identification] = None
    contribuable1: Optional[Contribuable] = None
    enfants: list[Enfant] = []
    salaires: list[ActiviteSalariee] = []
    transports: list[FraisTransport] = []
    primes: Optional[PrimesAssurances] = None
    assurances_vie: list[AssuranceVie] = []
    comptes: list[CompteBancaire] = []
    actions: list[Action] = []
    fonds: list[FondsPlacement] = []
    frais_medicaux: list[FraisMedical] = []
