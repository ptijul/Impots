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
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from .model import Declaration
from .vaudtax import build_vaudtax

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
SAMPLE = BASE / "samples" / "john_doe.json"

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


def load_draft(year: int) -> str:
    p = draft_path(year)
    if p.exists():
        return p.read_text("utf-8")
    sample = json.loads(SAMPLE.read_text("utf-8"))
    sample["periode_fiscale"] = year
    return json.dumps(sample, ensure_ascii=False, indent=2)


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w.\- ()]", "_", Path(name).name) or "fichier"


@app.get("/", response_class=HTMLResponse)
def index(request: Request, year: int | None = None, error: str | None = None):
    year = year or default_year()
    files = sorted(p.name for p in (year_dir(year) / "justificatifs").iterdir() if p.is_file())
    return templates.TemplateResponse(
        request,
        "index.html",
        {"year": year, "files": files, "draft": load_draft(year), "error": error},
    )


@app.post("/upload")
async def upload(year: int = Form(...), files: list[UploadFile] = File(...)):
    target = year_dir(year) / "justificatifs"
    for f in files:
        (target / _safe_name(f.filename or "fichier")).write_bytes(await f.read())
    return RedirectResponse(f"/?year={year}", status_code=303)


@app.post("/save")
def save(year: int = Form(...), declaration: str = Form(...)):
    try:
        Declaration.model_validate_json(declaration)
    except ValidationError as e:
        return RedirectResponse(f"/?year={year}&error={_short(e)}", status_code=303)
    draft_path(year).write_text(declaration, "utf-8")
    return RedirectResponse(f"/?year={year}", status_code=303)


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
