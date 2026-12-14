"""Load the synthetic Markdown help-centre documents into the local knowledge store.

Run from the repository root:
    python -m backend.scripts.seed_knowledge
"""
import os
from pathlib import Path

from backend.app.knowledge import ingest_document

DOCUMENTS_DIR = Path(__file__).resolve().parents[2] / "knowledge_base" / "sample_documents"


def main() -> None:
    for path in sorted(DOCUMENTS_DIR.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        title = next(
            (line.removeprefix("# ").strip() for line in content.splitlines() if line.startswith("# ")),
            path.stem.replace("_", " ").title(),
        )
        category = next(
            (line.removeprefix("Category:").strip() for line in content.splitlines() if line.startswith("Category:")),
            "general",
        )
        result = ingest_document(
            title=title,
            source=f"sample_documents/{path.name}",
            category=category,
            content=content,
            tenant_id=os.getenv("TRIAGEPILOT_SEED_TENANT_ID", "legacy"),
        )
        print(f"Loaded {result['title']}: {result['chunk_count']} chunks ({result['document_id']})")


if __name__ == "__main__":
    main()
