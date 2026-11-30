"""Inspect actual retrieval/generation without writing operational application state."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
os.environ['ANONYMIZED_TELEMETRY'] = 'False'

QUERIES = [
    'What is the function of the Digital Receiver Card (DRC) in PCR?',
    'What is the function of DRCU in the TCU?',
    'What is the weight of PCR?', 'What is the weight of CPR?',
    'What is the output voltage of PAU-I?', 'What is the output voltage of PAU-II?',
    'How long is the UPS backup time?', 'What is the function of the RXU in PCR?',
    'What is the function of SICU?', 'What is the function of the RCU?',
    'What is the function of the Engineering Console?',
    'How do I clean the PCR air filters?',
    'What safety precautions apply before servicing the TCU?',
    'Explain the complete power flow from ship supply to radar subsystems.',
    'What is the difference between PCR and CPR?',
    'What is the role of the GPB in PCR?',
    'What is the function of QZX-999?',
    'What is the function of GPS module in the radar?',
    "What is today's weather at the radar site?",
    'What is the operator personal telephone number?',
]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--answers', type=int, default=0)
    args = parser.parse_args()
    from retrieval import RAGRetriever
    from generation import generate_answer
    retriever = RAGRetriever()
    output = ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    result = {'note':'Engineering probe; technical truth still requires approved SME references.',
              'source_hashes':{name:hashlib.sha256((ROOT/'backend'/name).read_bytes()).hexdigest()
                               for name in ['retrieval.py','generation.py']}, 'rows':[]}
    for index, question in enumerate(QUERIES):
        start=time.monotonic()
        chunks=retriever.retrieve(question)
        row={'question':question,'chunks':chunks,'retrieval_seconds':round(time.monotonic()-start,3)}
        if index < args.answers:
            start=time.monotonic()
            row['answer']=generate_answer(question,chunks)
            row['answer_seconds']=round(time.monotonic()-start,3)
        result['rows'].append(row)
        output.write_text(json.dumps(result,indent=2,ensure_ascii=False,default=lambda x:x.item()),encoding='utf-8')
        print(index+1, question, 'chunks=',len(chunks),row.get('answer','')[:180],flush=True)

if __name__ == '__main__':
    main()
