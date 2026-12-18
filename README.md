# Impôts VD

Application web **locale** qui génère un fichier de déclaration VaudTax (`.vaudtax`) importable
dans la prestation en ligne VaudTax (Outils › Importer une déclaration).
Aucune donnée personnelle ne quitte le PC (seuls les cours publics au 31.12 sont demandés à l'AFC) : le serveur écoute sur 127.0.0.1 et tout est stocké dans `data/`
(exclu de git).

## Lancer (Windows)

Prérequis : Python 3.11+ (`py --version`).

Double-cliquer sur `lancer.bat`. Au premier lancement, il crée l'environnement et installe les
dépendances, puis ouvre http://127.0.0.1:8000.

## Utilisation

1. Choisir la période fiscale (par défaut : l'année précédente).
2. Importer la déclaration de l'année précédente (identité, enfants, nombre de titres au 01.01).
3. Déposer les justificatifs (stockés dans `data/<année>/justificatifs`).
4. **Analyser les justificatifs**, puis relire le tableau de contrôle (trouvé / à vérifier / manquant / ignoré).
5. Compléter les données (JSON pour l'instant) puis **Générer le fichier .vaudtax**.
6. Dans VaudTax : Outils › Importer une déclaration › choisir le fichier.

## Développement

```
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

- `app/model.py` : modèle de la déclaration
- `app/vaudtax.py` : génération XML + ZIP
- `app/lecture/` : lecture locale des PDF (`texte.py` : texte ou OCR Windows hors ligne ; `extracteurs.py` :
  un extracteur par type ; `assemblage.py` : report dans la déclaration et tableau de contrôle)
- `app/cours.py` : cours officiels AFC au 31.12 (ICTax), cache `data/<année>/cours_afc.json`, saisie manuelle
- `docs/format-vaudtax.md` : format du fichier `.vaudtax` décodé
- `samples/` : déclarations d'exemple **fictives** (mode simulation)
