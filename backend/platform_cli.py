"""Read-only diagnostics, or explicit offline restart verification. Never provisions credentials."""
import argparse
import getpass
import json
import sys
import content_registry
from platform_metadata import Repository
import storage_resolver as storage

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['status','inventory','verify-restart'])
    args = parser.parse_args()
    repo = Repository()
    if args.command == 'status':
        print(json.dumps({'installation':repo.state(), 'root':str(storage.persistent_root()),
                          'operations':[{key:op[key] for key in ('operation_id','kind','state','step','error','recovery_status')} for op in repo.operations()] if repo.exists() else []},indent=2))
    elif args.command == 'inventory':
        if not repo.state()['maintenance']:
            parser.error('Enter maintenance using the company console before inventory')
        print(json.dumps(content_registry.inventory(),indent=2))
    else:
        import storage_runtime
        import platform_recovery
        import ship_registry
        storage_runtime.claim_worker()  # Refuse while a server owns this root.
        username = input('Platform Admin username: ').strip()
        platform_recovery.verify_company(getpass.getpass('Platform Admin password: '), username)
        ship_registry.boot_verify()
        print('Restart verification completed; inspect status before operational use.')

if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as exc:
        import ship_registry
        print(ship_registry.safe_error(exc), file=sys.stderr)
        raise SystemExit(1)

