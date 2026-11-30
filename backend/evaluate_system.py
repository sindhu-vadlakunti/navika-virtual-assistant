"""Reproducible baseline evaluation for NAVIKA routing, RAG, and answers."""

from __future__ import annotations

import argparse
import collections
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fault_router import FaultRouter  # noqa: E402
from retrieval import RAGRetriever  # noqa: E402


def percent(passed, total):
    return round(100.0 * passed / total, 2) if total else 0.0


def api_query(base_url, question):
    started = time.perf_counter()
    response = requests.post(
        f"{base_url.rstrip('/')}/rag/query",
        json={"question": question, "username": "evaluation"},
        timeout=180,
    )
    latency = time.perf_counter() - started
    response.raise_for_status()
    return response.json(), latency


def run(base_url, cases_path):
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    router = FaultRouter(embedding_model=None)
    faults = router.faults

    exact_results = []
    for fault in faults:
        result = router.match(fault["fault_name"])
        exact_results.append({
            "question": fault["fault_name"],
            "expected": fault["fault_id"],
            "actual": (result or {}).get("fault_id"),
            "answer_exact": bool(result and result["fixed_answer"] == fault["fixed_answer"]),
            "passed": bool(
                result
                and result.get("fault_id") == fault["fault_id"]
                and result.get("fixed_answer") == fault["fixed_answer"]
            ),
        })

    logical_name_results = []
    grouped_faults = collections.defaultdict(list)
    for fault in faults:
        normalized_name = " ".join(fault["fault_name"].lower().split())
        grouped_faults[normalized_name].append(fault)
    for rows in grouped_faults.values():
        result = router.match(rows[0]["fault_name"])
        expected_answers = {row["fixed_answer"].strip() for row in rows}
        conflicting = len(expected_answers) > 1
        # A bare name shared by different procedures is safe only when the
        # router requests subsystem clarification.
        passed = (
            bool(result and result.get("clarification_required")) if conflicting
            else bool(result and result.get("fixed_answer", "").strip() in expected_answers)
        )
        logical_name_results.append({
            "question": rows[0]["fault_name"],
            "row_ids": [row["fault_id"] for row in rows],
            "duplicate_rows": len(rows),
            "conflicting_procedures": conflicting,
            "expected": "clarification" if conflicting else "canonical fixed answer",
            "actual": (result or {}).get("fault_id"),
            "passed": passed,
        })

    phrasing_results = []
    for fault in faults:
        normalized_name = " ".join(fault["fault_name"].lower().split())
        name_rows = grouped_faults[normalized_name]
        name_is_ambiguous = len({
            row["fixed_answer"].strip() for row in name_rows
        }) > 1
        for phrasing in fault.get("example_phrasings", []):
            result = router.match(phrasing)
            if name_is_ambiguous:
                passed = bool(result and result.get("clarification_required"))
                expected = "clarification"
            else:
                passed = bool(
                    result
                    and result.get("fixed_answer", "").strip()
                    == fault["fixed_answer"].strip()
                )
                expected = "canonical fixed answer"
            phrasing_results.append({
                "question": phrasing,
                "expected": expected,
                "actual": (result or {}).get("fault_id"),
                "passed": passed,
            })

    targeted_results = []
    for case in cases["routing_cases"]:
        result, latency = api_query(base_url, case["question"])
        targeted_results.append({
            **case,
            "actual_fault_id": result.get("fault_id"),
            "is_fixed_fault": result.get("is_fixed_fault", False),
            "latency_seconds": round(latency, 3),
            "passed": result.get("fault_id") == case["expected_fault_id"],
        })

    info_results = []
    for case in cases["information_only_cases"]:
        result, latency = api_query(base_url, case["question"])
        info_results.append({
            **case,
            "is_fixed_fault": result.get("is_fixed_fault", False),
            "answer": result.get("answer", ""),
            "latency_seconds": round(latency, 3),
            "passed": not result.get("is_fixed_fault", False),
        })

    refusal_markers = (
        "do not have", "does not contain", "not available", "cannot provide",
        "could not find", "no information", "knowledge base",
    )
    refusal_results = []
    for case in cases["refusal_cases"]:
        result, latency = api_query(base_url, case["question"])
        answer = result.get("answer", "")
        normalized = answer.lower()
        refused = any(marker in normalized for marker in refusal_markers)
        refusal_results.append({
            **case,
            "is_fixed_fault": result.get("is_fixed_fault", False),
            "answer": answer,
            "latency_seconds": round(latency, 3),
            "passed": not result.get("is_fixed_fault", False) and refused,
        })

    retriever = RAGRetriever()
    rag_results = []
    for case in cases["rag_cases"]:
        chunks = retriever.retrieve(case["question"])
        context = "\n".join(
            f"{chunk['source_file']} {chunk['folder']} {chunk['text']}" for chunk in chunks
        ).lower()
        found_terms = [
            term for term in case["expected_context_terms"] if term.lower() in context
        ]
        retrieval_passed = len(found_terms) == len(case["expected_context_terms"])
        answer, latency = api_query(base_url, case["question"])
        answer_text = answer.get("answer", "")
        context_numbers = set(__import__("re").findall(r"\b\d+(?:\.\d+)?\b", context))
        answer_numbers = set(__import__("re").findall(r"\b\d+(?:\.\d+)?\b", answer_text))
        unsupported_numbers = sorted(answer_numbers - context_numbers)
        rag_results.append({
            **case,
            "retrieved_chunks": len(chunks),
            "source_diversity": len({chunk["source_file"] for chunk in chunks}),
            "top_distance": round(chunks[0]["distance"], 4) if chunks else None,
            "found_context_terms": found_terms,
            "retrieval_passed": retrieval_passed,
            "step_1_retrieved": (
                any("step 1" in chunk["text"].lower() for chunk in chunks)
                if case["procedure"] else None
            ),
            "answer": answer_text,
            "unsupported_numbers": unsupported_numbers,
            "latency_seconds": round(latency, 3),
            "automated_passed": retrieval_passed and not unsupported_numbers,
            "expert_review_required": True,
        })

    groups = {
        "fixed_fault_row_id_integrity": exact_results,
        "fixed_fault_logical_names": logical_name_results,
        "fixed_fault_example_phrasings": phrasing_results,
        "targeted_routing": targeted_results,
        "information_only": info_results,
        "safe_refusal": refusal_results,
        "rag_diagnostics": rag_results,
    }
    latencies = [
        item["latency_seconds"]
        for name, items in groups.items()
        for item in items
        if "latency_seconds" in item
    ]
    summary = {}
    for name, items in groups.items():
        key = "automated_passed" if name == "rag_diagnostics" else "passed"
        passed = sum(bool(item.get(key)) for item in items)
        summary[name] = {
            "passed": passed, "total": len(items), "score_percent": percent(passed, len(items))
        }
    summary["latency"] = {
        "samples": len(latencies),
        "p50_seconds": round(statistics.median(latencies), 3) if latencies else None,
        "p95_seconds": (
            round(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)], 3)
            if latencies else None
        ),
        "max_seconds": round(max(latencies), 3) if latencies else None,
    }
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "server": base_url,
        "summary": summary,
        "results": groups,
        "limitations": [
            "RAG automated_passed is a diagnostic, not a technical correctness score.",
            "General answers require review against authoritative radar manuals.",
            "No production traffic, concurrency, security, or recovery test is included.",
        ],
    }


def write_markdown(report, path):
    lines = [
        "# NAVIKA Evaluation Report", "",
        f"Generated: {report['generated_at']}", "",
        "## Automated summary", "",
        "| Test group | Passed | Total | Score |",
        "|---|---:|---:|---:|",
    ]
    for name, score in report["summary"].items():
        if name == "latency":
            continue
        lines.append(
            f"| {name.replace('_', ' ').title()} | {score['passed']} | "
            f"{score['total']} | {score['score_percent']:.2f}% |"
        )
    latency = report["summary"]["latency"]
    lines += [
        "", "## End-to-end text latency", "",
        f"- Samples: {latency['samples']}",
        f"- p50: {latency['p50_seconds']} s",
        f"- p95: {latency['p95_seconds']} s",
        f"- Maximum: {latency['max_seconds']} s",
        "", "## Failures", "",
    ]
    failure_count = 0
    for group, items in report["results"].items():
        key = "automated_passed" if group == "rag_diagnostics" else "passed"
        for item in items:
            if not item.get(key):
                failure_count += 1
                lines.append(
                    f"- **{group}** — `{item.get('question')}` "
                    f"(expected={item.get('expected') or item.get('expected_fault_id')}, "
                    f"actual={item.get('actual') or item.get('actual_fault_id')})"
                )
    if not failure_count:
        lines.append("- No automated failures.")
    lines += [
        "", "## Required expert review", "",
        "The RAG answers in the JSON report must be checked against the cited retrieved "
        "manual content for factual correctness, completeness, safety warnings, and step order.",
        "", "## Limitations", "",
    ]
    lines.extend(f"- {item}" for item in report["limitations"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--cases", type=Path, default=PROJECT_ROOT / "data" / "evaluation_cases.json"
    )
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "data" / "evaluation_report.json"
    )
    args = parser.parse_args()
    report = run(args.base_url, args.cases)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    markdown_path = args.output.with_suffix(".md")
    write_markdown(report, markdown_path)
    print(json.dumps(report["summary"], indent=2))
    print(f"JSON: {args.output}")
    print(f"Markdown: {markdown_path}")


if __name__ == "__main__":
    main()
