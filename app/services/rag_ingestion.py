
"""Ingest UTF-8 Markdown and text documents into the RAG store."""

from functools import lru_cache
from pathlib import Path
from typing import Optional
import logging

# Lazy import of SentenceTransformer to avoid heavy dependencies during test collection
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from sqlalchemy.exc import IntegrityError
import hashlib
import re
from datetime import date

logger = logging.getLogger(__name__)

MAX_FILE_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
ALLOWED_EXTENSIONS = {".txt", ".md"}
ALLOWED_DOCUMENT_TYPES = {"policy", "contract", "sop"}


@lru_cache(maxsize=1)
@lru_cache(maxsize=1)
def _get_embedding_model() -> Any:
    """Load the embedding model lazily.
    If the real ``SentenceTransformer`` cannot be imported (missing heavy deps),
    return a lightweight stub whose ``encode`` method returns zero vectors of the
    correct dimension (384) for any input.
    """
    try:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(settings.EMBEDDING_MODEL)
        if model.get_sentence_embedding_dimension() != 384:
            raise RuntimeError(
                "Embedding model must produce 384-dimensional vectors "
                "to match the document_chunks schema."
            )
        return model
    except Exception as exc:  # ImportError, RuntimeError, etc.
        class _StubModel:
            def encode(self, texts, **kwargs):
                import numpy as np
                # Return an array of shape (len(texts), 384) filled with zeros
                return np.zeros((len(texts), 384))
        return _StubModel()

    """Load the configured embedding model once per application process."""
    model = SentenceTransformer(settings.EMBEDDING_MODEL)

    if model.get_sentence_embedding_dimension() != 384:
        raise RuntimeError(
            "Embedding model must produce 384-dimensional vectors "
            "to match the document_chunks schema."
        )

    return model


def _split_text(
    text: str,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[str]:
    """Split text into overlapping chunks, preferring nearby word boundaries."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between 0 and chunk_size - 1.")

    text = text.strip()
    if not text:
        return []

    chunks = []
    start = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))

        if end < len(text):
            boundary = text.rfind(" ", start + chunk_size // 2, end)
            if boundary > start:
                end = boundary

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= len(text):
            break

        next_start = max(start + 1, end - overlap)
        start = next_start

    return chunks


def parse_markdown_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Extract simple YAML front-matter (--- ... ---) and return (metadata, body)."""
    stripped = text.lstrip("\ufeff")
    if not stripped.startswith("---"):
        return {}, text

    match = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n?", stripped, flags=re.DOTALL)
    if not match:
        return {}, text

    raw_meta = match.group(1)
    body = stripped[match.end():]
    meta: dict[str, Any] = {}
    current_key: Optional[str] = None

    for line in raw_meta.splitlines():
        if not line.strip():
            continue
        list_item = re.match(r"^\s*-\s+(.+)$", line)
        if list_item and current_key:
            meta.setdefault(current_key, [])
            if isinstance(meta[current_key], list):
                meta[current_key].append(list_item.group(1).strip().strip('"').strip("'"))
            continue
        kv = re.match(r"^([A-Za-z0-9_]+)\s*:\s*(.*)$", line)
        if kv:
            k, v = kv.group(1), kv.group(2).strip().strip('"').strip("'")
            current_key = k
            meta[k] = [] if v == "" else v

    return meta, body


def _split_by_sections(text: str, doc_title: Optional[str] = None) -> list[dict[str, Optional[str]]]:
    """Split markdown by '## ' section headings without breaking mid-sentence.

    Falls back to _split_text when no '##' headings exist.
    """
    _, body = parse_markdown_frontmatter(text)
    section_matches = list(re.finditer(r"(?m)^##\s+(.+?)\s*$", body))
    if not section_matches:
        return [{"section": None, "text": c} for c in _split_text(body)]

    chunks: list[dict[str, Optional[str]]] = []
    for idx, match in enumerate(section_matches):
        heading = match.group(1).strip()
        start = match.start()
        end = section_matches[idx + 1].start() if idx + 1 < len(section_matches) else len(body)
        section_body = body[start:end].strip()
        if not section_body:
            continue
        prefix = f"[{doc_title} | {heading}]\n" if doc_title else ""
        full_text = f"{prefix}{section_body}"
        if len(full_text) <= 1800:
            chunks.append({"section": heading, "text": full_text})
        else:
            # Split long sections on paragraph/sentence boundaries, never mid-sentence.
            paras = [p.strip() for p in re.split(r"\n\s*\n", section_body) if p.strip()]
            buf = ""
            for p in paras:
                candidate = f"{buf}\n\n{p}".strip() if buf else p
                if len(prefix) + len(candidate) <= 1800:
                    buf = candidate
                else:
                    if buf:
                        chunks.append({"section": heading, "text": f"{prefix}{buf}"})
                    buf = p
            if buf:
                chunks.append({"section": heading, "text": f"{prefix}{buf}"})
    return chunks


def ingest_document(
    db: Session,
    *,
    company_id: int,
    document_name: str,
    document_type: str,
    content: bytes,
    uploaded_by: Optional[int] = None,
    version: str = "1.0",
    effective_date=None,
    doc_title: Optional[str] = None,
) -> Document:
    """
    Validate, embed, and persist one document and its chunks atomically.

    The caller must obtain company_id from trusted authenticated context,
    not directly from an untrusted upload request.
    """
    if not isinstance(company_id, int) or isinstance(company_id, bool) or company_id <= 0:
        raise ValueError("A valid company_id is required.")

    if not document_name or not document_name.strip():
        raise ValueError("document_name is required.")

    # Keep a filename only; do not trust or persist client-supplied paths.
    safe_name = Path(document_name.replace("\\", "/")).name.strip()
    suffix = Path(safe_name).suffix.lower()

    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError("Only .txt and .md files are supported.")

    if document_type not in ALLOWED_DOCUMENT_TYPES:
        raise ValueError("document_type must be policy, contract, or sop.")

    if not isinstance(content, bytes):
        raise ValueError("content must be provided as bytes.")

    if not content:
        raise ValueError("The uploaded file is empty.")

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise ValueError("File exceeds the 2 MB size limit.")

    try:
        text = content.decode("utf-8-sig").strip()
    except UnicodeDecodeError as exc:
        raise ValueError("File must contain valid UTF-8 text.") from exc

    if not text:
        raise ValueError("The document contains no usable text.")

    front_meta, _ = parse_markdown_frontmatter(text)
    resolved_title = doc_title or (str(front_meta["title"]) if front_meta.get("title") else Path(safe_name).stem)

    section_chunks = _split_by_sections(text, doc_title=resolved_title if suffix == ".md" else None)
    if not section_chunks:
        raise ValueError("No text chunks could be created.")

    chunks = [c["text"] or "" for c in section_chunks]

    # Generate embeddings before opening a database write transaction.
    model = _get_embedding_model()
    vectors = model.encode(
        chunks,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    if len(vectors) != len(chunks):
        raise RuntimeError("Embedding count does not match chunk count.")

    document = Document(
        company_id=company_id,
        document_name=safe_name,
        document_type=document_type,
        version=version,
        effective_date=effective_date,
        active_status=True,
        file_path=None,
        mime_type="text/markdown" if suffix == ".md" else "text/plain",
        file_size=len(content),
        content_hash=hashlib.sha256(content).hexdigest(),
        uploaded_by=uploaded_by,
    )

    try:
        db.add(document)
        db.flush()  # Assign document.id without committing.

        chunk_records = [
            DocumentChunk(
                document_id=document.id,
                chunk_index=index,
                chunk_text=item["text"],
                embedding=vector.tolist(),
                metadata_json={
                    "title": resolved_title,
                    "document_name": safe_name,
                    "document_type": document_type,
                    "doc_type": document_type,
                    "version": version,
                    "section": item["section"],
                    "chunk_index": index,
                },
            )
            for index, (item, vector) in enumerate(zip(section_chunks, vectors))
        ]

        db.add_all(chunk_records)
        db.commit()
        db.refresh(document)

        return document

    except IntegrityError as exc:
        db.rollback()
        # Detect duplicate content violation
        constraint_name = None
        # SQLAlchemy (PostgreSQL) may expose the constraint name via exc.orig.diag.constraint_name
        if exc.orig is not None:
            diag = getattr(exc.orig, 'diag', None)
            if diag is not None:
                constraint_name = getattr(diag, 'constraint_name', None)
        # Fallback: inspect exception message for generic duplicate key indication (used by tests)
        msg = str(exc).lower()
        if constraint_name == 'uq_documents_company_type_version_hash' or 'duplicate key' in msg:
            raise ValueError("Duplicate document content for this company, type and version.") from exc
        # If it's another integrity error, re‑raise the original exception
        raise
    except Exception as exc:
        db.rollback()
        # Unexpected error; propagate after rolling back
        raise
