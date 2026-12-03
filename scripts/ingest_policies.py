"""Idempotently ingest policy markdown documents from docs/policies/ into the RAG store."""

from datetime import date
import hashlib
import os
from pathlib import Path
import sys
from typing import Optional

from sqlalchemy.orm import Session

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.models.company import Company
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.user import User
from app.services.rag_ingestion import ingest_document, parse_markdown_frontmatter


def ingest_policies_dir(
    db: Session,
    *,
    company_id: int,
    policies_dir: Path,
    uploaded_by: Optional[int] = None,
) -> dict[str, int]:
    """Ingest all *.md policy files (excluding README.md) idempotently by content_hash."""
    created_docs = 0
    created_chunks = 0
    skipped_docs = 0

    for md_path in sorted(policies_dir.glob("*.md")):
        if md_path.name.lower() == "readme.md":
            continue

        raw_bytes = md_path.read_bytes()
        content_hash = hashlib.sha256(raw_bytes).hexdigest()
        text = raw_bytes.decode("utf-8-sig")
        meta, _ = parse_markdown_frontmatter(text)

        doc_type = str(meta.get("doc_type") or "policy")
        version = str(meta.get("version") or "1.0")
        doc_title = str(meta["title"]) if meta.get("title") else md_path.stem
        eff_date = None
        if meta.get("effective_date"):
            try:
                eff_date = date.fromisoformat(str(meta["effective_date"]))
            except ValueError:
                eff_date = None

        existing = (
            db.query(Document)
            .filter(
                Document.company_id == company_id,
                Document.document_type == doc_type,
                Document.version == version,
                Document.content_hash == content_hash,
            )
            .first()
        )
        if existing is not None:
            skipped_docs += 1
            print(f"SKIP {md_path.name} (already ingested id={existing.id})")
            continue

        # Deactivate prior versions of the same document so only the newest version is retrieved.
        prior_docs = (
            db.query(Document)
            .filter(
                Document.company_id == company_id,
                Document.document_name == md_path.name,
                Document.document_type == doc_type,
                Document.active_status.is_(True),
            )
            .all()
        )
        deactivated = 0
        for p in prior_docs:
            p.active_status = False
            deactivated += 1
        if deactivated:
            db.commit()

        doc = ingest_document(
            db=db,
            company_id=company_id,
            document_name=md_path.name,
            document_type=doc_type,
            content=raw_bytes,
            uploaded_by=uploaded_by,
            version=version,
            effective_date=eff_date,
            doc_title=doc_title,
        )
        chunk_count = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).count()
        created_docs += 1
        created_chunks += chunk_count
        print(
            f"INGESTED {md_path.name} (id={doc.id}, chunks={chunk_count}, version={version}, "
            f"deactivated_prior={deactivated})"
        )

    return {
        "created_docs": created_docs,
        "created_chunks": created_chunks,
        "skipped_docs": skipped_docs,
    }


def main() -> None:
    policies_dir = Path(__file__).resolve().parents[1] / "docs" / "policies"
    db = SessionLocal()
    try:
        company = db.query(Company).order_by(Company.id.asc()).first()
        if company is None:
            raise RuntimeError("No company found in database.")
        admin = db.query(User).filter(User.company_id == company.id, User.role == "admin").first()
        summary = ingest_policies_dir(
            db,
            company_id=company.id,
            policies_dir=policies_dir,
            uploaded_by=admin.id if admin else None,
        )
        print(
            f"Summary: created_docs={summary['created_docs']} "
            f"created_chunks={summary['created_chunks']} skipped_docs={summary['skipped_docs']}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
