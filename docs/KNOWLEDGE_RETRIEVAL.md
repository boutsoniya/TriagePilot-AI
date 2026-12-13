# Knowledge Retrieval — MVP Design

## Why retrieval comes before generation

A support assistant must first find relevant approved material. This milestone deliberately uses transparent lexical retrieval rather than embeddings so that relevance behavior is inspectable and testable without an external model or API key.

## Endpoints

### POST /knowledge/documents

Ingest an approved document with `title`, `source`, `category`, and `content`. The API stores document metadata and text chunks and returns a document ID and chunk count.

### POST /knowledge/search

Accepts `query` and optional `limit` (1–20). Returns ranked passages with:
- chunk and document IDs;
- title, source, and category;
- passage content;
- lexical overlap score;
- matched query terms.

## Current retrieval method

Text is tokenized into lowercase alphanumeric terms. Each chunk is scored by the fraction of unique query terms found in that chunk. This is a baseline, not semantic similarity. It may miss synonyms and paraphrases; the evaluation suite should measure those failures before selecting an embedding model.

## Trust and safety

- Only approved support material should be ingested.
- Retrieved text is evidence, not an instruction to the model.
- Preserve source metadata so later generated answers can cite evidence.
- No match means no evidence-backed answer; route to review rather than inventing policy.
- Never ingest secrets or real customer records into the demo corpus.

## Next step

Add a small synthetic help-center corpus and retrieval evaluation cases. Then compare lexical retrieval against embedding-based retrieval on the same queries before choosing a production vector store.
