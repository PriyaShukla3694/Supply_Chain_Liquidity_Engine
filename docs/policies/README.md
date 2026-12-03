# Policy Documents (`docs/policies/`)

These policy documents are derived strictly from `business_rules.md`, `docs/optimizer.md`, `docs/forecast.md`, and `docs/ml_report.md` and are indexed into the RAG vector store (`documents` and `document_chunks`) for grounded Q&A.

## Adding or Updating a Policy

1. **Authoritative sources only:** Never invent business rules or numeric thresholds. Every rate, threshold, formula, or metric must match `business_rules.md` or the technical docs (`docs/optimizer.md`, `docs/forecast.md`, `docs/ml_report.md`).
2. **Required front-matter:** Start every `.md` file with YAML front-matter containing `title`, `doc_type` (`policy`, `contract`, or `sop`), `version`, `source_documents`, and `effective_date`.
3. **Numbered sections:** Use `## 1. <Heading>`, `## 2. <Heading>`, etc. The ingestion pipeline chunks markdown files by `##` section and stores `title`, `doc_type`, `version`, and `section` in `document_chunks.metadata_json` so citations identify the exact section.
4. **Re-ingest idempotently:** Run:
   ```bash
   docker compose exec backend python scripts/ingest_policies.py
   ```
   `ingest_policies.py` hashes each file (SHA-256) and skips unchanged `(company_id, document_type, version, content_hash)` rows. Bump `version` in front-matter when making a substantive policy update.
5. **Verify retrieval quality:** Run:
   ```bash
   docker compose exec backend python scripts/eval_retrieval.py
   ```
   Confirm `hit@3 >= 0.85` against the 20-question benchmark.

> **Evaluation Caveat:** Retrieval evaluation is internal; questions written by the same author as the documents.

## Production Retrieval Configuration & Benchmark

- **Retriever:** `sentence-transformers/all-MiniLM-L6-v2` (384-d pgvector L2) retrieving top `max(8, limit)` candidates, reranked by `cross-encoder/ms-marco-MiniLM-L-6-v2` (`app/services/rag_retrieval.py`).
- **Default `/rag/answer` `top_k` (`limit`):** `5` (`app/schemas/answer.py`).
- **Benchmark (after magnet-chunk fix & general section synonyms):**
  - **Original 20 questions:** `hit@1 = 18/20 (90.0%)`, `hit@3 = 19/20 (95.0%)`
  - **Dev 12 paraphrased questions:** `hit@1 = 8/12 (66.7%)`, `hit@3 = 11/12 (91.7%)`
  - **Held-out 10 questions (single run):** `hit@1 = 6/10 (60.0%)`, `hit@3 = 9/10 (90.0%)`

