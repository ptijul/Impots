"""Cours fiscaux officiels au 31.12 (liste des cours ICTax de l'AFC), avec cache local.

Seuls l'année et le code de la monnaie ou du jeton sont envoyés à l'AFC.
Ordre de priorité : saisie manuelle (data/<année>/cours_manuels.json), cache, ICTax.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import HTTPCookieProcessor, Request, build_opener

API = "https://www.ictax.admin.ch/extern/api"
JETONS = ("BTC", "ETH", "LTC", "XRP", "BCH", "SOL", "ADA", "DOT")


def _cle(d: dict) -> dict[str, str]:
    return {k: str(Decimal(str(v["value"])) / Decimal(str(v["denomination"]))) for k, v in d.items()
            if v.get("value") is not None}


def telecharger(annee: int) -> dict[str, str]:
    """Interroge l'AFC. Lève une exception si le service ou la date ne correspond pas."""
    web = build_opener(HTTPCookieProcessor(CookieJar()))

    def appel(chemin: str, corps: dict | None = None, jeton: str = "") -> dict:
        r = Request(API + chemin, data=json.dumps(corps).encode() if corps else None,
                    headers={"Accept": "application/json", "Content-Type": "application/json",
                             "X-CSRF-TOKEN": jeton})
        for essai in range(3):  # le service laisse parfois une requête sans réponse
            try:
                rep = json.load(web.open(r, timeout=8))
                break
            except TimeoutError:
                if essai == 2:
                    raise
        if rep.get("status") != "SUCCESS":
            raise ValueError("réponse ICTax inattendue")
        return rep["data"]

    monnaies = appel(f"/publication/exchangeRates/{annee}.json")
    cours = _cle({m["currency"]: m for m in monnaies})
    if not cours:
        raise ValueError(f"cours {annee} pas encore publiés")
    csrf = appel("/authentication/session.json")["csrfToken"]
    date_ms = int(datetime(annee, 12, 31, tzinfo=timezone.utc).timestamp() * 1000)
    rep = appel("/coreGadget/tokenGadget.json", {"referenceDate": date_ms, "tokens": list(JETONS)}, csrf)
    if rep["referenceDate"] == date_ms:  # sinon l'AFC a répondu pour une autre date : on n'utilise pas
        cours |= _cle({t["token"]["shortName"]: t for t in rep["tokens"] if t.get("token")})
    return cours


def charger(dossier: Path, annee: int) -> tuple[dict[str, Decimal], str | None]:
    """Retourne (cours en CHF pour une unité, message d'erreur éventuel)."""
    cache, manuel = dossier / "cours_afc.json", dossier / "cours_manuels.json"
    erreur, cours = None, {}
    if cache.exists():
        cours = json.loads(cache.read_text("utf-8"))
    else:
        try:
            cours = telecharger(annee)
            cache.write_text(json.dumps(cours, indent=2), "utf-8")
        except Exception as e:
            erreur = f"Cours officiels AFC indisponibles ({type(e).__name__}) : saisis-les à la main."
    if manuel.exists():
        cours |= json.loads(manuel.read_text("utf-8"))
    return {k: Decimal(str(v)) for k, v in cours.items()} | {"CHF": Decimal(1)}, erreur


def saisir(dossier: Path, code: str, valeur: str) -> None:
    f = dossier / "cours_manuels.json"
    d = json.loads(f.read_text("utf-8")) if f.exists() else {}
    v = Decimal(valeur.strip().replace("'", "").replace(",", "."))
    if v <= 0 or not code.strip().isalnum():
        raise ValueError("cours invalide")
    d[code.strip().upper()] = str(v)
    f.write_text(json.dumps(d, indent=2), "utf-8")
