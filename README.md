# Impôts VD

Application web **locale** qui génère un fichier de déclaration VaudTax (`.vaudtax`) importable
dans la prestation en ligne VaudTax (Outils › Importer une déclaration).
Aucune donnée ne quitte le PC : le serveur écoute sur 127.0.0.1 et tout est stocké dans `data/`
(exclu de git).

## Lancer (Windows)

Prérequis : Python 3.11+ (`py --version`).

Double-cliquer sur `lancer.bat`. Au premier lancement, il crée l'environnement et installe les
dépendances, puis ouvre http://127.0.0.1:8000.

## Utilisation

1. Choisir la période fiscale (par défaut : l'année précédente).
2. Déposer les justificatifs (stockés dans `data/<année>/justificatifs`).
3. Compléter les données (JSON pour l'instant) puis **Générer le fichier .vaudtax**.
4. Dans VaudTax : Outils › Importer une déclaration › choisir le fichier.

## Développement

```
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

- `app/model.py` : modèle de la déclaration
- `app/vaudtax.py` : génération XML + ZIP
- `docs/format-vaudtax.md` : format du fichier `.vaudtax` décodé
- `samples/` : déclarations d'exemple **fictives** (mode simulation)
