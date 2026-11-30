"""Disposable browser fixture only: no AI, ADB, Unity, live credentials or live data."""
import argparse
import ast
import base64
import os
import sys
from pathlib import Path

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--fixture-root', required=True)
    parser.add_argument('--port', type=int, default=18039)
    parser.add_argument('--phase3', action='store_true')
    parser.add_argument('--legacy', action='store_true', help='Seed synthetic legacy accounts/records so Prepare Existing Installation is required')
    args=parser.parse_args()
    root=Path(args.fixture_root).resolve()
    if not (root/'NAVIKA_PHASE2_DISPOSABLE').is_file():
        parser.error('Refusing to run without the disposable fixture marker')
    os.environ['NAVIKA_LEGACY_ROOT']=str(root/'legacy')
    os.environ['NAVIKA_DATA_ROOT']=str(root/'managed')
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
    import uvicorn
    import json, time
    from typing import Optional
    from fastapi import FastAPI, Depends, Header, HTTPException, Response, Request
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
    from pydantic import BaseModel, Field
    import auth, sessions, runtime_security, audit_log, settings_store
    import storage_resolver as storage
    import storage_runtime, ship_registry, platform_api
    legacy=root/'legacy'
    legacy.mkdir(exist_ok=True)
    if not auth.SUPERADMIN_FILE.exists():
        auth.provision_superadmin('fixture-company','Disposable-browser-password-2036')
    logo=legacy/'Logo/NavikaLogo.png'
    logo.parent.mkdir(exist_ok=True)
    if not logo.exists():
        logo.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='))
    # Synthetic Company reference content for ship customization (never live data).
    dataset=legacy/'data/Processed_Dataset'
    if not storage.state()['mode']=='managed' and not (dataset/'tools_reference.json').exists():
        dataset.mkdir(parents=True,exist_ok=True)
        (dataset/'tools_reference.json').write_text(json.dumps({'document_title':'Fixture tools','tools':[
            {'id':'TOOL-101','category':'Measurement','name':'Fixture Multimeter','specification':'CAT III','quantity':'1','usage':'Voltage checks'},
            {'id':'TOOL-102','category':'Torque Tools','name':'Fixture Torque Wrench','specification':'5-25 Nm','quantity':'1','usage':'Fasteners'}]}),encoding='utf-8')
        (dataset/'safety_precautions.json').write_text(json.dumps({'document_title':'Fixture safety','critical_warnings':[
            {'warning_id':'SAFETY-001','category':'Electrical Hazard','severity':'CRITICAL','warning':'Fixture lethal voltage','requirement':'Switch off power'},
            {'warning_id':'SAFETY-002','category':'RF Radiation','severity':'HIGH','warning':'Fixture RF exposure','requirement':'Stop radiating'}],
            'safety_equipment_required':[{'equipment':'Fixture Gloves','purpose':'Hands','mandatory_for':['Cleaning']}]}),encoding='utf-8')
    if storage.state()['mode']=='legacy':
        import shutil
        shared=storage.persistent_root()/'company'/'revisions'
        for path in dataset.rglob('*.json'):
            target=shared/'data'/'Processed_Dataset'/path.relative_to(dataset)
            target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
        logo_target=shared/'Logo'/'NavikaLogo.png';logo_target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(logo,logo_target)
    if args.legacy and storage.state()['mode']=='legacy' and not auth._load_users():
        auth.add_user('fixture','legacy-captain','Disposable-browser-password-2036','Legacy Captain','admin')
        auth.add_user('fixture','legacy-tech','Disposable-browser-password-2036','Legacy Technician','user',['logbook.write'])
        __import__('file_safety').atomic_json(legacy/'data/logbook.json',{'entries':[{'ser':701,'date_occurred':'2020-02-03','defect':'Legacy fixture defect'}],'next_ser':702,'deleted_maintenance':[]})
    storage.capture_startup_binding()
    ship_registry.boot_verify()
    fixture_packages=[]
    if args.phase3:
        import content_registry, import_store, import_api, test_imports
        if storage.state()['mode']=='legacy':
            plan=content_registry.inventory()
            content_registry.initialize_references(plan['inventory_id'],{})
            ship_registry.register('Local Fixture Ship',str(__import__('uuid').uuid4()),first_admin={'username':'captain','password':'Disposable-browser-password-2036'})
            ship_registry.boot_verify()
            auth.add_user('captain','fixture-tech','Disposable-browser-password-2036','Fixture technician')
        import_store.initialize()
        import documents,logbook,reference_gallery,reference_videos
        if not documents.list_documents():documents.add_document('captain','manual.pdf','manual.pdf',b'%PDF-1.4\nlocal fixture')
        if not logbook.list_entries():
            logbook.add_entry('captain',{'date_occurred':'2020-01-05','record_type':'defect','defect':'Local transmitter issue'})
            state=logbook._load();state['entries'][0]['ser']='701'
            __import__('file_safety').atomic_json(storage.resolve('logbook'),state)
        if not reference_gallery.list_categories():reference_gallery.add_pictures('', 'Local manual', [('photo.png',test_imports.PNG)])
        if not reference_videos.list_videos():reference_videos.add_video('Local calibration','Local procedure',[],'.mp4',lambda target: target.write_bytes(b'\0\0\0\x18ftypisomfixture'))
        source_id=str(__import__('uuid').uuid4())
        for i in range(4):
            folder,manifest=test_imports.delivery(source_id=source_id if i<2 else None,name='INS Example A' if i<2 else 'INS Example B')
            if i==0:
                manifest['records'].append({'record_id':'report-1','origin_id':'report-1','revision':1,'category':'reports','operational_date':None,'created_at':None,'updated_at':None,'source_timezone':None,'data':{'title':'Inspection report','finding':'<img src=x onerror="window.importedInjected=true">'}})
                manifest['counts']['records']+=1
                test_imports.write_manifest(folder,manifest)
            if i==3:(folder/'documents/manual.pdf').write_bytes(b'bad delivery')
            fixture_packages.append({'folder':folder,'manifest':manifest,'invalid':i==3})
    app=FastAPI(dependencies=[Depends(runtime_security.authorize_request)])
    tree=ast.parse((Path(__file__).resolve().parents[1]/'backend/rag_server.py').read_text(encoding='utf-8'))
    names={'LoginRequest','LoginResponse','AdminActionResponse','get_current_session','require_superadmin','require_ship_content','login','logout',
           'AdminUsersResponse','UserInfo','admin_list_users','require_permission','reference_tools','reference_safety'}
    import reference_gallery as fixture_reference_gallery, ship_content_api
    ns={**locals(),'verify_login':auth.verify_login,'get_user_permissions':auth.get_user_permissions,'list_users':auth.list_users,
        'reference_gallery':fixture_reference_gallery}
    exec(compile(ast.Module(body=[node for node in tree.body if getattr(node,'name',None) in names],type_ignores=[]),'rag_server.py','exec'),ns)
    app.include_router(platform_api.create_router(ns['require_superadmin']))
    app.include_router(ship_content_api.create_router(ns['require_ship_content']))
    app.include_router(__import__('combined_library').create_router(ns['get_current_session']))
    if args.phase3:
        app.include_router(import_api.create_router(ns['get_current_session'],ns['require_superadmin']))
        @app.get('/platform/test-packages',dependencies=[Depends(ns['require_superadmin'])])
        def test_packages():
            return {'packages':[{'package_id':item['manifest']['package_id'],'source_id':item['manifest']['source']['ship_id'],'invalid':item['invalid']} for item in fixture_packages]}
        from fastapi import Body
        @app.post('/platform/test-video',dependencies=[Depends(ns['require_superadmin'])])
        def test_video(data:dict=Body(...)):
            video=base64.b64decode(data['video'])
            if len(video)>2*1024*1024:raise HTTPException(413)
            for item in fixture_packages:
                if item['invalid']:continue
                folder,manifest=item['folder'],item['manifest']
                (folder/'videos/clip.mp4').unlink(missing_ok=True)
                (folder/'videos/clip.webm').write_bytes(video)
                asset=next(file for file in manifest['files'] if file['category']=='videos')
                manifest['counts']['bytes']+=len(video)-asset['size']
                asset.update(path='videos/clip.webm',mime='video/webm',size=len(video),sha256=__import__('hashlib').sha256(video).hexdigest())
                test_imports.write_manifest(folder,manifest)
            return {'synthetic_video_ready':True}
        @app.post('/platform/test-missing-media',dependencies=[Depends(ns['require_superadmin'])])
        def missing_media():
            item=fixture_packages[0]
            path=import_store.dataset_root(storage.state()['active_ship_id'],item['manifest']['source']['ship_id'],item['manifest']['package_id'])/'videos/clip.webm'
            path.unlink(missing_ok=True)
            return {'synthetic_media_removed':True}
        # Real domain readers, with no AI initialization or mutation/reconciliation calls.
        ns.update(documents=documents,reference_gallery=reference_gallery)
        views={'documents_list','reference_gallery_categories','reference_gallery_images'}
        exec(compile(ast.Module(body=[node for node in tree.body if getattr(node,'name',None) in views],type_ignores=[]),'rag_server.py','exec'),ns)
        @app.post('/logbook/list')
        def local_logbook(req:dict):
            kind=req.get('record_type')
            return {'success':True,'entries':logbook.list_entries(kind),'summary':logbook.get_summary(req.get('month'),req.get('year'),kind)}
        @app.get('/reference/gallery/videos')
        def local_videos(actor=Depends(ns['get_current_session'])):return {'success':True,'videos':reference_videos.list_videos(session=actor)}
        @app.get('/reference/gallery/video-folders')
        def local_folders(actor=Depends(ns['get_current_session'])):return {'success':True,'folders':reference_videos.list_folders(actor)}
        @app.get('/reference/gallery/video-tags')
        def local_tags(actor=Depends(ns['get_current_session'])):return {'success':True,'tags':reference_videos.list_tags(actor)}
        @app.get('/reference/gallery/videos/{video_id}')
        def local_video(video_id:str,actor=Depends(ns['get_current_session'])):return {'success':True,'video':reference_videos.get_video(video_id,actor)}
        @app.get('/reference/gallery/videos/{video_id}/thumbnail')
        def local_thumbnail(video_id:str,actor=Depends(ns['get_current_session'])):return FileResponse(logo)
        @app.get('/platform/test-safety',dependencies=[Depends(ns['require_superadmin'])])
        def safety_snapshot():
            hashes=test_imports.snapshot_domains()
            credential=content_registry.sha(storage.resolve('company_credential'))
            return {'domains':__import__('hashlib').sha256(repr(hashes[0]).encode()).hexdigest(),'defaults':hashes[1],'credential':credential,'ship_id':storage.state()['active_ship_id']}
        app.mount('/static/uploaded_documents',storage_runtime.ScopedStaticFiles('document_files'))
        app.mount('/static/Processed_Dataset',storage_runtime.ScopedStaticFiles(processed=True))
        app.mount('/static/procedure-videos',storage_runtime.ScopedStaticFiles('videos'))
    app.add_middleware(runtime_security.RuntimeSecurity)
    app.add_middleware(storage_runtime.StorageBoundary)
    source=Path(__file__).resolve().parents[1]

    @app.get('/')
    def index(): return FileResponse(source/'web/index.html')
    @app.get('/static/script.js')
    def script(): return FileResponse(source/'web/script.js')
    @app.get('/static/professional.css')
    def css(): return FileResponse(source/'web/professional.css')
    app.mount('/static/assets',StaticFiles(directory=source/'web/assets'))
    app.mount('/static/branding',storage_runtime.ScopedStaticFiles('branding'))
    @app.get('/health')
    def health(): return {'status':'ok','fixture_only':True}
    @app.get('/server-time')
    def clock(): return {'time':'12:00:00'}
    @app.get('/site-settings/branding')
    def branding(): return {'site_name':'NAVIKA','logo_path':'/static/branding/NavikaLogo.png'}
    @app.get('/site-settings/features')
    def features(): return {}
    @app.get('/site-settings/announcement')
    def announcement(): return {'enabled':False,'text':''}
    @app.get('/reference/login-gallery')
    def gallery(): return {'images':[]}
    @app.get('/usb/bridge/status')
    def usb(): return {'connected':False,'devices':[]}
    @app.get('/superadmin/settings/schema')
    def schema(): return {'success':True,'schema':settings_store.schema()}
    @app.get('/superadmin/settings/values')
    def values(): return {'success':True,'values':settings_store.get_all()}
    @app.post('/platform/test-restart')
    def test_restart(actor=Depends(ns['require_superadmin'])):
        storage.capture_startup_binding()
        ship_registry.boot_verify()
        if args.phase3:
            reference_videos.refresh_index()
            reference_gallery._CATEGORIES,reference_gallery._IMAGES_BY_CATEGORY=reference_gallery._build_index()
        return {'simulated_restart':True}
    uvicorn.run(app,host='127.0.0.1',port=args.port,log_level='warning')

if __name__=='__main__': main()

