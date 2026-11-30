"""NAVIKA imported-package contract v1. No domain-store mutation or transfer logic."""
import hashlib
import json
import os
import re
import math
import unicodedata
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import storage_resolver as storage

CATEGORIES = {'documents','images','videos','logs','reports','tools','spares','maintenance','stock'}
MEDIA = {
 'application/pdf':{'.pdf'}, 'text/plain':{'.txt'}, 'text/csv':{'.csv'},
 'application/json':{'.json'}, 'image/png':{'.png'}, 'image/jpeg':{'.jpg','.jpeg'},
 'image/webp':{'.webp'}, 'video/mp4':{'.mp4'}, 'video/webm':{'.webm'},
 'application/vnd.openxmlformats-officedocument.wordprocessingml.document':{'.docx'},
 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':{'.xlsx'},
 'application/vnd.openxmlformats-officedocument.presentationml.presentation':{'.pptx'},
}
ALLOWED = {
 'tools': {'application/json'}, 'spares': {'application/json'}, 'maintenance': {'application/json'}, 'stock': {'application/json'},
 'images':{'image/png','image/jpeg','image/webp'},
 'videos':{'video/mp4','video/webm'},
 'logs':{'application/json','text/plain','text/csv'},
 'documents':set(MEDIA)-{'image/png','image/jpeg','image/webp','video/mp4','video/webm'},
 'reports':{'application/pdf','text/plain','text/csv','application/json'},
}
RESERVED = {'storage_root.json','backend.lock','platform.sqlite3'}
TIMESTAMP = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$')

class PackageError(ValueError): pass

def require(condition, message):
    if not condition: raise PackageError(message)

def limit(name, default):
    value=int(os.environ.get('NAVIKA_IMPORT_'+name,str(default)))
    require(value>0,'Import limits must be positive')
    return value

def identifier(value):
    require(isinstance(value,str) and 0<len(value)<=160 and not any(ord(c)<32 for c in value),'Invalid record/asset identity')
    return value

def timestamp(value, optional=False):
    if optional and value is None:return None
    require(isinstance(value,str) and TIMESTAMP.fullmatch(value),'Timestamp requires RFC3339 timezone provenance')
    try:return datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:raise PackageError('Invalid timestamp') from None

def calendar_date(value, optional=False):
    if optional and value is None:return None
    require(isinstance(value,str) and re.fullmatch(r'\d{4}-\d\d-\d\d',value),'Invalid calendar date')
    try:return date.fromisoformat(value)
    except ValueError:raise PackageError('Invalid calendar date') from None

def timezone(value):
    require(isinstance(value,str) and len(value)<=80,'Source timezone is required')
    try:ZoneInfo(value)
    except (ZoneInfoNotFoundError,ValueError):raise PackageError('Unsupported source timezone') from None
    return value

def normalized_path(value):
    require(isinstance(value,str) and '\\' not in value,'Asset paths must use forward slashes')
    require(unicodedata.normalize('NFC',value)==value and not any(ord(c)<32 for c in value),'Invalid normalized asset path')
    path=storage.relative(value)
    for part in path.parts:
        base=unicodedata.normalize('NFKC',part).split('.')[0].upper()
        require(not re.fullmatch(r'(COM|LPT)[1-9]',base),'Reserved Windows filename')
    require(path.name.casefold() not in RESERVED,'Reserved platform filename')
    return path.as_posix()

def unique_pairs(pairs):
    result={}
    for key,value in pairs:
        require(key not in result,'Duplicate JSON member')
        result[key]=value
    return result

def read_manifest(root):
    root=storage.checked(root,root)
    file=storage.child(root,'manifest.json')
    require(file.is_file() and file.stat().st_nlink==1,'Manifest is missing or linked')
    require(file.stat().st_size<=limit('MAX_MANIFEST_BYTES',4*1024*1024),'Manifest exceeds size limit')
    raw=file.read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    digest_file=storage.child(root,'manifest.sha256')
    require(digest_file.is_file() and digest_file.stat().st_nlink==1 and digest_file.stat().st_size<=128,'Manifest digest is missing or invalid')
    expected=digest_file.read_text(encoding='ascii').strip()
    require(re.fullmatch(r'[0-9a-f]{64}',expected) and expected==digest,'Manifest digest mismatch')
    try:
        value=json.loads(raw.decode('utf-8'),object_pairs_hook=unique_pairs,parse_constant=lambda value: (_ for _ in ()).throw(PackageError('Non-finite JSON value')))
    except (UnicodeError,json.JSONDecodeError,RecursionError):raise PackageError('Invalid manifest JSON') from None
    validate_manifest(value)
    return value,digest

def validate_manifest(value):
    stack=[(value,0)]
    while stack:
        item,depth=stack.pop()
        require(depth<=64,'Manifest nesting limit exceeded')
        if isinstance(item,float):require(math.isfinite(item),'Non-finite manifest number')
        if isinstance(item,dict):stack.extend((child,depth+1) for child in item.values())
        elif isinstance(item,list):stack.extend((child,depth+1) for child in item)
    require(isinstance(value,dict) and type(value.get('schema_version')) is int and value['schema_version']==1,'Unsupported package schema')
    required={'schema_version','package_id','source','created_at','exported_at','selection','records','files','counts'}
    require(set(value)==required,'Manifest members do not match contract v1')
    storage.uuid_text(value['package_id'])
    source=value['source']
    require(isinstance(source,dict) and set(source)<= {'ship_id','ship_name','installation_id'} and {'ship_id','ship_name'}<=set(source),'Invalid source identity')
    storage.uuid_text(source['ship_id'])
    if source.get('installation_id') is not None:storage.uuid_text(source['installation_id'])
    require(isinstance(source['ship_name'],str) and 0<len(source['ship_name'].strip())<=120 and not any(ord(c)<32 for c in source['ship_name']),'Invalid source ship name snapshot')
    require(timestamp(value['created_at'])<=timestamp(value['exported_at']),'Export predates package creation')
    selection=value['selection']
    require(isinstance(selection,dict) and set(selection)=={'start','end','basis','timezone','semantics','unknown_dates'},'Invalid selection metadata')
    timezone(selection['timezone'])
    require(selection['semantics']=='start-inclusive/end-exclusive' and selection['unknown_dates']=='preserve','Unsupported date range semantics')
    require(selection['basis'] in ('operational_date','created_at','updated_at'),'Unsupported date basis')
    parse=calendar_date if selection['basis']=='operational_date' else timestamp
    start,end=parse(selection['start']),parse(selection['end'])
    require(start<end,'Empty/reversed export date range')
    records,files=value['records'],value['files']
    require(isinstance(records,list) and len(records)<=limit('MAX_RECORDS',50000),'Record limit exceeded')
    require(isinstance(files,list) and len(files)<=limit('MAX_FILES',10000),'File count limit exceeded')
    record_ids=set()
    for row in records:
        require(isinstance(row,dict) and set(row)=={'record_id','origin_id','revision','category','operational_date','created_at','updated_at','source_timezone','data'},'Invalid record metadata')
        rid=identifier(row['record_id']);identifier(row['origin_id'])
        require(rid not in record_ids,'Duplicate package record ID')
        record_ids.add(rid)
        require(row['revision'] is None or type(row['revision']) in (str,int),'Invalid source revision')
        require(isinstance(row['category'],str) and row['category'] in CATEGORIES and isinstance(row['data'],dict),'Unsupported record category/data')
        calendar_date(row['operational_date'],True)
        timestamp(row['created_at'],True);timestamp(row['updated_at'],True)
        if row['created_at'] and row['updated_at']:require(timestamp(row['created_at'])<=timestamp(row['updated_at']),'Record update predates creation')
        if row['source_timezone'] is not None:timezone(row['source_timezone'])
        selected=row[selection['basis']]
        if selected is not None:require(start<=parse(selected)<end,'Record falls outside declared selection')
    assets,paths,total=set(),set(),0
    for row in files:
        require(isinstance(row,dict) and set(row)=={'asset_id','path','category','mime','size','sha256','record_ids'},'Invalid asset metadata')
        aid=identifier(row['asset_id'])
        require(aid not in ('.','..') and '/' not in aid and '\\' not in aid,'Asset identity must be a single URL segment')
        path=normalized_path(row['path'])
        key=path.casefold()
        require(aid not in assets and key not in paths,'Duplicate asset identity/normalized path')
        assets.add(aid);paths.add(key)
        require(isinstance(row['category'],str) and row['category'] in CATEGORIES and path.split('/')[0]==row['category'],'Asset category/path mismatch')
        require(isinstance(row['mime'],str) and row['mime'] in ALLOWED[row['category']] and Path(path).suffix.lower() in MEDIA.get(row['mime'],set()),'Unsupported media type/extension')
        require(type(row['size']) is int and 0<=row['size']<=limit('MAX_FILE_BYTES',2*1024**3),'File size limit exceeded')
        total+=row['size']
        require(isinstance(row['sha256'],str) and re.fullmatch(r'[0-9a-f]{64}',row['sha256']),'Invalid file SHA-256')
        require(isinstance(row['record_ids'],list) and all(isinstance(rid,str) and rid in record_ids for rid in row['record_ids']),'Unknown related record identity')
    require(total<=limit('MAX_TOTAL_BYTES',16*1024**3),'Total package size limit exceeded')
    require(isinstance(value['counts'],dict) and all(type(number) is int for number in value['counts'].values()) and value['counts']=={'files':len(files),'records':len(records),'bytes':total},'Package counts do not match manifest')
    return value

def verify_media(path,row):
    with Path(path).open('rb') as stream:head=stream.read(32)
    mime=row['mime']
    if mime=='image/png':require(head.startswith(b'\x89PNG\r\n\x1a\n'),'Invalid PNG bytes')
    elif mime=='image/jpeg':require(head.startswith(b'\xff\xd8\xff'),'Invalid JPEG bytes')
    elif mime=='image/webp':require(head[:4]==b'RIFF' and head[8:12]==b'WEBP','Invalid WebP bytes')
    elif mime=='video/mp4':require(head[4:8]==b'ftyp','Invalid MP4 bytes')
    elif mime=='video/webm':require(head.startswith(b'\x1aE\xdf\xa3'),'Invalid WebM bytes')
    elif mime=='application/pdf':require(head.startswith(b'%PDF-'),'Invalid PDF bytes')
    elif 'openxmlformats' in mime:
        verify_office(path,mime)
    elif mime in ('application/json','text/plain','text/csv'):
        require(row['size']<=limit('MAX_TEXT_BYTES',16*1024**2),'Text asset size limit exceeded')
        try:
            text=Path(path).read_text(encoding='utf-8-sig')
            if mime=='application/json':json.loads(text,object_pairs_hook=unique_pairs)
        except (ValueError,UnicodeError,RecursionError):raise PackageError('Invalid text/JSON asset') from None


OFFICE_FAMILIES = {
 'application/vnd.openxmlformats-officedocument.wordprocessingml.document':
    ('word/document.xml','application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'),
 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':
    ('xl/workbook.xml','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'),
 'application/vnd.openxmlformats-officedocument.presentationml.presentation':
    ('ppt/presentation.xml','application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml'),
}
OFFICE_MAX_MEMBERS = 10000
OFFICE_MAX_EXPANDED_BYTES = 256*1024**2
OFFICE_MAX_XML_BYTES = 1024**2
OFFICE_MAX_TOTAL_XML_BYTES = 8*1024**2


def verify_office(path,mime):
    """Inspect bounded OPC metadata in-place; never extract Office containers."""
    import zipfile
    import xml.etree.ElementTree as ET
    content_ns = '{http://schemas.openxmlformats.org/package/2006/content-types}'
    rel_ns = '{http://schemas.openxmlformats.org/package/2006/relationships}'
    main_part,main_type = OFFICE_FAMILIES[mime]
    class NoDoctype(ET.TreeBuilder):
        def doctype(self,*args):
            raise PackageError('Office XML document types/entities are unsupported')
    try:
        with zipfile.ZipFile(path) as archive:
            members=archive.infolist()
            require(len(members)<=OFFICE_MAX_MEMBERS and sum(item.file_size for item in members)<=OFFICE_MAX_EXPANDED_BYTES,'Office document archive limits exceeded')
            names={};folded=set()
            for item in members:
                name=normalized_path(item.filename[:-1] if item.is_dir() else item.filename)
                require(name.casefold() not in folded,'Duplicate Office member path')
                folded.add(name.casefold())
                require(not item.flag_bits & 1,'Encrypted Office parts are unsupported')
                mode=(item.external_attr>>16)&0o170000
                require(mode in (0,0o100000,0o040000),'Linked Office parts are unsupported')
                require(not any(part.casefold().startswith('vba') or part.casefold() in ('macrosheets','intlmacrosheets') for part in Path(name).parts),'VBA/macro Office parts are unsupported')
                if not item.is_dir():names[name]=item
            require('[Content_Types].xml' in names and '_rels/.rels' in names and main_part in names,'Invalid Office document structure/family')
            total_xml=0
            def xml(name):
                nonlocal total_xml
                info=names[name]
                require(info.file_size<=OFFICE_MAX_XML_BYTES,'Office XML part exceeds limit')
                with archive.open(info) as stream:raw=stream.read(OFFICE_MAX_XML_BYTES+1)
                total_xml+=len(raw)
                require(len(raw)<=OFFICE_MAX_XML_BYTES and total_xml<=OFFICE_MAX_TOTAL_XML_BYTES,'Office XML limits exceeded')
                return ET.fromstring(raw,parser=ET.XMLParser(target=NoDoctype()))
            types=xml('[Content_Types].xml')
            require(types.tag==content_ns+'Types','Invalid Office content types')
            overrides={}
            for item in types:
                require(item.tag in (content_ns+'Default',content_ns+'Override'),'Invalid Office content type declaration')
                content_type=item.get('ContentType','')
                require(content_type and 'macro' not in content_type.casefold() and 'vba' not in content_type.casefold(),'Macro-enabled Office content is unsupported')
                if item.tag==content_ns+'Override':
                    part=item.get('PartName','')
                    require(part.startswith('/') and not part.startswith('//'),'Invalid Office part name')
                    normalized_path(part[1:])
                    require(part.casefold() not in overrides,'Duplicate Office part declaration')
                    overrides[part.casefold()]=content_type
            require(overrides.get('/'+main_part)==main_type,'Office document family/content type mismatch')
            root_target=False
            for name in names:
                if not name.endswith('.rels'):continue
                relationships=xml(name)
                require(relationships.tag==rel_ns+'Relationships','Invalid Office relationships')
                for item in relationships:
                    require(item.tag==rel_ns+'Relationship','Invalid Office relationship declaration')
                    kind=item.get('Type','')
                    require(kind and 'vba' not in kind.casefold() and 'macro' not in kind.casefold(),'Macro-enabled Office relationships are unsupported')
                    if name=='_rels/.rels' and kind in (
                            'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument',
                            'http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument'):
                        require(not root_target and item.get('TargetMode','Internal')=='Internal' and item.get('Target') in (main_part,'/'+main_part),'Office root relationship/family mismatch')
                        root_target=True
            require(root_target,'Office main document relationship is missing')
    except (zipfile.BadZipFile,zipfile.LargeZipFile,ET.ParseError,UnicodeError,RuntimeError,NotImplementedError) as error:
        raise PackageError('Invalid or unsupported Office container/XML') from None

