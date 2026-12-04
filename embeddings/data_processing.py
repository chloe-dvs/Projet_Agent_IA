"""Extract, clean, and embed PDF passages for the academic index."""

import re
import unicodedata
from pathlib import Path

import requests
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader


def extract_pdf(pdf_path: str | Path) -> list[dict]:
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


def clean_pages(pages: list[dict]) -> list[dict]:
    """Normalize Unicode and whitespace while preserving paragraph breaks."""
    cleaned_pages = []
    for page in pages:
        text = unicodedata.normalize("NFC", page["text"])
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"[^\S\n]+", " ", text)
        text = "\n".join(line.strip() for line in text.split("\n"))
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        cleaned_pages.append({**page, "text": text})
    return cleaned_pages


def generate_embeddings(
    pages: list[dict],
    *,
    module_id: str,
    module_name: str,
    model: str = "nomic-embed-text",
    ollama_url: str = "http://localhost:11434",
) -> list[dict]:
    """Split pages and embed each passage with its module name as context."""
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
    passages = []
    for page in pages:
        for chunk in splitter.split_text(page["text"]):
            passages.append(
                {
                    "document": chunk,
                    "metadata": {
                        "module_id": module_id,
                        "module_name": module_name,
                        "source": page["source"],
                        "page": page["page"],
                    },
                }
            )

    if not passages:
        raise ValueError("No extractable text found. Check whether the PDF needs OCR.")

    response = requests.post(
        f"{ollama_url.rstrip('/')}/api/embed",
        json={
            "model": model,
            "input": [
                f"Module: {module_name}\n\n{passage['document']}"
                for passage in passages
            ],
            "truncate": False,
        },
        timeout=120,
    )
    response.raise_for_status()
    embeddings = response.json()["embeddings"]
    for passage, embedding in zip(passages, embeddings, strict=True):
        passage["embedding"] = embedding

    return passages

extract_pdf("../data")
