# Manual RAG

Answers questions about long technical manuals and cites the exact page for each claim.

Built for a 558-page aviation operations manual. The manual, the questions and the answers are confidential and are not included. Bring your own PDF, DOCX, PPTX, XLSX or text files.

## Result

Three retrieval strategies were benchmarked on 14 labelled questions and scored by cited page. ReAct won:

| Metric | Value | Pages |
| --- | --- | --- |
| Precision, repeated citations counted once | 86.4% | 19 of 22 |
| Recall | 67.9% | 19 of 28 |

It is a small set and the prompt was tuned on it, so read these as development numbers. [Evaluation](docs/evaluation.md) has the comparison and its limits.

## How it works

```mermaid
flowchart LR
    Q[Question] --> S{Strategy}
    S --> R[ReAct: native tool calls]
    S --> T[Structured: one parsed step at a time]
    S --> C[Codegen: model writes solve]
    R & T & C --> D[DocumentStore: search, read pages]
    D --> A[Answer with path, page, quote]
    A --> E[Page precision and recall]
```

- **Search instead of embeddings.** The model searches for short terms, reads the pages and tries synonyms. Page numbers come from the file, so there are no chunks to map back.
- **One access layer.** All strategies use `DocumentStore`. It rejects paths outside the document folder, because the paths come from a model. Generated code can bypass it, see Limits.
- **Errors go back to the model.** A bad path or page range is returned as a tool error the agent can correct, not replaced with a nearby page.

## Run

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run manual-rag search "fuel policy" --docs ./manuals
```

Search needs no API key. The commands below need `OPENAI_API_KEY`:

```sh
uv run manual-rag ask "When must fuel be checked?" --docs ./manuals
uv run manual-rag eval questions.jsonl --docs ./manuals --strategy react
```

Each line of `questions.jsonl` looks like `{"question": "...", "expected_pages": [12, 13]}`. With several documents, add `"path": "manual.pdf"`, so a page of the wrong document does not count.

```sh
uv run pytest
```

Tests use generated documents and a scripted model, so they run offline.

## Limits

- Scanned PDFs need OCR first.
- Search is literal. A question whose wording never appears in the manual depends on the model guessing a synonym.
- The codegen strategy runs generated Python in the same process, with no sandbox. It can read any file and environment variable, so use it only with trusted documents and questions.
- Page scoring does not check the wording of the answer.
