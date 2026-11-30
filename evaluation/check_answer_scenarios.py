"""Live local-model checks for follow-ups, procedures, language and unsupported facts."""
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',ANONYMIZED_TELEMETRY='False')
import generation
from evidence_scope import resolve_followup_question
from retrieval import RAGRetriever

SCENARIOS=[
    ('drc-full-name','What is the function of the Digital Receiver Card (DRC) in PCR?','en',[]),
    ('drc-lowercase','Explain the purpose of drc in pcr.','en',[]),
    ('followup','What is its function?','en',[{'question':'What is DRC in PCR?'}]),
    ('topic-switch','What is the function of TCU?','en',[{'question':'What is DRC in PCR?'}]),
    ('unsupported-count','How many quantum QZX999 processors are installed in PCR?','en',[]),
    ('unsupported-number','What is the DRC voltage?','en',[]),
    ('hindi-pcr','What is the function of PCR?','hi',[]),
    ('hinglish-drc','What is the function of DRC in PCR?','hinglish',[]),
    ('hindi-unknown','What is the function of QZX999?','hi',[]),
    ('maintenance-gpb','How do I replace the GPB in PCR?','en',[]),
    ('maintenance-pcr','How do I clean the PCR air filters?','en',[]),
    ('safety-ups','What safety precautions apply before servicing UPS?','en',[]),
]

def main():
    retriever=RAGRetriever()
    output=ROOT/'evaluation/results/answer-quality-2026-11-18/scenarios.json'
    result={'scope':'Local retrieval and generation, no operational application calls.','rows':[]}
    for ident,question,language,turns in SCENARIOS:
        query=resolve_followup_question(question,turns)
        start=time.monotonic();chunks=retriever.retrieve(query)
        answer=generation.generate_answer(query,chunks,language=language)
        row={'id':ident,'question':question,'resolved_question':query,'language':language,'chunks':chunks,
             'answer':answer,'seconds':round(time.monotonic()-start,2),
             'refusal':generation._is_refusal(answer),'technical_fallback':answer in generation.FALLBACK_MESSAGES.values(),
             'guard_issues':generation._answer_issues(answer,query,chunks)}
        result['rows'].append(row)
        output.write_text(json.dumps(result,indent=2,ensure_ascii=False,default=lambda x:x.item()),encoding='utf-8')
        print(ident,answer[:200],flush=True)

if __name__=='__main__':main()
