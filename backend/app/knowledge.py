"""Local, deterministic knowledge-base ingestion and retrieval.

This baseline uses transparent lexical overlap so retrieval can be tested without
an embedding provider. The interface is intentionally small and can later be
replaced or augmented with vector search.
"""
import re
from uuid import uuid4

from .database import get_connection, initialize_database

TOKEN_RE = re.compile(r"[a-z0-9']+", re.IGNORECASE)


def tokenize(text: str) -> set[str]:
    return {token.lower() for token in TOKEN_RE.findall(text) if len(token) > 1}


def split_into_chunks(text: str, max_chars: int = 700) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    chunks: list[str] = []
    for paragraph in paragraphs:
        while len(paragraph) > max_chars:
            boundary = paragraph.rfind(" ", 0, max_chars)
            if boundary < max_chars // 2:
                boundary = max_chars
            chunks.append(paragraph[:boundary].strip())
            paragraph = paragraph[boundary:].strip()
        if paragraph:
            chunks.append(paragraph)
    return chunks


def ingest_document(title: str, content: str, source: str, category: str = "general", tenant_id: str = "legacy") -> dict:
    initialize_database()
    document_id = str(uuid4())
    chunks = split_into_chunks(content)
    if not chunks:
        raise ValueError("Document content must contain searchable text")
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO knowledge_documents (document_id, tenant_id, title, source, category) VALUES (?, ?, ?, ?, ?)",
            (document_id, tenant_id, title, source, category),
        )
        for index, chunk in enumerate(chunks):
            connection.execute(
                """INSERT INTO knowledge_chunks
                   (chunk_id, document_id, chunk_index, content)
                   VALUES (?, ?, ?, ?)""",
                (str(uuid4()), document_id, index, chunk),
            )
    return {"document_id": document_id, "title": title, "source": source, "chunk_count": len(chunks)}


def search_knowledge(query: str, limit: int = 5, tenant_id: str = "legacy") -> list[dict]:
    initialize_database()
    query_terms = tokenize(query)
    if not query_terms:
        return []
    with get_connection() as connection:
        rows = connection.execute(
            """SELECT c.chunk_id, c.content, d.document_id, d.title, d.source, d.category
               FROM knowledge_chunks c
               JOIN knowledge_documents d ON d.document_id = c.document_id
               WHERE d.tenant_id = ?""", (tenant_id,)
        ).fetchall()
    ranked = []
    for row in rows:
        content_terms = tokenize(row["content"])
        overlap = query_terms & content_terms
        if not overlap:
            continue
        # Normalized overlap rewards relevant terms without pretending to be semantic similarity.
        score = len(overlap) / len(query_terms)
        ranked.append({
            "chunk_id": row["chunk_id"],
            "document_id": row["document_id"],
            "title": row["title"],
            "source": row["source"],
            "category": row["category"],
            "content": row["content"],
            "score": round(score, 4),
            "matched_terms": sorted(overlap),
        })
    ranked.sort(key=lambda item: (-item["score"], item["title"], item["chunk_id"]))
    return ranked[:limit]
