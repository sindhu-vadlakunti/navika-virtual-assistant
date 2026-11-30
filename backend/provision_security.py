"""Explicit local Platform Admin provisioning or existing-device trust administration.

The Platform Admin (internal role "superadmin") is the installation-wide
administrator: ship registration, preparation, Reset/Clear NAVIKA, migration and
recovery. Its credential lives only in the file this tool writes."""
import argparse
import getpass
import hashlib
import shutil
import uuid
from pathlib import Path

import auth
from file_safety import restrict_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--username", help="Platform Admin username to provision")
    target.add_argument("--trust-device", help="Remove expiry from one already approved device; retain its token")
    parser.add_argument("--replace", action="store_true", help="Explicitly replace an existing Platform Admin credential")
    parser.add_argument("--backup-dir", type=Path, help="Required for replacement; keep outside the application")
    args = parser.parse_args()
    if args.trust_device:
        if not args.backup_dir or args.replace:
            parser.error("Device trust requires --backup-dir and does not accept --replace")
        import runtime_security
        import audit_log
        backup = runtime_security.trust_existing_device(args.trust_device, args.backup_dir)
        if backup:
            audit_log.append("local-administrator", "device.trusted", args.trust_device, {"persistent": True})
            print("Verified device-trust backup:", backup)
            print("Existing device is trusted without automatic expiry; its token was retained.")
        else:
            print("Existing device is already persistently trusted; no changes made.")
        return
    replacing = auth.SUPERADMIN_FILE.exists()
    backup = None
    if replacing:
        if not args.replace or not args.backup_dir:
            parser.error("Existing Platform Admin credential: --replace and --backup-dir are required")
        print("This replaces only the Platform Admin credential. Ship accounts, users and data are preserved.")
        if input("Type REPLACE PLATFORM CREDENTIAL to continue: ") != "REPLACE PLATFORM CREDENTIAL":
            parser.error("Replacement cancelled")
        args.backup_dir.mkdir(parents=True, exist_ok=True)
        backup = args.backup_dir / ("platform-credential-" + uuid.uuid4().hex + ".json")
        backup.touch(exist_ok=False)
        restrict_file(backup)
        shutil.copyfile(auth.SUPERADMIN_FILE, backup)
        if hashlib.sha256(backup.read_bytes()).digest() != hashlib.sha256(auth.SUPERADMIN_FILE.read_bytes()).digest():
            raise RuntimeError("Backup verification failed; credential was not replaced")
        print("Verified credential backup:", backup)
    password = getpass.getpass("New Platform Admin password (14+ characters): ")
    if password != getpass.getpass("Confirm password: "):
        parser.error("Passwords do not match")
    auth.provision_superadmin(args.username, password, replace=args.replace)
    # Read it back through the loader and password check the login itself uses.
    stored = auth._load_superadmin_credential()
    if stored.get("username") != args.username.strip() or not auth._check_superadmin_password(password):
        raise RuntimeError("The written credential could not be verified by the NAVIKA login"
                           + ("; restore it from the verified backup above" if backup else ""))
    print("Platform Admin credential " + ("replaced" if replacing else "created") + " for username: " + stored["username"])
    print("Credential file:", str(auth.SUPERADMIN_FILE))
    if backup:
        print("Previous credential backup:", backup)
    print("Verified: the NAVIKA login accepts this credential.")
    print("Restart NAVIKA now; the restart also ends existing Platform Admin sessions.")
    print("Sign in on the Admin tab. This password also confirms deployment actions (register, Reset/Clear NAVIKA, activation, roll back).")


if __name__ == "__main__":
    main()
