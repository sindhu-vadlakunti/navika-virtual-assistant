"""Authenticated imported reference views. No write routes into local domain services."""
from fastapi import APIRouter,Depends,HTTPException
from fastapi.responses import FileResponse
import import_store as store
import storage_resolver as storage
from platform_metadata import Repository

def action(function,*args):
    try:return function(*args)
    except (KeyError,FileNotFoundError):raise HTTPException(404,'Imported content is unavailable') from None
    except (ValueError,OSError):raise HTTPException(409,'Import integrity/storage validation failed; inspect the receipt or retry the verified delivery') from None

def create_router(get_current_session,require_superadmin):
    router=APIRouter(prefix='/imports',tags=['Imported reference data'],dependencies=[Depends(get_current_session)])

    def require_transfer(session=Depends(get_current_session)):
        if session.get('role') not in ('superadmin', 'ship_superadmin'):
            raise HTTPException(403, 'Ship Super Admin access required')
        return session

    @router.post('/export')
    def export(session=Depends(get_current_session)):
        if session.get('role') not in ('superadmin', 'ship_superadmin'):
            raise HTTPException(403, 'Ship Super Admin access required')
        import ship_export
        return action(ship_export.create)

    @router.get('/context')
    def local_context():
        current=storage.state()
        if current['mode']!='managed' or not current['active_ship_id']:
            return {'local_ship':None,'sources':[]}
        ship=action(store.context)
        return {'local_ship':ship,'sources':action(store.sources)}

    @router.get('/sources/{source_id}/packages')
    def source_packages(source_id:str):
        action(storage.uuid_text,source_id)
        return {'packages':action(store.packages,source_id)}

    @router.get('/packages')
    def package_history():
        return {'packages':action(store.packages)}

    @router.get('/sources/{source_id}/packages/{package_id}')
    def dataset(source_id:str,package_id:str):
        row,root,manifest=action(store.read_dataset,source_id,package_id)
        return {'package':row,'records':manifest['records'],'files':manifest['files'],'imported':True}

    @router.get('/sources/{source_id}/packages/{package_id}/assets/{asset_id}')
    @router.head('/sources/{source_id}/packages/{package_id}/assets/{asset_id}')
    def media(source_id:str,package_id:str,asset_id:str):
        path,item=action(store.asset,source_id,package_id,asset_id)
        mime=item['mime']
        inline=mime.startswith(('image/','video/')) or mime=='application/pdf'
        return FileResponse(path,media_type=mime,filename=path.name,content_disposition_type='inline' if inline else 'attachment',
                            headers={'X-Content-Type-Options':'nosniff','Content-Security-Policy':"sandbox; default-src 'none'"})

    @router.get('/sources/{source_id}/packages/{package_id}/assets/{asset_id}/thumbnail')
    def thumbnail(source_id: str, package_id: str, asset_id: str):
        path, item = action(store.asset, source_id, package_id, asset_id)
        if not item['mime'].startswith('image/'):
            raise HTTPException(404, 'Image preview unavailable')
        import image_thumbnails
        return FileResponse(action(image_thumbnails.preview, path), media_type='image/jpeg')

    @router.get('/staging',dependencies=[Depends(require_transfer)])
    def staging():
        return {'candidates':action(store.discovery),'staging_directory':str(store.inbox())}

    @router.get('/receipts',dependencies=[Depends(require_transfer)])
    def receipts():return {'receipts':action(store.receipts)}

    @router.post('/staging/{candidate_id}/receive',dependencies=[Depends(require_transfer)])
    def receive(candidate_id:str):return action(store.receive,candidate_id)

    @router.post('/operations/{operation_id}/resume',dependencies=[Depends(require_transfer)])
    def resume(operation_id:str):
        action(store.resume,operation_id)
        return {'operation_id':operation_id,'status':'resumed'}

    return router

