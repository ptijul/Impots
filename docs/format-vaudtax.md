# Format du fichier `.vaudtax` (prestation en ligne VaudTax, PF 2025)

Décodé le 17.12.2026 à partir d'une déclaration **entièrement fictive** (John Doe), créée en mode
simulation sur la prestation en ligne VaudTax et sauvegardée avec « Sauvegarder la déclaration
d'impôt sur son poste de travail ». Fichiers de référence : `samples/`.

## Conteneur

- Un `.vaudtax` est une **archive ZIP** (deflate, `application/vaudtax`).
- Elle contient **un seul fichier XML** nommé `CTB_PF<année>_<référence>_<date>.xml`
  (ex. `CTB_PF2025_NKKQDI-JPC5MV_2026-12-17.xml`). Les pièces justificatives jointes
  s'ajoutent probablement dans la même archive (à vérifier).
- XML UTF-8, `standalone="yes"`, racine `<vaudTaxData xmlns="http://www.vd.ch/fiscalite/vaudtax">`.
- Les éléments sont nommés comme le modèle JSON de l'application (`/api/validated/<ref>`).
- Les listes sont des **éléments répétés** au premier niveau (`<etatTitres>` × n), numérotés par
  `<trackingIndex>` (1, 2, …).
- Un formulaire non rempli contient `<isInitialized>false</isInitialized>`.
- Montants : point décimal, sans séparateur de milliers. Dates : `AAAA-MM-JJ`.
- L'import n'accepte que les fichiers des périodes N et N-1 (en 2026 : 2024 et 2025).

## En-tête

| Élément | Exemple | Remarque |
|---|---|---|
| `fiscalPeriod` | `2025` | |
| `lastGesdemReference` | `NKKQDI-JPC5MV` | Référence de session ; à tester si on peut la laisser vide ou en générer une |

## Sections utiles au projet

### Identification / contribuable
```xml
<identification>
  <isInitialized>true</isInitialized>
  <maritalStatus>DIVORCE</maritalStatus>          <!-- MARIE, CELIBATAIRE, ... à confirmer -->
  <isAloneWithChildren>true</isAloneWithChildren>
  <address><country><iso2Id>CH</iso2Id><shortNameFr>Suisse</shortNameFr></country></address>
  <communeFiscale><nomOfficiel>Lausanne</nomOfficiel><numeroOfs>5586</numeroOfs>
    <sigleCanton>VD</sigleCanton><estUneCommuneFaitiere>false</estUneCommuneFaitiere>
    <estUneFraction>false</estUneFraction><oid>7</oid></communeFiscale>
</identification>
<taxpayerPersonalData1>
  <isInitialized>true</isInitialized><civility>2</civility>   <!-- 2 = Monsieur -->
  <lastName>Doe</lastName><firstName>John</firstName><birthdate>1985-06-15</birthdate>
  <profession>Ingénieur</profession><workingLocation>Renens</workingLocation>
  <workingSituations>SALARIE</workingSituations>
</taxpayerPersonalData1>
```

### Enfants + frais de garde
Les frais de garde sont saisis **par enfant** (`enfFraisGarde`).
```xml
<enfants>
  <lastName>Doe</lastName><firstName>Jane</firstName><birthDate>2018-03-10</birthDate>
  <activite>ECOLIER</activite><menageCommunAvecEnfant>true</menageCommunAvecEnfant>
  <trackingIndex>1</trackingIndex><enfACharge>true</enfACharge>
  <enfPensionVersee>false</enfPensionVersee><enfFraisGarde>6000</enfFraisGarde>
</enfants>
```

### Salaire (certificat de salaire)
`activiteSalarieeRevenus` : `employeur`, `type` (PRINCIPAL), `tauxActivite`, `dateDebut`, `dateFin`,
`salaireNet` (ch. 11), `cotisationOrdinaire` (ch. 10.1), `rachatAssurance` (ch. 10.2),
cases F/G/13.2/13.3/5 en booléens, `isContribuable1`.

### Frais de transport
```xml
<fraisTransport>
  <noLigne>1</noLigne><moyenTransport>VOITURE</moyenTransport>   <!-- aussi transport public, vélo, moto -->
  <domicile>Lausanne</domicile><lieuTravail>Renens</lieuTravail>
  <dateDebut>2025-01-01</dateDebut><dateFin>2025-12-31</dateFin>
  <nbJours>220</nbJours><nbKilometres>12</nbKilometres><isForfait>true</isForfait>
  <justification>…</justification><trackingIndex>1</trackingIndex><isContribuable1>true</isContribuable1>
</fraisTransport>
```
Les autres frais professionnels forfaitaires sont calculés par VaudTax
(`autresFraisEtFraisActiviteSalarialeAccessoire/contribuable1/autresFraisFraisForfaitaires` = 2910).

### Primes maladie, 3a, LPP
```xml
<primesEtCotisationsAssurance>
  <isInitialized>true</isInitialized>
  <montantPrimesBrutes>7800</montantPrimesBrutes><montantSubsides>0</montantSubsides>
  <formesReconnuesPrevoyanceIndividuelleContribuable1>7258</formesReconnuesPrevoyanceIndividuelleContribuable1>  <!-- 3a -->
  <hasVerseCotisationsPrevoyanceProfessionnelleContribuable1>true</hasVerseCotisationsPrevoyanceProfessionnelleContribuable1>
</primesEtCotisationsAssurance>
```

### 3b (assurance vie)
`assurancesVie` : `avSociete`, `avNumeroPolice`, `avConclusion` (année), `avSommeAssuree`, `avRachat`
(valeur de rachat = fortune). *Dans l'exemple, `avConclusion` vaut 2045 par erreur de saisie ;
l'année d'échéance a un autre nom d'élément, à confirmer.*

### Comptes bancaires (code 410)
Un `<etatTitres>` par compte. Compte en devise : `soldeCompteDevise` × `coursMonetaire` = `soldeCompteCHF`
(le cours **n'est pas** rempli par VaudTax : à fournir, cours AFC au 31.12).
```xml
<etatTitres>
  <isPrivate>true</isPrivate><contribuable>CTB1</contribuable>
  <etablissement>Banque Exemple SA - compte EUR</etablissement>
  <country><iso2Id>CH</iso2Id><shortNameFr>Suisse</shortNameFr></country>
  <iban>CH56 0483 5012 3456 7800 9</iban><numCompte>…</numCompte>
  <devise><id>4</id><label>EUR - Union monétaire européenne</label><coefficient>1</coefficient></devise>
  <soldeCompteDevise>5000.00</soldeCompteDevise><coursMonetaire>0.930000</coursMonetaire>
  <soldeCompteCHF>4650</soldeCompteCHF>
  <trackingIndex>2</trackingIndex>
  <rendementType>NON</rendementType>          <!-- OUI_SOUMIS_IA + rendementSoumisIA, ou non soumis IA -->
</etatTitres>
```
Devises vues : `id 1 = CHF - Suisse`, `id 4 = EUR - Union monétaire européenne`.

### Titres (YUH, courtier)
- Actions : `actionPartSociale` (`designation`, `numeroValeur` = n° valeur ou ISIN, `numeroCompte`,
  `country`, `typeImpotSoumis`, `valeurNominaleInitiale` = nombre au 01.01,
  `infosImpotNational/valeurNominaleFinale` = nombre au 31.12, `rendementsBruts`).
- Fonds/ETF : `fondsDePlacement` (`numeroValeur`, `nomEtablissement`, `paysFonds`, `nombrePartsInitial`,
  `questionRevenus` = `SOUMIS_A_LIMPOT_ETRANGER`, `infosImpotEtranger/{paysRetenu, valeurNominaleFinale,
  rendementsBruts, montantImpotEtranger}`).
- **Aucune valeur boursière n'est saisie** : VaudTax la déduit lui-même du n° de valeur/ISIN
  (liste officielle des cours AFC/ICTax).

### Frais médicaux
Une ligne par facture, `concerne` = `CTB1` (parent et enfant sont saisis au nom du contribuable) :
`etabliPar`, `datePaiement`, `montantBrut`, `participationTiers`, `montantFrais` (= brut − tiers).

## Sections générées par l'application (à recopier telles quelles)
`piecesJustificativesObligatoires`, `piecesJustificativesFacultatives`, `userProfil`, `guidedNav` :
probablement recalculées à l'import. À vérifier à l'étape 4 si on peut les omettre.

## Import validé (18.12.2026)
Un fichier **généré par l'application** (référence `LOCAL`, sans `userProfil` ni listes de pièces
justificatives) a été importé avec succès dans VaudTax 2025 (mode simulation, « Poursuivre ma
déclaration › Importer le fichier de sauvegarde »). Tous les montants testés sont repris
(salaire, transport, enfant et frais de garde, 3a, 3b, comptes CHF/EUR, action, ETF, frais médicaux).
`lastGesdemReference` peut donc être quelconque, et les sections techniques sont facultatives.

## Points ouverts
- Intérêts non soumis à l'impôt anticipé : `rendementNonSoumisIA` et `OUI_NON_SOUMIS_IA` sont **supposés**.
- Crypto-actifs : formulaire dédié non décodé ; repris comme `etatTitres` en CHF (valeur AFC au 31.12).
- USD : identifiant `devise/id` inconnu ; le compte est repris en CHF, montant d'origine et cours dans le libellé.
- Valeurs possibles des énumérations (`maritalStatus`, `moyenTransport`, `activite`, `rendementType`…).
- Liste complète des `devise/id`.
- Format 2026 : à revérifier dès l'ouverture de VaudTax 2026 (après le 11.01.2027).
