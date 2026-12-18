"""Application web locale : dépôt des justificatifs et génération du .vaudtax.

Aucune donnée ne quitte la machine : les fichiers sont stockés dans ./data
(exclu de git) et le serveur n'écoute que sur 127.0.0.1.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from . import cours
from .import_n1 import lire_declaration
from .lecture import analyser
from .model import Declaration
from .vaudtax import build_vaudtax

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"

# Marqueur des anciens brouillons créés à partir de l'exemple fictif (à ignorer).
_SAMPLE_REF = "NKKQDI-JPC5MV"

app = FastAPI(title="Impôts VD")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def default_year() -> int:
    return date.today().year - 1


def year_dir(year: int) -> Path:
    d = DATA / str(year)
    (d / "justificatifs").mkdir(parents=True, exist_ok=True)
    return d


def draft_path(year: int) -> Path:
    return year_dir(year) / "declaration.json"


def empty_declaration(year: int) -> Declaration:
    return Declaration(periode_fiscale=year)


def load_declaration(year: int) -> Declaration:
    p = draft_path(year)
    if p.exists():
        raw = p.read_text("utf-8")
        if _SAMPLE_REF not in raw:
            try:
                return Declaration.model_validate_json(raw)
            except ValidationError:
                pass
    return empty_declaration(year)


def load_draft(year: int) -> str:
    p = draft_path(year)
    if p.exists() and _SAMPLE_REF not in p.read_text("utf-8"):
        return p.read_text("utf-8")
    return dump(empty_declaration(year))


def dump(d: Declaration) -> str:
    return json.dumps(d.model_dump(mode="json", exclude_none=True, exclude_computed_fields=True),
                      ensure_ascii=False, indent=2)


def _safe_rel(name: str) -> Path:
    parts = [re.sub(r"[^\w.\- ()]", "_", p) for p in re.split(r"[\\/]+", name) if p not in ("", ".", "..")]
    return Path(*parts) if parts else Path("fichier")


def list_files(year: int) -> list[str]:
    root = year_dir(year) / "justificatifs"
    return sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*") if p.is_file())


@app.get("/", response_class=HTMLResponse)
def index(request: Request, year: int | None = None, error: str | None = None, info: str | None = None):
    year = year or default_year()
    reprise = year_dir(year) / "reprise_n1.json"
    controle = year_dir(year) / "controle.json"
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "year": year,
            "files": list_files(year),
            "draft": load_draft(year),
            "error": error,
            "info": info,
            "controle": json.loads(controle.read_text("utf-8")) if controle.exists() else None,
            "reprise": json.loads(reprise.read_text("utf-8")) if reprise.exists() else None,
        },
    )


@app.post("/upload")
async def upload(year: int = Form(...), files: list[UploadFile] = File(...), paths: list[str] = Form(default=[])):
    """Accepte un ou plusieurs fichiers ; `paths` donne le chemin relatif (dépôt de dossiers)."""
    target = year_dir(year) / "justificatifs"
    saved = []
    for k, f in enumerate(files):
        rel = _safe_rel(paths[k] if k < len(paths) and paths[k] else (f.filename or "fichier"))
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(await f.read())
        saved.append(str(rel).replace("\\", "/"))
    return JSONResponse({"saved": saved})


@app.post("/import-n1")
async def import_n1(year: int = Form(...), fichier: UploadFile = File(...)):
    try:
        n1 = lire_declaration(await fichier.read())
    except Exception as e:  # fichier illisible ou pas une déclaration
        return RedirectResponse(f"/?year={year}&error=Import impossible : {_short(e)}", status_code=303)
    d = load_declaration(year)
    taken = []
    for key in ("identification", "contribuable1"):
        if n1.get(key) is not None:
            setattr(d, key, n1[key])
            taken.append(key)
    if n1["enfants"]:
        d.enfants = n1["enfants"]
        taken.append(f"{len(n1['enfants'])} enfant(s)")
    draft_path(year).write_text(dump(d), "utf-8")
    (year_dir(year) / "reprise_n1.json").write_text(json.dumps(
        {"periode_n1": n1["periode_n1"], "positions_31_12": n1["positions_31_12"],
         "comptes_connus": n1["comptes_connus"]}, ensure_ascii=False, indent=2), "utf-8")
    info = (f"Déclaration {n1['periode_n1']} reprise : {', '.join(taken) or 'aucune donnée personnelle'}"
            f" ; {len(n1['positions_31_12'])} position(s) de titres et {len(n1['comptes_connus'])} compte(s) mémorisés.")
    return RedirectResponse(f"/?year={year}&info={info}", status_code=303)


@app.post("/analyser")
def analyser_justificatifs(year: int = Form(...), declaration: str = Form(...)):
    """Lit les justificatifs en local et complète le brouillon (les saisies manuelles sont conservées)."""
    try:
        d, controle = analyser(year_dir(year), Declaration.model_validate_json(declaration))
    except ValidationError as e:
        return RedirectResponse(f"/?year={year}&error={_short(e)}", status_code=303)
    draft_path(year).write_text(dump(d), "utf-8")
    (year_dir(year) / "controle.json").write_text(json.dumps(controle, ensure_ascii=False, indent=2), "utf-8")
    n = {s: sum(c["statut"] == s for c in controle) for s in ("trouvé", "à vérifier", "manquant", "ignoré")}
    info = (f"Analyse terminée : {n['trouvé']} trouvé(s), {n['à vérifier']} à vérifier, "
            f"{n['manquant']} manquant(s), {n['ignoré']} ignoré(s).")
    return RedirectResponse(f"/?year={year}&info={info}#controle", status_code=303)


@app.post("/cours")
def saisir_cours(year: int = Form(...), code: str = Form(...), valeur: str = Form(...)):
    try:
        cours.saisir(year_dir(year), code, valeur)
    except (ValueError, ArithmeticError):
        return RedirectResponse(f"/?year={year}&error=Cours invalide.", status_code=303)
    return RedirectResponse(f"/?year={year}&info=Cours enregistré : relance l'analyse.", status_code=303)


@app.post("/reset")
def reset(year: int = Form(...)):
    (year_dir(year) / "controle.json").unlink(missing_ok=True)
    draft_path(year).write_text(dump(empty_declaration(year)), "utf-8")
    return RedirectResponse(f"/?year={year}&info=Déclaration remise à zéro (les justificatifs sont conservés).",
                            status_code=303)


@app.post("/save")
def save(year: int = Form(...), declaration: str = Form(...)):
    try:
        Declaration.model_validate_json(declaration)
    except ValidationError as e:
        return RedirectResponse(f"/?year={year}&error={_short(e)}", status_code=303)
    draft_path(year).write_text(declaration, "utf-8")
    return RedirectResponse(f"/?year={year}&info=Brouillon enregistré.", status_code=303)


@app.post("/generate")
def generate(year: int = Form(...), declaration: str = Form(...)):
    try:
        d = Declaration.model_validate_json(declaration)
        name, data = build_vaudtax(d)
    except (ValidationError, ValueError) as e:
        raise HTTPException(400, _short(e))
    draft_path(year).write_text(declaration, "utf-8")
    (year_dir(year) / name).write_bytes(data)
    return Response(
        data,
        media_type="application/vaudtax",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _short(e: Exception) -> str:
    return str(e).replace("\n", " ")[:300]
