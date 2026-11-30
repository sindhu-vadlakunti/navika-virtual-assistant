"""Platform Admin-only Phase 2 controls. Request bodies and credential values are never journaled."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
import content_registry as content
import lifecycle_errors
import migration_service as migration
import platform_recovery as recovery
import ship_registry
import storage_resolver as storage
import storage_runtime
import visual_guide_app
from platform_metadata import Repository
from platform_metadata import MetadataError
import sqlite3

class FirstAdmin(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(max_length=1024, repr=False)
    full_name: str | None = None

class Registration(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    request_key: str
    usernames: list[str] = Field(default_factory=list, max_length=10000)
    first_admin: FirstAdmin | None = None
    prepare: bool = False

class ReferenceApproval(BaseModel):
    inventory_id: str
    decisions: dict[str, str]

class Rehearsal(ReferenceApproval):
    registration_id: str
    request_key: str

class FreshAuthentication(BaseModel):
    password: str = Field(min_length=1, max_length=1024, repr=False)

class Confirm(FreshAuthentication):
    confirmation: str

class Membership(BaseModel):
    username: str
    active: bool

class HeadsetAppInstall(BaseModel):
    sha256: str = Field(default='', max_length=64)
    replace: bool = False

def public_operation(op):
    result = {key: op.get(key) for key in ('operation_id','kind','ship_id','state','step','started_at','updated_at','error','recovery_status')}
    # The journal keeps the diagnostic; pages receive operator wording only.
    result['error'] = lifecycle_errors.operator_text(op.get('error'))
    payload = op['payload']
    result.update({key: payload[key] for key in ('confirmation','targets','preserved','file_count','bytes','expires_at','report','published_version') if key in payload})
    if op['kind'] == 'registration':
        result['request'] = {key: payload.get(key) for key in ('display_name','usernames','first_admin','prepare')}
        result['request']['request_key'] = op['request_key']
    if op['kind'] == 'reset':
        result['files'] = [row['path'] for row in payload.get('manifest', [])]
        result['imports'] = payload.get('imports', {'packages':0,'bytes':0})
    return result

def run(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except (ValueError, OSError, sqlite3.Error, MetadataError) as exc:
        # Full diagnostic to the protected log; operator wording to the page.
        raise HTTPException(409, lifecycle_errors.report(exc, getattr(function, '__name__', 'lifecycle'))) from None


ACTIVE = ('running', 'awaiting_restart', 'recovery_required', 'preview', 'rolling_back')


def _summary(ship_id):
    """Counts for the registered ship's Data Summary (best effort, read-only)."""
    import json
    def count(key, collection):
        try:
            path = storage.resolve(key)
            return len(json.loads(path.read_text(encoding='utf-8-sig')).get(collection) or []) if path.is_file() else 0
        except (OSError, ValueError):
            return None
    def pictures():
        # The gallery's in-memory index; no recursive scan per status request.
        try:
            import reference_gallery
            return sum(len(rows) for rows in reference_gallery._IMAGES_BY_CATEGORY.values())
        except (OSError, ValueError):
            return None
    imported = {'imported_packages': 0, 'imported_sources': 0}
    try:
        import import_store
        packages = [row for row in import_store.packages() if row.get('status') == 'published']
        imported = {'imported_packages': len(packages), 'imported_sources': len({row['source_ship_id'] for row in packages})}
    except (OSError, ValueError, KeyError, sqlite3.Error):
        pass
    import ship_overrides
    return {'documents': count('documents', 'files'), 'logbook_entries': count('logbook', 'entries'),
            'videos': count('video_index', 'videos'), 'pictures': pictures(), **imported,
            'ship_customizations': ship_overrides.count()}


def deployment_status():
    """One operator-level state for the Ship and Storage page:

    no_ship / needs_preparation / preparing / incomplete / restart_required /
    recovery_required / reset_pending / ready -- with the single next action."""
    repo = Repository()
    current = repo.state()
    operations = repo.operations() if repo.exists() else []
    ships = {}
    if repo.exists():
        with repo.connection() as db:
            ships = {row['ship_id']: dict(row) for row in db.execute('SELECT ship_id,display_name,status,created_at FROM ships')}
    live = lambda op: ships.get(op['ship_id'], {}).get('status') not in ('reset', 'rolled_back')
    def state(name, action, reason, op=None, **extra):
        result = {'state': name, 'action': action, 'reason': reason, 'operation_id': op['operation_id'] if op else None,
                  'ship': None, 'legacy_data': False, **extra}
        ship = ships.get(current['active_ship_id']) or (ships.get(op['ship_id']) if op else None)
        if ship:
            result['ship'] = {key: ship[key] for key in ('ship_id', 'display_name', 'status', 'created_at')}
        return result
    failed = next((op for op in operations if op['state'] in ('recovery_required', 'rolling_back')), None)
    if failed:
        action = 'resume_rollback' if failed['state'] == 'rolling_back' else 'retry_reset' if failed['kind'] == 'reset' else 'retry_activation' if failed['kind'] == 'migration' else 'recover'
        return state('recovery_required', action, lifecycle_errors.operator_text(failed.get('error')) or 'A deployment operation was interrupted and must be completed or rolled back.', failed, kind=failed['kind'])
    restart = next((op for op in operations if op['state'] == 'awaiting_restart'), None)
    if restart or current['generation'] != storage.generation():
        return state('restart_required', 'restart', 'Restart NAVIKA, then refresh this page to verify the deployment change.', restart,
                     kind=restart['kind'] if restart else None)
    preview = next((op for op in operations if op['kind'] == 'reset' and op['state'] == 'preview'), None)
    if preview:
        return state('reset_pending', 'continue_reset', 'A reset preview is open. Confirm or cancel it.', preview,
                     scope=preview['payload'].get('scope', 'ship'))
    if current['active_ship_id'] and ships.get(current['active_ship_id'], {}).get('status') == 'ready' and not current['maintenance']:
        return state('ready', None, 'Ready', None, summary=_summary(current['active_ship_id']))
    if current['active_ship_id']:
        return state('restart_required' if ships.get(current['active_ship_id'], {}).get('status') == 'verifying' else 'recovery_required',
                     'restart' if ships.get(current['active_ship_id'], {}).get('status') == 'verifying' else 'leave_maintenance',
                     'NAVIKA is in maintenance mode.' if current['maintenance'] else 'Restart verification is required.')
    migration = next((op for op in operations if op['kind'] == 'migration' and op['state'] in ('running', 'incomplete', 'rehearsed') and live(op)), None)
    if migration:
        action = 'activate' if migration['state'] == 'rehearsed' else 'retry_rehearsal'
        reason = 'The rehearsal succeeded. Activate the prepared data to register the ship.' if migration['state'] == 'rehearsed' else (lifecycle_errors.operator_text(migration.get('error')) or 'The rehearsal did not finish. Retry it.')
        return state('preparing', action, reason, migration, step=migration['step'], clear=migration['state'] != 'running')
    registration = next((op for op in operations if op['kind'] == 'registration' and op['state'] == 'incomplete' and live(op)), None)
    if registration:
        if registration['payload'].get('prepare'):
            return state('preparing', 'inventory', 'Existing data is being prepared. Take the inventory and rehearse the preparation.', registration,
                         request={key: registration['payload'].get(key) for key in ('display_name', 'usernames')}, clear=True)
        approval = registration['step'] == 'awaiting_reference_approval' and not ship_registry.reference_ready()
        reason = 'Platform reference content must be approved once before the first registration.' if approval else (
            lifecycle_errors.operator_text(registration.get('error')) or 'Registration did not finish. Continue it with the same ship identity.')
        return state('incomplete', 'approve_references' if approval else 'continue_registration', reason, registration,
                     request={'display_name': registration['payload'].get('display_name'), 'first_admin': registration['payload'].get('first_admin'),
                              'request_key': registration['request_key']})
    legacy = current['mode'] == 'legacy' and ship_registry.legacy_has_operational_data()
    if legacy:
        return state('needs_preparation', 'prepare', 'Existing NAVIKA operational data must be prepared before this installation can be registered to a ship.', legacy_data=True, clear=True)
    # Nothing ship-owned remains, so Clear/Reset is shown disabled with this explanation.
    return state('no_ship', 'register', 'No ship registered',
                 references_ready=bool(repo.exists() and ship_registry.reference_ready()), clear=False)

def local(request):
    """Retained request-context adapter; authentication uses provisioned credentials."""
    import runtime_security
    return runtime_security.developer_local_request(request)

def create_router(require_superadmin):
    router = APIRouter(prefix='/platform', tags=['Local ship'], dependencies=[Depends(require_superadmin)])

    @router.get('/status')
    def status():
        repo = Repository()
        current = repo.state()
        ships, members, accounts = [], [], []
        if repo.exists():
            with repo.connection() as db:
                ships = [dict(row) for row in db.execute('SELECT ship_id,display_name,status,created_at FROM ships ORDER BY created_at DESC')]
                members = [dict(row) for row in db.execute('SELECT a.account_id,a.username,m.ship_id,m.role,m.active,m.revision FROM accounts a JOIN memberships m USING(account_id) WHERE a.retired=0')]
        if storage.operational() and current['generation'] == storage.generation():
            import auth
            accounts = [{key: row.get(key) for key in ('username','role','full_name')} for row in auth._load_users()]
        return {'installation':current, 'ships':ships, 'memberships':members, 'accounts':accounts,
                'operations':[public_operation(op) for op in repo.operations()] if repo.exists() else [],
                'persistent_root':str(storage.persistent_root()), 'restart_required':current['generation'] != storage.generation(),
                'deployment':run(deployment_status)}

    @router.post('/maintenance')
    def maintenance():
        def enter():
            with storage_runtime.quiesce():
                return {'maintenance':True, 'note':'Operational requests and capture are paused. Cancel maintenance only before activation/reset.'}
        return run(enter)

    @router.post('/resume')
    def resume():
        run(storage_runtime.resume)
        return {'maintenance':False}

    @router.post('/registrations')
    def registration(req: Registration):
        return public_operation(run(ship_registry.register, **req.model_dump()))

    @router.post('/memberships')
    def membership(req: Membership):
        return run(ship_registry.set_membership, req.username, req.active)

    @router.get('/references/inventory')
    def reference_inventory():
        if not Repository().state()['maintenance']:
            raise HTTPException(409, 'Enter maintenance before inventory')
        return run(content.inventory)

    @router.post('/references/approve')
    def reference_approval(req: ReferenceApproval):
        return run(content.initialize_references, req.inventory_id, req.decisions)

    @router.get('/migration/preview/{registration_id}')
    def migration_preview(registration_id: str):
        return run(migration.preview, registration_id)

    @router.post('/migration/rehearse')
    def migration_rehearse(req: Rehearsal):
        return public_operation(run(migration.rehearse, **req.model_dump()))

    @router.post('/migration/{operation_id}/rehearse')
    def migration_retry(operation_id: str):
        return public_operation(run(migration.resume_rehearsal, operation_id))

    @router.post('/migration/{operation_id}/activate')
    def migration_activate(operation_id: str, req: Confirm, request: Request, actor=Depends(require_superadmin)):
        return public_operation(run(migration.activate, operation_id, actor['username'], req.password, req.confirmation,
                                    developer_local=local(request)))

    @router.post('/reset/preview')
    def reset_preview(req: FreshAuthentication, request: Request, actor=Depends(require_superadmin)):
        return public_operation(run(recovery.reset_preview, actor['username'], req.password, developer_local=local(request)))

    @router.post('/reset/{operation_id}/execute')
    def reset_execute(operation_id: str, req: Confirm, request: Request, actor=Depends(require_superadmin)):
        return public_operation(run(recovery.execute_reset, operation_id, actor['username'], req.password, req.confirmation,
                                    developer_local=local(request)))

    @router.post('/operations/{operation_id}/cancel')
    def cancel(operation_id: str):
        return public_operation(run(recovery.cancel_preview, operation_id))

    @router.post('/operations/{operation_id}/rollback')
    def rollback(operation_id: str, req: FreshAuthentication, request: Request, actor=Depends(require_superadmin)):
        return public_operation(run(recovery.rollback, operation_id, actor['username'], req.password, developer_local=local(request)))

    # ---- NAVIKA Visual Guidance headset app (install / upgrade over USB) ----
    @router.get('/visual-guide-app')
    def visual_guide_app_status(check: bool = False):
        return visual_guide_app.status(check_headset=check)

    @router.get('/visual-guide-app/job')
    def visual_guide_app_job():
        return visual_guide_app.job_status()

    @router.post('/visual-guide-app/install')
    def visual_guide_app_install(req: HeadsetAppInstall, actor=Depends(require_superadmin)):
        try:
            return visual_guide_app.start(actor['username'], req.sha256, req.replace)
        except visual_guide_app.AppInstallError as error:
            raise HTTPException(error.status, {'code': error.code, 'message': error.message}) from None

    return router

