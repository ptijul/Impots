"""Extraction du texte des PDF, entièrement en local.

PDF avec texte : pdfplumber. PDF sans texte (scan, texte vectorisé) : moteur OCR
intégré à Windows (Windows.Media.Ocr), qui fonctionne hors ligne.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium

MIN_CARACTERES = 40  # en dessous, la page est considérée comme une image
# Plus grand côté de l'image transmise à l'OCR : plusieurs tailles, pour comparer les lectures
OCR_PIXELS = (3700, 3000, 4600)


def ocr_disponible() -> bool:
    try:
        from winrt.windows.media.ocr import OcrEngine
        return OcrEngine.try_create_from_user_profile_languages() is not None
    except Exception:
        return False


async def _ocr(image) -> str:
    texte, angle = await _reconnaitre(image)
    if angle and 0.2 < abs(angle) < 15:  # page scannée de travers : on la redresse
        texte, _ = await _reconnaitre(image.convert("RGB").rotate(angle, expand=True, fillcolor="white"))
    return texte


async def _reconnaitre(image) -> tuple[str, float | None]:
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    moteur = OcrEngine.try_create_from_language(Language("fr-FR"))
    moteur = moteur or OcrEngine.try_create_from_user_profile_languages()
    maxi = OcrEngine.max_image_dimension
    if max(image.size) > maxi:
        image.thumbnail((maxi, maxi))
    w = DataWriter()
    w.write_bytes(image.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        w.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height)
    resultat = await moteur.recognize_async(bitmap)
    mots = [m for ligne in resultat.lines for m in ligne.words]
    texte = _regrouper([(m.bounding_rect.x, m.bounding_rect.y, m.bounding_rect.height, m.text) for m in mots])
    return texte, resultat.text_angle


def _regrouper(mots: list[tuple[float, float, float, str]]) -> str:
    """Reconstitue les lignes visuelles (l'OCR sépare les colonnes d'un tableau)."""
    lignes: list[list] = []
    for x, y, h, t in sorted(mots, key=lambda m: m[1] + m[2] / 2):
        centre = y + h / 2
        if lignes and abs(centre - lignes[-1][0]) < max(h, lignes[-1][1]) * 0.5:
            lignes[-1][2].append((x, t))
        else:
            lignes.append([centre, h, [(x, t)]])
    return "\n".join(" ".join(t for _, t in sorted(m)) for _, _, m in lignes)


def lire_pages(chemin: Path) -> tuple[list[list[str]], bool]:
    """Retourne (lectures, OCR utilisé ?). Une lecture = le texte de chaque page ;
    il y en a une seule pour un PDF texte, une par résolution pour un document scanné."""
    with pdfplumber.open(chemin) as pdf:
        # dedupe_chars : certains PDF simulent le gras en imprimant chaque lettre deux fois
        pages = [p.dedupe_chars().extract_text(x_tolerance_ratio=0.15) or "" for p in pdf.pages]
    vides = [i for i, t in enumerate(pages) if len(t.strip()) < MIN_CARACTERES]
    if not vides or not ocr_disponible():
        return [pages], False
    doc = pdfium.PdfDocument(str(chemin))
    try:
        lectures = []
        for pixels in OCR_PIXELS:
            lecture = list(pages)
            for i in vides:
                echelle = pixels / max(doc[i].get_size())
                lecture[i] = asyncio.run(_ocr(doc[i].render(scale=echelle).to_pil()))
            lectures.append(lecture)
    finally:
        doc.close()
    return lectures, True
