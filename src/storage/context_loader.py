"""Chargement du CV et des documents de contexte depuis un dossier local.

Formats supportes : Markdown (.md, lu tel quel) et Word (.docx, texte des
paragraphes extrait via python-docx). Pas de tableaux/mise en forme complexe -
pour un CV ou des notes de preparation, le texte des paragraphes suffit.
"""
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def _read_markdown(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _read_docx(path: Path) -> str:
    from docx import Document  # import tardif : n'est requis que si un .docx est present

    document = Document(path)
    return "\n".join(p.text for p in document.paragraphs if p.text.strip())


_READERS = {".md": _read_markdown, ".docx": _read_docx}


def load_context(documents_dir: Path) -> str:
    documents_dir = Path(documents_dir).expanduser()
    if not documents_dir.exists():
        return ""

    parts = []
    paths = sorted(p for p in documents_dir.glob("**/*") if p.suffix.lower() in _READERS)
    for path in paths:
        try:
            text = _READERS[path.suffix.lower()](path)
        except Exception:
            logger.exception("Impossible de lire le document %s, il sera ignore", path)
            continue
        if text.strip():
            parts.append(f"### {path.relative_to(documents_dir)}\n\n{text}")
    return "\n\n---\n\n".join(parts)
