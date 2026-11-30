"""Small durable-write primitives; no initialization or dataset migration."""
import json
import os
import tempfile
import subprocess
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit


def restrict_file(path):
    """Credential files are readable only by the current OS user/admins."""
    if os.name == "nt":
        identity = os.environ["USERDOMAIN"] + "\\" + os.environ["USERNAME"]
        access = '(OI)(CI)(F)' if Path(path).is_dir() else '(F)'
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r",
                        identity + ':' + access, '*S-1-5-18:' + access, '*S-1-5-32-544:' + access],
                       check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        os.chmod(path, 0o700 if Path(path).is_dir() else 0o600)


def atomic_json(path, value, *, private=False):
    from storage_resolver import guard_write
    guard_write(path)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline='\n', dir=path.parent,
                                         prefix=".navika-", suffix=".tmp", delete=False) as out:
            name = out.name
            if private:
                restrict_file(name)
            json.dump(value, out, ensure_ascii=False, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        if name:
            Path(name).unlink(missing_ok=True)


def contained_file(root, name):
    raw = str(name)
    windows = PureWindowsPath(raw)
    # Reject rooted/drive/UNC/ADS inputs before resolve can contact a remote share.
    if windows.drive or windows.root or Path(raw).is_absolute() or ":" in raw:
        raise ValueError("File path must be relative to its storage directory")
    from storage_resolver import checked
    checked(Path(root), Path(root))
    root = Path(root).resolve()
    checked(root / raw.replace('\\', '/'), root, writing=True)
    path = (root / raw.replace("\\", "/")).resolve()
    if path == root or not path.is_relative_to(root):
        raise ValueError("File path leaves its storage directory")
    return path


def validate_existing(path, fields=None):
    """Never overwrite a corrupt store after a reader returned fallback state."""
    path = Path(path)
    if not path.exists():
        return
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError("Expected an object")
        for key, kind in (fields or {}).items():
            if key in value and not isinstance(value[key], kind):
                raise ValueError("Invalid collection")
    except (ValueError, OSError) as exc:
        raise ValueError("Stored data requires recovery before changes can be saved") from exc


def copy_upload(source, destination):
    """Copy a spooled upload without retaining a second full copy in memory."""
    limit = int(os.environ.get("NAVIKA_MAX_UPLOAD_BYTES", str(512 * 1024 * 1024)))
    total = 0
    with Path(destination).open("wb") as out:
        while chunk := source.read(1024 * 1024):
            total += len(chunk)
            if total > limit:
                raise ValueError("Upload exceeds configured limit")
            out.write(chunk)
        if not total:
            raise ValueError("Empty file received")
        out.flush()
        os.fsync(out.fileno())
    return total


def valid_video_url(value):
    """Keep existing HTTP(S) hosted-video support without executable URL schemes."""
    if any(ord(character) < 32 for character in value):
        return False
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"}:
            return bool(url.hostname) and not url.username and not url.password
        return (not url.scheme and not url.netloc and url.path.startswith("/static/logbook_videos/")
                and not any(part in {".", ".."} for part in url.path.replace("\\", "/").split("/")))
    except ValueError:
        return False

def verified_copy(source, target, size, digest, partial, checkpoint=None):
    """Resume an operation-owned partial prefix; never replace unknown target bytes."""
    import hashlib
    from storage_resolver import checked, guard_write
    source, target, partial = Path(source), Path(target), Path(partial)
    checked(source, source.parent)
    checked(target, target.parent, writing=True)
    checked(partial, partial.parent, writing=True)
    guard_write(target)
    guard_write(partial)
    def matches(file):
        if not file.is_file() or file.stat().st_size != size: return False
        result = hashlib.sha256()
        with file.open('rb') as stream:
            while block := stream.read(1024 * 1024): result.update(block)
        return result.hexdigest() == digest
    if target.exists():
        if not matches(target): raise ValueError('Recovery destination contains unknown bytes')
        return
    partial.parent.mkdir(parents=True, exist_ok=True)
    count = partial.stat().st_size if partial.exists() else 0
    if count > size: raise ValueError('Recovery partial exceeds expected size')
    with source.open('rb') as incoming:
        if count:
            with partial.open('rb') as previous:
                while block := previous.read(1024 * 1024):
                    if incoming.read(len(block)) != block:
                        raise ValueError('Recovery partial does not match the verified source')
        with partial.open('ab' if partial.exists() else 'xb') as output:
            restrict_file(partial)
            while block := incoming.read(1024 * 1024):
                count += len(block)
                if count > size: raise ValueError('Source grew beyond verified size')
                output.write(block)
                output.flush()
                os.fsync(output.fileno())
                if checkpoint: checkpoint()
    if not matches(partial): raise ValueError('Recovery copy integrity failed')
    target.parent.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt': os.rename(partial, target)
    else:
        os.link(partial, target)
        partial.unlink()
