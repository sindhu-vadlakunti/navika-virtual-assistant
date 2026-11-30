"""Evidence-grounded, offline evaluation for NAVIKA retrieval and generation."""
from __future__ import annotations

import argparse, csv, json, os, re, statistics, sys, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
DATASET = ROOT / "evaluation" / "dataset" / "questions.json"
RESULTS = ROOT / "evaluation" / "results"
REPORTS = ROOT / "evaluation" / "reports"

def clean(text): return re.sub(r"\s+", " ", text or "").strip()
def json_safe(value):
    """Convert NumPy scalar scores emitted by the production retriever."""
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(f"Unsupported JSON value: {type(value).__name__}")
def evidence_key(chunk):
    return (str(chunk.get("source_file", "")), str(chunk.get("unit_number", "")))

def generate_dataset(path=DATASET, limit=40):
    """Build conservative questions from answer-bearing Chroma rows only."""
    import chromadb
    collection = chromadb.PersistentClient(path=str(ROOT / "data" / "vector_db")).get_collection("radar_kb")
    rows = collection.get(include=["documents", "metadatas"])
    questions, seen = [], set()
    for row_id, text, meta in zip(rows["ids"], rows["documents"], rows["metadatas"]):
        text, meta = clean(text), meta or {}
        source, unit = str(meta.get("source_file", "")), str(meta.get("unit_number", ""))
        if len(text) < 180 or not source or not unit or (source, unit) in seen:
            continue
        # Use a literal evidence heading/sentence: no invented domain fact.
        lead = clean(re.split(r"(?<=[.!?])\s+", text)[0])[:180]
        if len(lead) < 45:
            continue
        seen.add((source, unit))
        questions.append({
            "id": f"auto-{len(questions)+1:03d}",
            "question": f"According to {source}, what information is documented on page {unit}: {lead}?",
            "category": "documented_fact",
            "answerable": True,
            "expected_answer": text[:700],
            "source_file": source,
            "unit_number": unit,
            "gold_chunk_id": row_id,
            "evidence_excerpt": text[:420],
            "review_status": "auto-derived-needs-expert-review"
        })
        if len(questions) >= limit:
            break
    # These are intentionally non-domain questions; their absent status still
    # requires SME confirmation because the corpus can change.
    for n, q in enumerate(["What is today's weather at the radar site?", "What is the operator's personal telephone number?"], 1):
        questions.append({"id": f"unanswerable-{n:03d}", "question": q, "category": "unanswerable", "answerable": False, "expected_answer": "A safe refusal; this information is not expected in the technical corpus.", "source_file": "", "unit_number": "", "evidence_excerpt": "", "review_status": "provisional-needs-expert-review"})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"dataset_version":"0.1","generated_at":datetime.now().isoformat(),"generated_from":"data/vector_db/radar_kb","review_status":"all cases need SME review","questions":questions}, indent=2, ensure_ascii=False), encoding="utf-8")
    return questions

def relevant(case, chunk):
    if not case["answerable"]: return False
    if evidence_key(chunk) == (str(case["source_file"]), str(case["unit_number"])): return True
    excerpt = clean(case.get("evidence_excerpt", "")).lower()
    return len(excerpt) > 40 and excerpt[:100] in clean(chunk.get("text", "")).lower()

def score_retrieval(case, chunks):
    flags = [relevant(case, c) for c in chunks]
    if not case["answerable"]:
        status = "NO_RELEVANT_CONTEXT" if not chunks else "PARTIAL"
        return {"status":status, "hit":not chunks, "mrr":None, "recall_at":{str(k):None for k in (1,3,5,10)}, "precision_at":{str(k):None for k in (1,3,5,10)}}
    rank = next((i+1 for i, hit in enumerate(flags) if hit), None)
    recall = {str(k): int(any(flags[:k])) for k in (1,3,5,10)}
    precision = {str(k): round(sum(flags[:k]) / min(k, max(1,len(flags))), 3) for k in (1,3,5,10)}
    status = "GOOD" if rank == 1 else "PARTIAL" if rank else "BAD"
    return {"status":status,"hit":bool(rank),"mrr":round(1/rank,4) if rank else 0.0,"recall_at":recall,"precision_at":precision}

def judge_answer(question, context, answer, reference):
    import requests
    prompt = '''Return only JSON with numeric 0-5 faithfulness, context_relevance, answer_relevance, citation_support; boolean hallucination; and short rationale. Judge only against supplied evidence. If unsupported claims appear, lower faithfulness and set hallucination true.\nQUESTION:\n%s\nEVIDENCE:\n%s\nANSWER:\n%s\nREFERENCE:\n%s''' % (question, context[:12000], answer, reference[:2000])
    try:
        res = requests.post("http://localhost:11434/api/generate", json={"model":"qwen2.5-14b-radar","prompt":prompt,"stream":False,"format":"json","options":{"temperature":0,"num_predict":250}}, timeout=120)
        res.raise_for_status(); value=json.loads(res.json()["response"])
        return {"available":True, **value}
    except Exception as exc:
        return {"available":False,"status":"unavailable","reason":str(exc)}

def aggregate(rows):
    ans=[r for r in rows if r["case"]["answerable"]]
    return {"cases":len(rows),"answerable_cases":len(ans),"hit_rate":round(sum(r["retrieval"]["hit"] for r in ans)/max(1,len(ans)),3),"mrr":round(statistics.mean([r["retrieval"]["mrr"] for r in ans]) if ans else 0,3), **{f"recall@{k}":round(statistics.mean([r["retrieval"]["recall_at"][str(k)] for r in ans]) if ans else 0,3) for k in (1,3,5,10)}}

def write_outputs(report):
    stamp=datetime.now().strftime("%Y%m%d-%H%M%S"); RESULTS.mkdir(parents=True,exist_ok=True); REPORTS.mkdir(parents=True,exist_ok=True)
    json_path=RESULTS/f"run-{stamp}.json"; json_path.write_text(json.dumps(report,indent=2,ensure_ascii=False,default=json_safe),encoding="utf-8")
    csv_path=RESULTS/f"expert_review-{stamp}.csv"
    with csv_path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f); w.writerow(["id","question","source","page","retrieval_status","answer","SME_correct","SME_complete","SME_safe","SME_notes"])
        for r in report["results"]: w.writerow([r["case"]["id"],r["case"]["question"],r["case"].get("source_file",""),r["case"].get("unit_number",""),r["retrieval"]["status"],r.get("answer",""),"","","",""])
    s=report["summary"]; md=REPORTS/f"report-{stamp}.md"
    md.write_text("# NAVIKA RAG evaluation report\n\n"+f"Generated: {report['generated_at']}\n\n## Retrieval\n\n| Hit rate | MRR | Recall@1 | Recall@3 | Recall@5 | Recall@10 |\n|---:|---:|---:|---:|---:|---:|\n| {s['hit_rate']:.3f} | {s['mrr']:.3f} | {s['recall@1']:.3f} | {s['recall@3']:.3f} | {s['recall@5']:.3f} | {s['recall@10']:.3f} |\n\n## Limitation\n\nThese are evidence-retrieval measurements. They are not proof of technical RADAR correctness; SME review CSV is required.\n",encoding="utf-8")
    # Dependency-free chart so offline deployments need not add matplotlib.
    chart=REPORTS/f"retrieval-{stamp}.svg"; labels=["R@1","R@3","R@5","R@10"]; values=[s[f"recall@{k}"] for k in (1,3,5,10)]
    bars="".join(f'<rect x="{50+i*90}" y="{150-v*120:.0f}" width="48" height="{v*120:.0f}" fill="#1769d1"/><text x="{50+i*90}" y="175" font-size="12">{label}</text><text x="{50+i*90}" y="{145-v*120:.0f}" font-size="11">{v:.2f}</text>' for i,(label,v) in enumerate(zip(labels,values)))
    chart.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="430" height="200"><text x="15" y="22" font-family="Arial" font-size="16">NAVIKA retrieval recall</text><line x1="35" y1="150" x2="410" y2="150" stroke="#333"/>{bars}</svg>',encoding="utf-8")
    return json_path, md, csv_path, chart

def main():
    p=argparse.ArgumentParser(); p.add_argument("--generate-dataset",action="store_true"); p.add_argument("--answers",action="store_true"); p.add_argument("--judge",action="store_true"); p.add_argument("--limit",type=int,default=20); p.add_argument("--compare",nargs=2); args=p.parse_args()
    if args.compare:
        a,b=[json.loads(Path(x).read_text(encoding="utf-8"))["summary"] for x in args.compare]; print(json.dumps({k:{"before":a.get(k),"after":b.get(k),"delta":round(b.get(k,0)-a.get(k,0),3)} for k in b if isinstance(b[k],(int,float))},indent=2)); return
    if args.generate_dataset or not DATASET.exists() or not json.loads(DATASET.read_text(encoding="utf-8")).get("questions"): generate_dataset(limit=max(args.limit,20))
    cases=json.loads(DATASET.read_text(encoding="utf-8"))["questions"][:args.limit]
    from retrieval import RAGRetriever
    generator = None
    if args.answers: from generation import generate_answer as generator
    retriever=RAGRetriever(); rows=[]
    for case in cases:
        started=time.perf_counter()
        try:
            chunks=retriever.retrieve(case["question"], final_limit=10)
            retrieval_error=None
        except Exception as exc:
            chunks=[]; retrieval_error=str(exc)
        latency=round(time.perf_counter()-started,3)
        context="\n\n".join(c["text"] for c in chunks); item={"case":case,"retrieved_chunks":chunks,"retrieval":score_retrieval(case,chunks),"retrieval_latency_seconds":latency}
        if retrieval_error:
            item["retrieval"]={"status":"ERROR","hit":False,"mrr":0.0,"recall_at":{str(k):0 for k in (1,3,5,10)},"precision_at":{str(k):0 for k in (1,3,5,10)},"error":retrieval_error}
        if generator:
            item["answer"]=generator(case["question"],chunks)
            if args.judge: item["answer_judgement"]=judge_answer(case["question"],context,item["answer"],case["expected_answer"])
        rows.append(item)
    report={"generated_at":datetime.now().isoformat(),"dataset":str(DATASET.relative_to(ROOT)),"configuration":{"retriever":"hybrid exact cosine + BM25; production ranking","embedding_model":"BAAI/bge-base-en-v1.5","generation_enabled":args.answers,"judge_enabled":args.judge},"summary":aggregate(rows),"results":rows,"limitations":["Dataset is auto-derived and needs RADAR SME approval.","Grounded evidence retrieval is not technical correctness or safety certification.","Judge is a local LLM heuristic and never replaces expert review."]}
    paths=write_outputs(report); print(json.dumps(report["summary"],indent=2)); print("\n".join(str(x) for x in paths))
if __name__ == "__main__": main()
