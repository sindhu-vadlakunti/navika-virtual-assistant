# NAVIKA offline RAG evaluation

This package evaluates the real NAVIKA retriever (`backend/retrieval.py`) and,
optionally, the real local Ollama generator (`backend/generation.py`). It does
not call any cloud service and does not change the production answer path.

## Quick start

From the project root, with the Python environment active:

```powershell
.venv\Scripts\python evaluation\run_evaluation.py --generate-dataset --limit 20
```

The first command creates `evaluation/dataset/questions.json` from actual
Chroma records, runs retrieval, and writes timestamped JSON, CSV, Markdown and
SVG chart artefacts below `evaluation/results/` and `evaluation/reports/`.

To include answer generation and local LLM judging, make sure the local Ollama
model configured in `backend/generation.py` is running, then use:

```powershell
.venv\Scripts\python evaluation\run_evaluation.py --answers --judge --limit 20
```

## What is measured

Retrieval: Recall@1/3/5/10, precision@k, MRR, hit rate, ranking status and
latency. Gold evidence is matched by source filename, page/unit number and a
stored evidence excerpt. NAVIKA normally returns at most eight contexts; for
evaluation the same post-rerank pipeline is asked for up to ten contexts.

Answer evaluation is deliberately separate. The local judge sees only the
question, retrieved evidence, generated answer and dataset reference. It emits
strict JSON for faithfulness, context relevance, answer relevance, citation
support and hallucination risk. If Ollama is unavailable, judge results are
marked `unavailable` rather than guessed.

## Dataset and review

The supplied dataset is **auto-derived from the current vector database** and
is therefore evidence-grounded, not expert-certified RADAR truth. Each record
contains its source, page/unit, excerpt and expected answer. The runner creates
`expert_review.csv`; a RADAR SME must review source correctness, completeness,
safety and whether unanswerable cases are truly absent before acceptance.

`--compare pathA pathB` compares two prior JSON result files. Dataset version
and retriever/generator configuration are captured in every run.
