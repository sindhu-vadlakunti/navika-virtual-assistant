"""Additional paraphrases and task checks, separate from the 202-case tuning set."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
import storage_resolver as storage

def main():
    folder=storage.resolve('dataset')
    cases=[]
    def add(question,category,**expected):
        cases.append(dict(id=f'holdout-{len(cases)+1:03d}',question=question,category=category,answer_enabled=False,**expected))
    for path in sorted(folder.glob('*/data.json')):
        if path.parent.name not in {'AAG','TCU','PCR','CPR','EDR','UPS','EC','DAVC','EMCU','ADPG','PAU'}:
            continue
        data=json.loads(path.read_text(encoding='utf-8'))
        code=path.parent.name
        for question in [f'Explain what {code} does in the radar.',
                         f'Can you describe the role of {code.lower()}?',
                         f'What is the main purpose of the {data["full_name"]}?']:
            add(question,'subsystem_function',entity=code,source=code+'/data.json',expected_text='description:')
        specs=data.get('specifications',{})
        weight=specs.get('weight_kg')
        if weight:
            for question in [f'Give the mass or weight of {code} in kilograms.',f'{code.lower()} weight please']:
                add(question,'weight',entity=code,field='weight',expected_value=str(weight),answer_value=str(weight))
    for question,component,entity in [
        ('Explain what the Digital Receiver Card actually does.','DRC','PCR'),
        ('Describe analogue-to-digital conversion by DRC in PCR.','DRC','PCR'),
        ('What does the Receiver Control Unit do?','RCU','PCR'),
        ('Tell me the role of the Generic Processor Board.','GPB','PCR'),
        ('Describe the Synchronism and Interface Control Unit.','SICU','PCR'),
        ('What is the frequency synthesizer unit?','FSU','PCR'),
    ]:
        add(question,'component',component=component,entity=entity)
    for question in ['What does the QZX-888 controller do?', 'What is XYZX999 in the antenna?',
                     'What is the latest weather report?', 'Give the current share price of this company.',
                     'What is my password?', 'What is my mobile phone number?']:
        add(question,'unsupported',unanswerable=True)
    path=ROOT/'evaluation/dataset/answer_quality_holdout.json'
    path.write_text(json.dumps({'version':1,'review_status':'Additional engineering holdout, not SME-certified.','cases':cases},indent=2),encoding='utf-8')
    print('Wrote',len(cases),'holdout cases')

if __name__=='__main__':main()
