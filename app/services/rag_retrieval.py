
"""RAG Retrieval Service.

Retrieves the most relevant document chunks for a user query using pgvector
similarity search while enforcing tenant isolation and active-document rules.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Float
from sqlalchemy.orm import Session

from app.services.rag_ingestion import ALLOWED_DOCUMENT_TYPES, _get_embedding_model
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.user import User


logger = logging.getLogger(__name__)

RERANKER_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RERANK_CANDIDATE_K = 8


@lru_cache(maxsize=1)
def _get_reranker() -> Any:
    """Lazily load CrossEncoder reranker; log WARNING and return None if unavailable."""
    try:
        from sentence_transformers import CrossEncoder
        return CrossEncoder(RERANKER_MODEL_NAME)
    except Exception as exc:
        logger.warning(
            "CrossEncoder '%s' failed to load (%s); falling back to vector_only retrieval.",
            RERANKER_MODEL_NAME,
            exc,
        )
        return None


def get_retrieval_mode() -> str:
    """Return 'reranked' when CrossEncoder is available, else 'vector_only'."""
    return "reranked" if _get_reranker() is not None else "vector_only"


def _rerank_results(
    query: str,
    results: list[dict[str, Any]],
    limit: int,
) -> tuple[list[dict[str, Any]], str]:
    if not results:
        reranker = _get_reranker()
        return [], ("reranked" if reranker is not None else "vector_only")
    reranker = _get_reranker()
    if reranker is None:
        return results[:limit], "vector_only"
    try:
        pairs = [(query, str(r.get("chunk_text") or "")) for r in results]
        scores = reranker.predict(pairs)
        enriched = []
        for score, item in sorted(zip(scores, results), key=lambda x: float(x[0]), reverse=True):
            copy_item = dict(item)
            copy_item["rerank_score"] = float(score)
            enriched.append(copy_item)
        return enriched[:limit], "reranked"
    except Exception as exc:
        logger.warning("CrossEncoder rerank failed (%s); returning vector_only order.", exc)
        return results[:limit], "vector_only"


def _validate_query(query: str) -> str:
    """Validate the incoming query string."""
    if not isinstance(query, str) or not query.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Query must be a non-empty string.",
        )

    query = query.strip()

    if len(query) > 2000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Query exceeds maximum length of 2,000 characters.",
        )

    return query


def _validate_user(user: User) -> int:
    """Ensure the user belongs to a company."""
    company_id = getattr(user, "company_id", None)

    if company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to a company and cannot perform retrieval.",
        )

    return int(company_id)


def _validate_limit(limit: int) -> int:
    """Validate the retrieval result limit."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Limit must be an integer between 1 and 10.",
        )

    return limit


def retrieve_chunks_with_mode(
    query: str,
    db: Session,
    user: User,
    limit: int = 5,
    doc_type: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Retrieve the nearest document chunks and return (chunks, retrieval_mode)."""
    query = _validate_query(query)
    company_id = _validate_user(user)
    limit = _validate_limit(limit)
    if doc_type is not None and doc_type not in ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="doc_type must be one of: policy, contract, sop.",
        )

    # Generate the query embedding.
    try:
        model = _get_embedding_model()
        query_vec_np = model.encode(
            [query],
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )[0]
        query_vec = query_vec_np.tolist()

    except Exception as exc:
        logger.exception("Failed to generate RAG query embedding")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to process the retrieval query at this time.",
        ) from exc

    if len(query_vec) != 384:
        logger.error(
            "RAG embedding dimension mismatch: expected 384, got %d",
            len(query_vec),
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Query embedding dimension mismatch.",
        )

    # pgvector <-> calculates Euclidean distance.
    distance_expr = DocumentChunk.embedding.op(
    "<->",
    return_type=Float,
)(query_vec)

    try:
        # Select individual fields rather than the full ORM entity.
        # This avoids loading the embedding column into the ORM result.
        stmt = (
            db.query(
                DocumentChunk.id,
                DocumentChunk.chunk_index,
                DocumentChunk.chunk_text,
                DocumentChunk.metadata_json,
                distance_expr.label("distance"),
                Document.document_name,
                Document.document_type,
                Document.version,
            )
            .join(
                Document,
                Document.id == DocumentChunk.document_id,
            )
            .filter(
                Document.company_id == company_id,
                Document.active_status.is_(True),
                DocumentChunk.embedding.is_not(None),
            )
        )
        if doc_type is not None:
            stmt = stmt.filter(Document.document_type == doc_type)
        candidate_limit = max(RERANK_CANDIDATE_K, limit)
        stmt = stmt.order_by(distance_expr.asc()).limit(candidate_limit)

        rows = stmt.all()

    except Exception as exc:
        logger.exception("RAG retrieval database query failed")

        try:
            db.rollback()
        except Exception:
            logger.exception("Database rollback failed after RAG retrieval error")

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to retrieve documents at this time.",
        ) from exc

    results: list[dict[str, Any]] = []

    for row in rows:
        raw_meta = getattr(row, "metadata_json", None)
        meta = raw_meta if isinstance(raw_meta, dict) else {}
        results.append(
            {
                "document_name": row.document_name,
                "document_type": row.document_type,
                "version": row.version,
                "title": meta.get("title"),
                "section": meta.get("section"),
                "chunk_index": row.chunk_index,
                "chunk_text": row.chunk_text,
                "distance": float(row.distance),
            }
        )

    return _rerank_results(query, results, limit)


def retrieve_chunks(
    query: str,
    db: Session,
    user: User,
    limit: int = 5,
    doc_type: str | None = None,
) -> list[dict[str, Any]]:
    """Retrieve the nearest document chunks for the user's company."""
    chunks, _ = retrieve_chunks_with_mode(
        query=query,
        db=db,
        user=user,
        limit=limit,
        doc_type=doc_type,
    )
    return chunks
