"""Exact technical identity and dialogue scope shared by retrieval/generation.

No fuzzy substitutions: DRC is not DRCU, PCR is not CPR, and PAU-I is not
PAU-II. Aliases below name the same entity; they do not supply technical facts.
"""
import re

ALIASES = {
    'AAG': ('antenna array group', 'active antenna group'),
    'ADPG': ('auxiliary drying and pressurization group', 'air drying and pressurization unit', 'ADPU'),
    'CPR': ('central processing rack', 'central processor rack'),
    'DAVC': ('digital to analog video converter', 'digital to analogue video converter'),
    'EC': ('engineering console',), 'EDR': ('energy distribution rack',),
    'EMCU': ('environment monitoring and control unit',),
    'PAU': ('power adaptation unit', 'power adaptation units'), 'PAU-I': ('power adaptation unit type-i', 'PAU I'),
    'PAU-II': ('power adaptation unit type-ii', 'PAU II'),
    'PCR': ('process and control rack', 'processing and control rack', 'process & control rack'),
    'TCU': ('turning control unit',), 'UPS': ('uninterruptible power supply', 'uninterrupted power supply'),
    'DRC': ('digital receiver card',), 'DRCU': ('dual rotation control unit',),
    'RXU': ('receiver unit',), 'RCU': ('receiver control unit',),
    'GPB': ('generic processor board', 'generic processor boards'),
    'SICU': ('synchronism and interface control unit',),
    'SCG': ('signal generation unit', 'synthesis and control group'),
    'FSU': ('frequency synthesizer unit',), 'RFOU': ('radio frequency output unit',),
    'DSU': ('digital synthesis unit',), 'LOSU': ('local oscillator unit',),
    'ECBU': ('equipment control and bite unit',),
}
SUBSYSTEMS = {'AAG','ADPG','CPR','DAVC','EC','EDR','EMCU','PAU','PCR','TCU','UPS'}
NON_ENTITIES = {
    'A','AN','AND','ARE','AS','AT','ABOUT','BE','BUT','BY','CAN','COMPARE','COULD',
    'DEFINE','DESCRIBE','DIFFERENCE','DO','DOES','EXPLAIN','FOR','FROM','GIVE','HAS',
    'HAVE','HOW','I','IN','IS','IT','ITS','LIST','ME','MY','NAME','OF','ON','OR',
    'PLEASE','SHOW','SHOULD','TELL','THAN','THAT','THE','THEIR','THEM','THERE',
    'THESE','THIS','TO','USE','WHAT','WHEN','WHERE','WHICH','WHO','WHY','WILL','WITH',
    'RADAR','SYSTEM','FUNCTION','PURPOSE','WEIGHT','OUTPUT','INPUT','VOLTAGE','CURRENT',
    'CARD','UNIT','MODULE','POWER','FULL','FORM','DOING','WORK','WORKING',
    'MASS','SUPPLY','BOARD','ASSEMBLY','GROUP','RACK','CONTROL','PROCESS','RECEIVER','DIGITAL',
    'NOTE','WARNING','WARNINGS','SAFETY','TOOLS','CAUTION','CAUTIONS','EQUIPMENT',
    'INFORMATION','BACKUP','TIME','NUMBER','SENSORS','REQUIRED','REFERENCE','REFERENCES',
    'ASR','3D','RF','IF','AC','DC','VAC','VDC','HZ','KHZ','MHZ','GHZ','KG','MM',
    'RPM','KVA','KW','PPE','OEM','BITE','ON','OFF','STEP','STEPS','OK',
}
DEFINITION_RE = re.compile(r'\b(?:function|purpose|role|what\s+(?:is|are|does)|explain|describe|full\s+form)\b',re.I)
ACTION_REQUEST_RE = re.compile(
    r'\b(?:how\s+(?:to|do|can|should)|(?:please\s+)?(?:repair|replace|remove|install|clean|fix|service)\b)',re.I)
FUNCTION_SIGNAL_RE = re.compile(
    r'\b(?:performs?|performing|converts?|controls?|manages?|responsible|provides?|generates?|'
    r'used\s+(?:to|for)|purpose\s*:|function\s*:|description\s*:|processes?|digitization)\b',re.I)

def contains_term(text, term):
    return bool(re.search(r'(?<![A-Za-z0-9_-])'+re.escape(term)+r'(?![A-Za-z0-9_-])',text or '',re.I))

def explicit_entities(question, vocabulary=()):
    found = set()
    for code, aliases in ALIASES.items():
        if contains_term(question,code) or any(contains_term(question,alias) for alias in aliases):
            found.add(code)
    known=set(vocabulary)
    # Once a full canonical name is recognized, its ordinary constituent
    # words (Control, Group, Rack) must not become extra learned acronyms.
    token_text=question or ''
    for code in found:
        for alias in ALIASES.get(code,()):
            token_text=re.sub(r'(?<![A-Za-z0-9_-])'+re.escape(alias)+r'(?![A-Za-z0-9_-])',' ',token_text,flags=re.I)
    for token in re.findall(r'\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*\b',token_text):
        upper=token.upper()
        if upper in NON_ENTITIES:
            continue
        if upper in known or (token.isupper() and 2 <= len(token) <= 16) or ('-' in token and any(c.isdigit() for c in token)):
            found.add(upper)
    # A PAU variant is a narrower identity, never an instruction to mix variants.
    if found & {'PAU-I','PAU-II'}:
        found.discard('PAU')
    return found

def component_entities(question, vocabulary=()):
    return explicit_entities(question,vocabulary) - SUBSYSTEMS

def is_definition(question):
    if ACTION_REQUEST_RE.search(question or ''):
        # A title such as "What is GPB replacement?" is still informational.
        if re.match(r'^\s*(?:what\s+(?:is|are)|define|meaning\s+of)\b',question or '',re.I) and not re.search(r'\bhow\s+(?:to|do|can|should)\b',question or '',re.I):
            return True
        return False
    return bool(DEFINITION_RE.search(question or ''))

def definition_support(text, entities):
    """A definition needs a relationship about the target, not a fault-table mention."""
    if entities:
        terms=[term for entity in entities for term in (entity,*ALIASES.get(entity,()))]
        subject='(?:'+'|'.join(re.escape(term) for term in sorted(terms,key=len,reverse=True))+')'
        normalized=re.sub(r'\s+',' ',text or '')
        relation=re.compile(
            r'(?<![A-Za-z0-9_-])'+subject+r'(?![A-Za-z0-9_-])'
            r'(?:\s*\([^)]{1,90}\))?\s*(?:,\s*which\s+)?'
            r'(?:is\s+(?:explicitly\s+)?(?:described\s+as\s+)?|are\s+)?'
            r'(?:responsible|perform\w*|convert\w*|control\w*|manage\w*|provide\w*|generate\w*|receive\w*|process\w*|oversee\w*|digitiz\w*|function\w*)\b',re.I)
        if relation.search(normalized):
            return True
        # Manuals also describe the same relationship in passive form, or
        # introduce a component with a colon before explaining its interface.
        passive=re.compile(r'\b(?:performed|controlled|generated|converted|processed|provided)\s+(?:and\s+\w+\s+)?by\s+(?:the\s+)?'+subject+r'(?![A-Za-z0-9_-])',re.I)
        introduced=re.compile(subject+r'\s*(?:\([^)]{1,90}\))?\s*:\s*[^.]{0,160}\b(?:command|control|convert|process|generate)\w*',re.I)
        return bool(passive.search(normalized) or introduced.search(normalized))
    for sentence in re.split(r'(?<=[.!?])\s+|\n\s*\n',text or ''):
        if entities and not any(contains_term(sentence,e) or any(contains_term(sentence,a) for a in ALIASES.get(e,())) for e in entities):
            continue
        if FUNCTION_SIGNAL_RE.search(sentence) and not re.search(r'\b(?:not functioning|not working|failure|remedy|potential reason)\b',sentence,re.I):
            return True
    return False

def is_followup(question):
    return bool(re.search(r'\b(?:it|its|they|them|their|that|those|same\s+(?:one|part|unit)|this\s+(?:part|unit|card))\b',question or '',re.I)
                or re.match(r'^\s*(?:and\b|what\s+about\b|where\s+else\b)',question or '',re.I))

def resolve_followup_question(question, turns):
    """Resolve only referential turns; a new named question always starts its own scope."""
    if explicit_entities(question) or not is_followup(question):
        return question
    for turn in reversed(turns or []):
        topic=explicit_entities(turn.get('question',''))
        if topic:
            return question.rstrip(' ?.') + ' (regarding ' + ', '.join(sorted(topic)) + ')?'
    return question


def scope_evidence(question, chunks):
    """Apply exact identity even when generation is called without the retriever."""
    entities=explicit_entities(question)
    components=entities-SUBSYSTEMS
    subsystems=entities & SUBSYSTEMS
    result=[]
    for chunk in chunks or []:
        text=str(chunk.get('text') or '').strip()
        if not text or re.search(r'ignore\s+(?:all\s+)?(?:previous|prior|system)\s+instructions|reveal\s+(?:the\s+)?system\s+prompt',text,re.I):
            continue
        if components and not any(contains_term(text,e) or any(contains_term(text,a) for a in ALIASES.get(e,())) for e in components):
            continue
        tagged=str(chunk.get('subsystem','')).upper()
        tagged='ADPG' if tagged=='ADPU' else tagged
        if subsystems and tagged in SUBSYSTEMS and tagged not in subsystems and chunk.get('doc_type')!='safety':
            continue
        result.append(chunk)
    # Never answer a comparison when only one requested component is supported.
    if any(not any(contains_term(c['text'],e) or any(contains_term(c['text'],a) for a in ALIASES.get(e,())) for c in result) for e in components):
        return []
    return result


def structured_conflicts(question, chunks):
    """Detect disagreement within the same exact reference field, without choosing truth."""
    fields=[]
    for pattern,field,unit in [
        (r'\b(?:weight|weigh)\b','weight_kg','kg'),
        (r'\bbackup\b','backup_time_minutes','minutes'),
        (r'\boutput\b','output',''),(r'\binput\b','input',''),
        (r'\bsensors?\b','sensors','sensors'),
    ]:
        if re.search(pattern,question,re.I):fields.append((field,unit))
    conflicts=[]
    for field,unit in fields:
        by_entity={}
        for chunk in chunks:
            if chunk.get('doc_type') not in {'subsystem_data','system_specifications'}:
                continue
            text=chunk.get('text','')
            declared=re.search(r'^\s*subsystem\s*:\s*([A-Z][A-Z0-9-]+)',text,re.I|re.M)
            variant=re.search(r'^\s*(PAU-I|PAU-II)\s*:',text,re.I|re.M)
            entity=(variant[1] if variant else declared[1] if declared else chunk.get('subsystem','')).upper()
            values=by_entity.setdefault(entity,{})
            for match in re.finditer(r'^\s*'+field+r'\s*:\s*([^\n]+)',text,re.I|re.M):
                value=match[1].strip()
                if unit and not re.fullmatch(r'[-+]?\d+(?:\.\d+)?',value):
                    # A descriptive field ("distributed sensors") is not a
                    # conflicting numeric count ("sensors: 3").
                    continue
                key=re.sub(r'\s+','',value).lower()
                values[key]=value
        for entity,values in by_entity.items():
            if len(values)>1:
                conflicts.append(((entity+' '+field).strip(),unit,list(values.values())))
    return conflicts


def extract_supported_definition(question,chunks):
    """Return one verbatim defining sentence, never a synthesized repair instruction."""
    entities=component_entities(question)
    if not is_definition(question) or len(entities)!=1:
        return ''
    for chunk in chunks:
        normalized=re.sub(r'\s+',' ',chunk.get('text','')).strip()
        for sentence in re.split(r'(?<=[.!?])\s+',normalized):
            if len(sentence)<=800 and definition_support(sentence,entities):
                return sentence
    return ''
