#!/usr/bin/env python3
"""
extract_guide.py
Extrait, pour chaque matière d'un guide pédagogique (module), les informations :
code, ECTS, volume horaire, résumé, prérequis, méthode et organisation
pédagogique, évaluation  -> et génère un PDF de synthèse.

Rien n'est codé en dur pour un module précis : le script se base sur la
structure du gabarit (« Matière N : », tableau d'heures, libellés des champs).

Les PDF dont la couche de texte est illisible (polices sans table Unicode,
texte du type "(cid:12)") sont automatiquement passés par OCR (ocrmypdf).

Usage :
    python extract_guide.py guide.pdf                  # -> guide_synthese.pdf
    python extract_guide.py guide1.pdf guide2.pdf      # un PDF de sortie par fichier
    python extract_guide.py guide.pdf -o resultat.pdf
    python extract_guide.py guide.pdf --lang en        # partie anglaise du guide
    python extract_guide.py guide.pdf --json           # écrit aussi un .json
    python extract_guide.py ./dossier                  # tous les PDF du dossier (récursif)

Dépendances : pip install pdfplumber reportlab pypdf ocrmypdf
              + Tesseract (pack de langue « fra ») et Ghostscript dans le PATH
"""
import argparse
import json
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from src.schemas import Module, Subject
from pydantic import Field

import pdfplumber
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (HRFlowable, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle, KeepTogether)

# --------------------------------------------------------------------------
# Réglages (modifiables ici)
# --------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parents[2]  # src/ingestion/document_parser.py
INPUT_DIR = str(BASE_DIR / "data")
OUTPUT_DIR = str(BASE_DIR / "output")
OCR_CACHE_DIR = Path(OUTPUT_DIR) / "ocr_cache"

# --------------------------------------------------------------------------
# Configuration par langue (libellés du gabarit, pas du contenu d'un module)
# Chaque libellé : (clé, regex sur la ligne normalisée, deux-points obligatoire)
# --------------------------------------------------------------------------
LANGS = {
    "fr": {
        "section_start": r"^matieres?\s*(\d+)\s*(?::.*)?$",
        # lignes qui terminent la dernière matière (partie « module »)
        "section_end": [r"^methode et organisation pedagogique\s*$",
                        r"^modalite d'evaluation", r"^approbation",
                        r"^teaching guide", r"^academic teaching"],
        "name": r"^titre de la matiere\s*:\s*(.+)$",
        "code": r"\bcode\s*:\s*([a-z0-9]+(?:[ \t]*[-–—][ \t]*[a-z0-9]+)*[ \t]*\.?\d*(?:[ \t]*\.[ \t]*\d+)+)",
        "module": r"titre du module\s*:\s*(.+)$",
        "labels": [
            ("titre", r"titre(?!\s+(?:de la|du)\b)", False),
            ("resume", r"resume", False),
            ("responsable", r"responsable", False),
            ("equipe", r"equipe enseignante", False),
            ("mots_cles", r"mots-cles", False),
            ("prerequis", r"prerequis", False),
            ("contexte", r"contexte et objectif general", True),
            ("programme", r"programme et contenu", True),
            ("methode", r"methode et organisation pedagogique", True),
            ("acquis", r"acquis d'apprentissage vises", True),
            ("evaluation", r"evaluation", True),
            ("retour", r"retour sur l'evaluation fait a l'eleve", True),
            ("support", r"support pedagogique et references", True),
        ],
        "titles": {
            "code": "Code", "ects": "ECTS", "coef": "Coefficient",
            "volume": "Volume horaire", "resume": "Résumé",
            "prerequis": "Prérequis",
            "methode": "Méthode et organisation pédagogique",
            "evaluation": "Évaluation",
        },
        "module_label": "Module", "none": "Non renseigné",
    },
    "en": {
        "section_start": r"^class\s*(\d+)\s*(?::.*)?$",
        "section_end": [r"^method and teaching organisation",
                        r"^testing procedures", r"^approbation"],
        "name": r"^title\s*:\s*(.+)$",
        "code": r"\bcode\s*:\s*([a-z0-9]+(?:[ \t]*[-–—][ \t]*[a-z0-9]+)*[ \t]*\.?\d*(?:[ \t]*\.[ \t]*\d+)+)",
        "module": r"module title\s*:\s*(.+)$",
        "labels": [
            ("titre", r"title\b", False),
            ("resume", r"summary\b", False),
            ("responsable", r"head\b", False),
            ("equipe", r"teaching team", False),
            ("mots_cles", r"key ?words", False),
            ("prerequis", r"prerequisites", False),
            ("contexte", r"context and general objective", True),
            ("programme", r"program(?:me)? and contents?", True),
            ("methode", r"method and pedagogic\w* organi[sz]ation", True),
            ("acquis", r"targeted skills or knowledge", True),
            ("evaluation", r"evaluation", True),
            ("retour", r"feedback made to the student", True),
            ("support", r"teaching material and references", True),
        ],
        "titles": {
            "code": "Code", "ects": "ECTS", "coef": "Coefficient",
            "volume": "Teaching hours", "resume": "Summary",
            "prerequis": "Prerequisites",
            "methode": "Method and pedagogic organisation",
            "evaluation": "Evaluation",
        },
        "module_label": "Module", "none": "Not provided",
    },
}

NUM = re.compile(r"^\d+(?:[.,]\d+)?$")


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------
def norm(s):
    """minuscules, sans accents, apostrophes simples, espaces compactés
    (la longueur de la chaîne est conservée caractère par caractère)."""
    s = s.replace("’", "'").replace("‘", "'")
    out = []
    for ch in s:
        d = unicodedata.normalize("NFD", ch)
        out.append(d[0])
    return "".join(out).lower()


def group_lines(words, tol=3):
    """Regroupe des mots pdfplumber en lignes (même 'top' à tol près)."""
    lines = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= tol:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(l, key=lambda w: w["x0"]) for l in lines]


# --------------------------------------------------------------------------
# OCR de secours pour les PDF à texte illisible
# --------------------------------------------------------------------------
def is_garbled(text: str) -> bool:
    """Texte inutilisable : beaucoup de (cid:N) ou presque aucune lettre."""
    if not text.strip():
        return True
    if text.count("(cid:") > 20:
        return True
    letters = sum(c.isalpha() for c in text)
    return letters / max(len(text), 1) < 0.4


def ensure_readable_pdf(pdf_path):
    """Retourne le PDF lui-même s'il est lisible, sinon une copie passée par OCR
    (mise en cache dans OUTPUT_DIR/ocr_cache)."""
    pdf_path = Path(pdf_path)
    with pdfplumber.open(pdf_path) as pdf:
        sample = "\n".join((p.extract_text() or "") for p in pdf.pages[:3])
    if not is_garbled(sample):
        return pdf_path

    OCR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    fixed = OCR_CACHE_DIR / pdf_path.name
    if not fixed.exists():
        print(f"{pdf_path.name}: texte illisible -> OCR en cours...")
        try:
            subprocess.run(
                [sys.executable, "-m", "ocrmypdf", "--force-ocr", "-l", "fra",
                 str(pdf_path), str(fixed)],
                check=True,
            )
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            if fixed.exists():
                fixed.unlink()
            raise RuntimeError(
                f"OCR impossible pour {pdf_path.name} : {exc}. "
                "Vérifiez que ocrmypdf, Tesseract (fra) et Ghostscript "
                "sont installés et dans le PATH."
            ) from exc
    return fixed


# --------------------------------------------------------------------------
# 0) Parcours de fichier / dossier + lecture du texte (code fourni)
# --------------------------------------------------------------------------
# Lire les documents pdf
def extract_pdf(pdf_path: "str | Path") -> list[dict]:
    """Print a file or directory tree and extract text from its PDFs."""
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(path)
    if path.is_file() and path.suffix.lower() != ".pdf":
        raise ValueError(f"Expected a PDF file: {path}")

    pages = []

    def visit(entry: Path, indent: str = "", branch: str = "") -> None:
        is_directory = entry.is_dir()
        suffix = "/" if is_directory else ""
        print(f"{indent}{branch}{entry.name or entry}{suffix}")

        if is_directory:
            if entry.is_symlink() or getattr(entry, "is_junction", lambda: False)():
                return

            children = sorted(
                entry.iterdir(),
                key=lambda child: (not child.is_dir(), child.name.casefold(), child.name),
            )
            child_indent = indent
            if branch:
                child_indent += "    " if branch == "`-- " else "|   "

            for index, child in enumerate(children, start=1):
                child_branch = "`-- " if index == len(children) else "|-- "
                visit(child, child_indent, child_branch)
        elif entry.is_file() and entry.suffix.lower() == ".pdf":
            with entry.open("rb") as pdf_file:
                reader = PdfReader(pdf_file)
                pages.extend(
                    {
                        "source": entry.as_posix(),
                        "page": page_number,
                        "text": page.extract_text() or "",
                    }
                    for page_number, page in enumerate(reader.pages, start=1)
                )

    visit(path)
    return pages


def list_sources(pages: list[dict]) -> list[str]:
    """Liste des PDF trouvés (ordre conservé, sans doublons)."""
    return list(dict.fromkeys(p["source"] for p in pages))


# --------------------------------------------------------------------------
# 1) Lecture du PDF : lignes de texte par page (sans en-têtes répétés)
# --------------------------------------------------------------------------
def read_pages(pdf):
    raw = [(p.extract_text() or "").split("\n") for p in pdf.pages]
    # lignes répétées sur >= 50 % des pages = en-tête / pied de page
    cnt = Counter(l.strip() for page in raw for l in set(x.strip() for x in page))
    repeated = {l for l, c in cnt.items()
                if l and c >= max(2, len(raw) / 2)}
    pages = []
    for page in raw:
        lines = [l.strip() for l in page
                 if l.strip() and l.strip() not in repeated
                 and not re.fullmatch(r"\d{1,3}", l.strip())]  # n° de page
        pages.append(lines)
    return pages


# --------------------------------------------------------------------------
# 2) Découpage en matières
# --------------------------------------------------------------------------
def split_sections(pages, cfg):
    start_re = re.compile(cfg["section_start"])
    end_res = [re.compile(r) for r in cfg["section_end"]]
    sections, cur = [], None
    for pi, lines in enumerate(pages):
        for line in lines:
            n = norm(line).strip()
            if start_re.match(n):
                cur = {"num": start_re.match(n).group(1), "pages": {pi},
                       "lines": []}
                sections.append(cur)
                continue
            if cur is not None and any(r.search(n) for r in end_res):
                cur = None
                continue
            if cur is not None:
                cur["lines"].append(line)
                cur["pages"].add(pi)
    return sections


# --------------------------------------------------------------------------
# 3) Champs textuels (libellé -> valeur, sur plusieurs lignes)
# --------------------------------------------------------------------------
def parse_fields(lines, cfg):
    labels = [(k, re.compile(rx), req) for k, rx, req in cfg["labels"]]

    def match_label(line):
        n = norm(line)
        for key, rx, req in labels:
            m = rx.match(n)
            if not m:
                continue
            rest = n[m.end():]
            colon = re.match(r"\s*:", rest)
            if req and not colon:
                continue
            if not colon and rest and not rest[0].isspace():
                continue          # ex. « Titres » != « Titre »
            end = m.end() + (colon.end() if colon else 0)
            return key, line[end:].strip()
        return None

    fields, cur = {}, None
    for line in lines:
        hit = match_label(line)
        if hit:
            cur = hit[0]
            fields.setdefault(cur, [])
            if hit[1]:
                fields[cur].append(hit[1])
        elif cur:
            fields[cur].append(line)
    return {k: "\n".join(v).strip() for k, v in fields.items()}


# --------------------------------------------------------------------------
# 4) Tableau des heures (par positions des mots : gère les cases vides)
# --------------------------------------------------------------------------
def parse_hours_table(page):
    words = page.extract_words()
    lines = group_lines(words)
    # ligne d'en-tête = celle qui contient « ECTS »
    hi = next((i for i, l in enumerate(lines)
               if any(w["text"].upper() == "ECTS" for w in l)), None)
    if hi is None:
        return None
    head1 = lines[hi]
    cols = [{"words": [w], "x0": w["x0"], "x1": w["x1"]} for w in head1]
    # lignes d'en-tête suivantes (sans nombres) -> rattachées à la colonne
    di = hi + 1
    while di < len(lines) and not any(NUM.match(w["text"]) for w in lines[di]):
        for w in lines[di]:
            c = min(cols, key=lambda c: abs((c["x0"] + c["x1"]) / 2
                                            - (w["x0"] + w["x1"]) / 2))
            c["words"].append(w)
            c["x0"], c["x1"] = min(c["x0"], w["x0"]), max(c["x1"], w["x1"])
        di += 1
    if di >= len(lines):
        return None
    for c in cols:
        ws = sorted(c["words"], key=lambda w: (round(w["top"]), w["x0"]))
        c["label"] = " ".join(w["text"] for w in ws)
        c["value"] = None
    # ligne de valeurs : chaque nombre -> colonne la plus proche
    for w in lines[di]:
        if not NUM.match(w["text"]):
            continue
        xc = (w["x0"] + w["x1"]) / 2
        inside = [c for c in cols if c["x0"] - 2 <= xc <= c["x1"] + 2]
        pool = inside or cols
        c = min(pool, key=lambda c: abs((c["x0"] + c["x1"]) / 2 - xc))
        c["value"] = w["text"]
    return [(c["label"], c["value"]) for c in cols]


def hours_for_section(pdf, pages_idx):
    for pi in sorted(pages_idx):
        t = parse_hours_table(pdf.pages[pi])
        if t:
            return t
    return None


# --------------------------------------------------------------------------
# 5) Extraction complète
# --------------------------------------------------------------------------
def extract_guide(pdf_path, lang="fr"):
    cfg = LANGS[lang]
    with pdfplumber.open(pdf_path) as pdf:
        pages = read_pages(pdf)
        sections = split_sections(pages, cfg)
        result = {"module": None, "matieres": []}

        for sec in sections:
            L = sec["lines"]
            head = [norm(l) for l in L[:6]]  # bloc d'en-tête de la matière

            name = code = None
            for orig, n in zip(L[:6], head):
                m = re.search(cfg["name"], n)
                if m and not name:
                    name = orig[m.start(1):m.end(1)].strip()
                m = re.search(cfg["code"], n)
                if m and not code:
                    code = orig[m.start(1):m.end(1)].strip()
                    code = re.sub(r"\s+", "-", code)
                m = re.search(cfg["module"], n)
                if m and not result["module"]:
                    result["module"] = (orig[m.start(1):m.end(1)]
                                        .strip().strip("«»\"' ").strip())

            fields = parse_fields(L, cfg)
            table = hours_for_section(pdf, sec["pages"])
            ects = coef = None
            hours = []
            if table:
                for label, val in table:
                    nl = norm(label)
                    if re.search(r"\bects\b", nl):
                        ects = val
                    elif re.search(r"\bcoef", nl):
                        coef = val
                    elif val is not None:
                        hours.append((label, val))

            result["matieres"].append({
                "numero": sec["num"],
                "nom": name or f"Matière {sec['num']}",
                "code": code,
                "ects": ects,
                "coef": coef,
                "volume_horaire": hours,
                "resume": fields.get("resume"),
                "prerequis": fields.get("prerequis"),
                "methode": fields.get("methode"),
                "evaluation": fields.get("evaluation"),
                "programme_content": fields.get("programme"),
                "learning_objectives": fields.get("acquis"),
            })
        if not result["module"]:
            result["module"] = Path(pdf_path).stem
    return result


# --------------------------------------------------------------------------
# 5b) Syllabus (gabarit paysage à colonnes)
# --------------------------------------------------------------------------
def extract_region(page, x0, y0, x1, y1):
    """Extract a region using coordinates relative to the page dimensions."""
    left, top, _, _ = page.bbox
    bbox = (left + x0 * page.width, top + y0 * page.height,
            left + x1 * page.width, top + y1 * page.height)
    return (page.crop(bbox).extract_text() or "").strip() or None


def extract_syllabus_coefficients(page):
    text = extract_region(page, .505, .14, .99, .285) or ""
    coefficients = {}
    for line in text.splitlines():
        match = re.fullmatch(r"(\S+-\d+)\s+(.+?)\s+(\d+(?:[.,]\d+)?)", line.strip())
        if match:
            coefficients[match.group(1)] = match.group(3)
    return coefficients


def parse_syllabus_hours_table(page):
    text = extract_region(page, .69, .19, .99, .42) or ""
    hours = []
    for line in text.splitlines():
        match = re.fullmatch(r"(.+?)\s+(\d+(?:[.,]\d+)?)", line.strip())
        if match:
            hours.append((match.group(1).strip(), match.group(2)))
    return hours


def parse_syllabus_subject(page, coefficients):
    text = norm(page.extract_text() or "")
    if "contexte et enjeux de l'enseignement" not in text:
        return None
    header = extract_region(page, .02, .065, .86, .105) or ""
    match = re.fullmatch(r"(\S+-(\d+))\s+(.+)", header)
    if not match:
        raise ValueError(f"Unrecognized subject header on page {page.page_number}")
    code, numero, name = match.groups()
    return {
        "numero": numero,
        "nom": name.strip(),
        "code": code,
        "ects": None,  # ECTS are given for the UE, not individual ECUEs.
        "coef": coefficients.get(code),
        "volume_horaire": parse_syllabus_hours_table(page),
        "resume": extract_region(page, .02, .173, .374, .42),
        "prerequis": extract_region(page, .382, .341, .686, .403),
        "methode": extract_region(page, .338, .50, .653, .90),
        "evaluation": extract_region(page, .656, .50, .98, .90),
    }


def extract_syllabus(pdf_path, lang="fr"):
    if lang != "fr":
        raise ValueError("The syllabus parser currently supports French only.")
    result = {"module": Path(pdf_path).stem, "matieres": []}
    with pdfplumber.open(pdf_path) as pdf:
        if not pdf.pages:
            return result
        first_page = pdf.pages[0]
        header = extract_region(first_page, .02, .027, .79, .067) or ""
        match = re.fullmatch(r"\S+\s+(.+)", header)
        if match:
            result["module"] = match.group(1).strip()
        coefficients = extract_syllabus_coefficients(first_page)
        seen_codes = set()
        for page in pdf.pages[1:]:
            subject = parse_syllabus_subject(page, coefficients)
            if subject is not None and subject["code"] not in seen_codes:
                seen_codes.add(subject["code"])
                result["matieres"].append(subject)
        missing = coefficients.keys() - seen_codes
        if missing:
            print(f"WARNING: Missing subject pages: {', '.join(sorted(missing))}")
    return result


def detect_pdf_type(pdf_path):
    """Detect the template from document content, not the filename."""
    with pdfplumber.open(pdf_path) as pdf:
        text = norm("\n".join(page.extract_text() or "" for page in pdf.pages))
    if all(marker in text for marker in (
        "pourquoi cette ue", "contexte et enjeux de l'enseignement",
        "objectifs pedagogiques",
    )):
        return "syllabus"
    if re.search(r"^\s*(?:matieres?|class)\s*\d+\s*(?::.*)?$", text, re.MULTILINE):
        return "guide"
    return "unknown"


class ParsedSubject(Subject):
    coefficient: float | None = None
    volume_horaire: list[tuple[str, str]] = Field(default_factory=list)
    programme_content: str | None = None
    learning_objectives: str | None = None


class ParsedModule(Module):
    subjects: list[ParsedSubject] = Field(min_length=1)


def optional_number(value):
    return None if value is None or value == "" else float(str(value).replace(",", "."))


def to_module(data, programme="2IA") -> ParsedModule:
    rows = data["matieres"]
    if not rows:
        raise ValueError("No subjects extracted")
    codes = [str(row.get("code") or "").strip().upper() for row in rows]
    if any(not re.fullmatch(r".+[-.]\d+", code) for code in codes):
        raise ValueError(f"Missing or unrecognized subject codes: {codes}")

    parent_counts = Counter(re.sub(r"[-.]\d+$", "", code) for code in codes)
    if len(parent_counts) != 1:
        print(f"WARNING: inconsistent module IDs {dict(parent_counts)} "
              f"-> using the most common one")
    module_id = parent_counts.most_common(1)[0][0]
    subjects = [ParsedSubject(
        id=code, module_id=module_id, name=row["nom"],
        ects=optional_number(row.get("ects")),
        summary=row.get("resume"), prerequisites=row.get("prerequis"),
        evaluation=row.get("evaluation"),
        teaching_method_and_organization=row.get("methode"),
        coefficient=optional_number(row.get("coef")),
        volume_horaire=row.get("volume_horaire", []),
        programme_content=row.get("programme_content"),
        learning_objectives=row.get("learning_objectives"),
    ) for code, row in zip(codes, rows)]
    return ParsedModule(id=module_id, module_name=data["module"],
                        programme=programme, subjects=subjects)


def extract(pdf_path, lang="fr", programme="2IA") -> ParsedModule:
    """Common entry point for both PDF templates."""
    pdf_path = ensure_readable_pdf(pdf_path)  # OCR si le texte est illisible
    pdf_type = detect_pdf_type(pdf_path)
    print(f"{Path(pdf_path).name}: {pdf_type}")
    if pdf_type == "guide":
        return to_module(extract_guide(pdf_path, lang), programme)
    if pdf_type == "syllabus":
        return to_module(extract_syllabus(pdf_path, lang), programme)
    raise ValueError(f"Unsupported PDF format: {pdf_path}")


# --------------------------------------------------------------------------
# 6) Génération du PDF
# --------------------------------------------------------------------------
def para(text):
    """Recolle les lignes coupées par la mise en page ; garde les retours
    à la ligne avant les puces (« - ») et dans le volume horaire."""
    out = ""
    for i, line in enumerate((text or "").split("\n")):
        if i:
            out += "<br/>" if re.match(r"\s*[-•]\s|.+ : \d", line) else " "
        out += escape(line)
    return out


def build_pdf(data: ParsedModule, out_path, lang="fr"):
    cfg = LANGS[lang]
    T, none = cfg["titles"], cfg["none"]
    ss = getSampleStyleSheet()
    s_title = ParagraphStyle("t", parent=ss["Title"], fontSize=20, spaceAfter=6)
    s_list = ParagraphStyle("l", parent=ss["Normal"], fontSize=11,
                            leftIndent=14, spaceAfter=2)
    s_h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=15,
                          textColor=colors.HexColor("#1b3a5c"), spaceBefore=14)
    s_lab = ParagraphStyle("lab", parent=ss["Normal"], fontSize=10,
                           leading=13, textColor=colors.HexColor("#1b3a5c"),
                           fontName="Helvetica-Bold")
    s_val = ParagraphStyle("val", parent=ss["Normal"], fontSize=10, leading=13)

    story = [Paragraph(f"{cfg['module_label']} : {para(data.module_name)}", s_title),
             HRFlowable(width="100%", color=colors.HexColor("#1b3a5c")),
             Spacer(1, 8)]
    for m in data.subjects:
        story.append(Paragraph(f"• {para(m.name)}", s_list))

    def row(label, value):
        v = str(value) if value is not None and value != "" else none
        return [Paragraph(para(label), s_lab), Paragraph(para(v), s_val)]

    for m in data.subjects:
        story.append(Paragraph(f"{para(m.name)}", s_h1))
        story.append(HRFlowable(width="100%", color=colors.lightgrey))
        story.append(Spacer(1, 4))
        vol = "\n".join(f"{l} : {v}" for l, v in m.volume_horaire)
        rows = [
            row(T["code"], m.id),
            row(T["ects"], m.ects),
            row(T["coef"], m.coefficient),
            row(T["volume"], vol),
            row(T["resume"], m.summary),
            row(T["prerequis"], m.prerequisites),
            row(T["methode"], m.teaching_method_and_organization),
            row(T["evaluation"], m.evaluation),
            row("Programme et contenu", m.programme_content),
            row("Objectifs pédagogiques", m.learning_objectives),
        ]
        tbl = Table(rows, colWidths=[4.2 * cm, 12.8 * cm])
        tbl.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.lightgrey),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(tbl)

    SimpleDocTemplate(str(out_path), pagesize=A4, leftMargin=2 * cm,
                      rightMargin=2 * cm, topMargin=2 * cm,
                      bottomMargin=2 * cm,
                      title=f"{cfg['module_label']} {data.module_name}").build(story)


def check_empty_pdfs(folder_path: str | Path) -> list[Path]:
    folder = Path(folder_path)
    empty_pdfs = []

    expected_fields = [
        "code",
        "ects",
        "coefficient",
        "volume horaire",
        "resume",
        "prerequis",
        "methode et organisation pedagogique",
        "evaluation"
    ]

    for pdf_path in folder.rglob("*.pdf"):
        reader = PdfReader(pdf_path)

        text = "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        )

        lines = {
            norm(line).strip()
            for line in text.splitlines()
        }

        has_content = any(
            field in lines
            for field in expected_fields
        )

        if not has_content:
            empty_pdfs.append(pdf_path)
            print(f"{pdf_path.name}: Empty")
        else:
            print(f"{pdf_path.name}: Not empty")

    return empty_pdfs


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("pdfs", nargs="*",
                    help="guide(s) PDF et/ou dossier(s) contenant des PDF "
                         "(par défaut : INPUT_DIR s'il existe, "
                         "sinon le dossier courant)")
    ap.add_argument("-o", "--output", help="PDF de sortie (un seul fichier d'entrée)")
    ap.add_argument("--outdir", default=OUTPUT_DIR,
                    help=f"dossier de sortie (défaut : {OUTPUT_DIR})")
    ap.add_argument("--lang", choices=LANGS, default="fr",
                    help="partie du guide à lire (fr par défaut)")
    ap.add_argument("--json", action="store_true", help="écrit aussi un .json")
    a = ap.parse_args()
    if not a.pdfs:
        a.pdfs = [INPUT_DIR] if Path(INPUT_DIR).is_dir() else ["."]
    # parcours (affiche l'arborescence) puis liste des PDF à traiter
    sources = []
    for p in a.pdfs:
        sources += list_sources(extract_pdf(p))
    # on ignore les synthèses générées lors d'une exécution précédente
    out_root = Path(a.outdir).resolve()
    sources = [x for x in dict.fromkeys(sources)
               if not x.endswith("_synthese.pdf")
               and out_root not in Path(x).resolve().parents]
    if not sources:
        print("\nAucun PDF trouvé dans : " + ", ".join(a.pdfs) +
              "\n-> donnez un chemin (python document_parser.py chemin/vers/guide.pdf)"
              "\n   ou placez vos PDF dans le dossier « " + INPUT_DIR + " »"
              " (ou modifiez INPUT_DIR en haut du fichier).")
        return
    if a.output and len(sources) > 1:
        ap.error("-o n'est utilisable qu'avec un seul PDF")

    for p in sources:
        try:
            data = extract(p, a.lang)
            if not data.subjects:
                print(f"WARNING: No subjects extracted from {p}")
                continue
            if a.output:
                out = Path(a.output)
            else:
                out = Path(a.outdir) / (Path(p).stem + "_synthese.pdf")
            out.parent.mkdir(parents=True, exist_ok=True)
            build_pdf(data, out, a.lang)
            if a.json:
                out.with_suffix(".json").write_text(
                    data.model_dump_json(indent=2), encoding="utf-8")
            print(f"{p} -> {out}  ({len(data.subjects)} matière(s))")
        except Exception as exc:
            print(f"ERROR processing {p}: {exc}")


if __name__ == "__main__":
    main()