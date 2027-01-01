"""Encrypted, integrity-checked backups of a complete customer installation."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from . import __version__
from .access_control import AccessControlStore
from .evidence_store import EvidenceStore
from .workspace_store import WorkspaceStore, default_data_directory

_MAGIC = b"THORIO-VERITY-BACKUP\x01"
_SCHEMA = 1
_CHUNK = 1024 * 1024
_MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
_MAX_FILES = 10000
_WORKSPACE_FILE = re.compile(r"^workspaces/([0-9a-f]{32})/evidence\.sqlite3$")
_IMPORT_FILE = re.compile(r"^imports/[A-Za-z0-9._-]{1,200}$")


def _root(data_directory: str | Path | None) -> Path:
    raw = Path(data_directory).expanduser() if data_directory is not None else default_data_directory()
    if raw.is_symlink():
        raise ValueError("the customer data directory must not be a symbolic link")
    return raw.resolve()


def _absolute_file(value: Any, field: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty absolute path")
    path = Path(value).expanduser()
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError(f"{field} must be an existing regular local file")
    return path.resolve()


def _passphrase(value: Any) -> str:
    if not isinstance(value, str) or not 12 <= len(value) <= 1024:
        raise ValueError("backup passphrase must contain between 12 and 1024 characters")
    return value


def _key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        passphrase.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32
    )


def _encrypt(source: Path, destination: Path, passphrase: str) -> None:
    salt = os.urandom(16)
    nonce = os.urandom(12)
    encryptor = Cipher(algorithms.AES(_key(passphrase, salt)), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(_MAGIC + salt)
    with source.open("rb") as incoming, destination.open("xb") as outgoing:
        outgoing.write(_MAGIC + salt + nonce)
        while True:
            chunk = incoming.read(_CHUNK)
            if not chunk:
                break
            outgoing.write(encryptor.update(chunk))
        outgoing.write(encryptor.finalize())
        outgoing.write(encryptor.tag)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    try:
        os.chmod(destination, 0o600)
    except OSError:
        pass


def _decrypt(source: Path, destination: Path, passphrase: str) -> None:
    header_size = len(_MAGIC) + 16 + 12
    if source.stat().st_size < header_size + 16 or source.stat().st_size > _MAX_ARCHIVE_BYTES:
        raise ValueError("the installation backup has an invalid size")
    with source.open("rb") as incoming:
        header = incoming.read(header_size)
        if not header.startswith(_MAGIC):
            raise ValueError("the selected file is not a Thorio Verity installation backup")
        salt_start = len(_MAGIC)
        salt = header[salt_start:salt_start + 16]
        nonce = header[salt_start + 16:salt_start + 28]
        incoming.seek(-16, os.SEEK_END)
        tag = incoming.read(16)
        incoming.seek(header_size)
        ciphertext_remaining = source.stat().st_size - header_size - 16
        decryptor = Cipher(
            algorithms.AES(_key(passphrase, salt)), modes.GCM(nonce, tag)
        ).decryptor()
        decryptor.authenticate_additional_data(_MAGIC + salt)
        try:
            with destination.open("xb") as outgoing:
                while ciphertext_remaining:
                    chunk = incoming.read(min(_CHUNK, ciphertext_remaining))
                    if not chunk:
                        raise ValueError("the installation backup is truncated")
                    ciphertext_remaining -= len(chunk)
                    outgoing.write(decryptor.update(chunk))
                outgoing.write(decryptor.finalize())
                outgoing.flush()
                os.fsync(outgoing.fileno())
        except InvalidTag as exc:
            destination.unlink(missing_ok=True)
            raise ValueError("the backup passphrase is incorrect or the backup was altered") from exc
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
    try:
        os.chmod(destination, 0o600)
    except OSError:
        pass


def _sqlite_snapshot(source: Path, destination: Path) -> None:
    if source.is_symlink() or not source.is_file():
        raise ValueError("a required customer database is missing or unsafe")
    with sqlite3.connect(f"file:{source.resolve()}?mode=ro", uri=True, timeout=10) as incoming:
        incoming.execute("PRAGMA query_only = ON")
        with sqlite3.connect(destination, timeout=10) as outgoing:
            incoming.backup(outgoing)
            check = outgoing.execute("PRAGMA integrity_check").fetchone()
            if not check or check[0] != "ok":
                raise ValueError("a customer database failed its SQLite integrity check")
    try:
        os.chmod(destination, 0o600)
    except OSError:
        pass


def _safe_relative(name: str) -> bool:
    if name in {"access-control.sqlite3", "workspaces.sqlite3", "evidence.sqlite3"}:
        return True
    return bool(
        _WORKSPACE_FILE.fullmatch(name)
        or (_IMPORT_FILE.fullmatch(name) and name.rsplit("/", 1)[-1] not in {".", ".."})
    )


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()

def _verify_evidence_database(path: Path) -> bool:
    try:
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as database:
            columns = {
                row[1] for row in database.execute("PRAGMA table_info(evidence_runs)")
            }
            required = {
                "sequence", "run_id", "created_at", "scenario_id", "passed",
                "result_json", "previous_hash", "record_hash",
            }
            indexes = {
                row[1] for row in database.execute("PRAGMA index_list(evidence_runs)")
            }
            if not required.issubset(columns) or "idx_evidence_runs_created_at" not in indexes:
                return False
        return bool(EvidenceStore(path).verify_chain().get("valid"))
    except (OSError, sqlite3.Error, ValueError):
        return False


def _snapshot_installation(root: Path, stage: Path) -> tuple[dict[str, dict[str, Any]], int]:
    stage.mkdir(mode=0o700)
    access_path = AccessControlStore(root).path
    workspace_store = WorkspaceStore(root)
    registry_path = workspace_store.registry_path
    files: dict[str, dict[str, Any]] = {}

    sources: list[tuple[str, Path, bool]] = [
        ("access-control.sqlite3", access_path, False),
        ("workspaces.sqlite3", registry_path, False),
    ]
    default_evidence = root / "evidence.sqlite3"
    if default_evidence.exists():
        sources.append(("evidence.sqlite3", default_evidence, True))

    workspaces = workspace_store.list_workspaces()
    registered_ids = {workspace["workspace_id"] for workspace in workspaces}
    actual_ids: set[str] = set()
    for entry in workspace_store.workspace_root.iterdir():
        if entry.is_symlink() or not entry.is_dir():
            raise ValueError("the client workspace directory contains an unsupported item")
        actual_ids.add(entry.name)
    if actual_ids != registered_ids:
        raise ValueError("the client workspace registry and stored workspace directories do not match")
    for workspace in workspaces:
        relative = f"workspaces/{workspace['workspace_id']}/evidence.sqlite3"
        sources.append((relative, Path(workspace["database_path"]), True))

    imports = root / "imports"
    if imports.exists():
        if imports.is_symlink() or not imports.is_dir():
            raise ValueError("the customer imports directory is unsafe")
        for directory, subdirs, filenames in os.walk(imports, followlinks=False):
            current = Path(directory)
            for subdir in subdirs:
                if (current / subdir).is_symlink():
                    raise ValueError("symbolic links are not allowed in installation backups")
            for filename in filenames:
                source = current / filename
                relative = source.relative_to(root).as_posix()
                if source.is_symlink() or not source.is_file() or not _safe_relative(relative):
                    raise ValueError("the customer imports directory contains an unsupported file")
                sources.append((relative, source, source.suffix.lower() in {".sqlite", ".sqlite3", ".db"}))

    if len(sources) > _MAX_FILES:
        raise ValueError("the customer installation contains too many files to back up")

    for relative, source, is_evidence in sources:
        if not _safe_relative(relative):
            raise ValueError("the customer installation contains an unsupported data path")
        destination = stage / relative
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        is_sqlite = relative.endswith((".sqlite3", ".sqlite", ".db"))
        if is_sqlite:
            _sqlite_snapshot(source, destination)
            if is_evidence and not _verify_evidence_database(destination):
                raise ValueError("a customer evidence database has an invalid evidence hash chain")
        else:
            if source.is_symlink() or not source.is_file():
                raise ValueError("a customer data file is missing or unsafe")
            shutil.copyfile(source, destination)
            try:
                os.chmod(destination, 0o600)
            except OSError:
                pass
        files[relative] = {"size": destination.stat().st_size, "sha256": _hash_file(destination)}

    # A portable backup must never resurrect a browser session from another device.
    identity_copy = stage / "access-control.sqlite3"
    with sqlite3.connect(identity_copy) as identity:
        identity.execute("UPDATE sessions SET revoked=1")
        identity.execute("DELETE FROM login_attempts")
        identity.commit()
    files["access-control.sqlite3"] = {
        "size": identity_copy.stat().st_size,
        "sha256": _hash_file(identity_copy),
    }
    return files, len(workspaces)


def _validate_staged(stage: Path, manifest: dict[str, Any]) -> tuple[int, int]:
    if (
        not isinstance(manifest, dict)
        or manifest.get("product") != "Thorio Verity"
        or manifest.get("schema") != _SCHEMA
        or not isinstance(manifest.get("engine_version"), str)
        or not isinstance(manifest.get("created_at"), str)
    ):
        raise ValueError("the installation backup manifest version is not supported")
    files = manifest.get("files")
    if not isinstance(files, dict) or not 2 <= len(files) <= _MAX_FILES:
        raise ValueError("the installation backup manifest is invalid")
    actual = {p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()}
    if actual != set(files):
        raise ValueError("the installation backup file list does not match its manifest")
    for relative, details in files.items():
        if not isinstance(relative, str) or not _safe_relative(relative):
            raise ValueError("the installation backup contains an unsafe path")
        path = stage / relative
        if not isinstance(details, dict) or details.get("size") != path.stat().st_size:
            raise ValueError("an installation backup file has an invalid size")
        if details.get("sha256") != _hash_file(path):
            raise ValueError("an installation backup file failed its SHA-256 check")

    access_path = stage / "access-control.sqlite3"
    registry_path = stage / "workspaces.sqlite3"
    for required in (access_path, registry_path):
        if not required.is_file():
            raise ValueError("the installation backup is missing a required customer database")
    with sqlite3.connect(f"file:{access_path}?mode=ro", uri=True) as db:
        check = db.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise ValueError("the customer account database failed its integrity check")
        if db.execute("SELECT COUNT(*) FROM sessions WHERE revoked=0").fetchone()[0]:
            raise ValueError("the installation backup contains active sessions")
        user_ids = {row[0] for row in db.execute("SELECT user_id FROM users")}
        grants = db.execute("SELECT user_id, workspace_id FROM workspace_grants").fetchall()
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("the customer account database has invalid account references")
    with sqlite3.connect(f"file:{registry_path}?mode=ro", uri=True) as db:
        check = db.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise ValueError("the workspace registry failed its integrity check")
        rows = db.execute(
            "SELECT workspace_id FROM workspaces ORDER BY workspace_id"
        ).fetchall()
    workspace_ids = {row[0] for row in rows}
    if any(user_id not in user_ids or workspace_id not in workspace_ids for user_id, workspace_id in grants):
        raise ValueError("the installation backup contains an invalid customer workspace grant")
    expected_workspace_files = {
        f"workspaces/{workspace_id}/evidence.sqlite3" for workspace_id in workspace_ids
    }
    actual_workspace_files = {name for name in files if _WORKSPACE_FILE.fullmatch(name)}
    if expected_workspace_files != actual_workspace_files:
        raise ValueError("the installation backup does not contain every registered client workspace")
    evidence_count = 0
    for relative in files:
        path = stage / relative
        if relative.endswith((".sqlite3", ".sqlite", ".db")):
            with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
                check = db.execute("PRAGMA integrity_check").fetchone()
                if not check or check[0] != "ok":
                    raise ValueError("a database in the installation backup failed its integrity check")
            if relative == "evidence.sqlite3" or _WORKSPACE_FILE.fullmatch(relative):
                if not _verify_evidence_database(path):
                    raise ValueError("an evidence database in the installation backup failed hash-chain verification")
                evidence_count += 1
    return len(workspace_ids), evidence_count


def _read_archive(archive: Path, passphrase: str, stage: Path) -> dict[str, Any]:
    plaintext = stage.parent / (stage.name + ".archive.zip")
    _decrypt(archive, plaintext, passphrase)
    try:
        with zipfile.ZipFile(plaintext, "r") as bundle:
            entries = bundle.infolist()
            names = [entry.filename for entry in entries]
            if len(names) > _MAX_FILES + 1 or len(names) != len(set(names)):
                raise ValueError("the installation backup contains duplicate or excessive files")
            if "manifest.json" not in names or any(
                entry.is_dir() or (entry.external_attr >> 16) & 0o170000 == 0o120000
                for entry in entries
            ):
                raise ValueError("the installation backup contains an unsafe archive entry")
            manifest_info = bundle.getinfo("manifest.json")
            if manifest_info.file_size > 1024 * 1024:
                raise ValueError("the installation backup manifest is too large")
            manifest = json.loads(bundle.read(manifest_info).decode("utf-8"))
            files = manifest.get("files") if isinstance(manifest, dict) else None
            if not isinstance(files, dict) or set(names) != set(files) | {"manifest.json"}:
                raise ValueError("the installation backup archive does not match its manifest")
            total_size = sum(entry.file_size for entry in entries)
            if total_size > _MAX_ARCHIVE_BYTES:
                raise ValueError("the installation backup expands beyond the supported size")
            stage.mkdir(mode=0o700)
            for relative, details in files.items():
                if not isinstance(relative, str) or not _safe_relative(relative):
                    raise ValueError("the installation backup contains an unsafe file path")
                info = bundle.getinfo(relative)
                if info.file_size > _MAX_ARCHIVE_BYTES:
                    raise ValueError("an installation backup file exceeds the supported size")
                destination = stage / relative
                destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                with bundle.open(info, "r") as incoming, destination.open("xb") as outgoing:
                    shutil.copyfileobj(incoming, outgoing, _CHUNK)
                try:
                    os.chmod(destination, 0o600)
                except OSError:
                    pass
            _validate_staged(stage, manifest)
            return manifest
    except (UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile, KeyError) as exc:
        raise ValueError("the installation backup archive is invalid") from exc
    finally:
        plaintext.unlink(missing_ok=True)


def create_installation_backup(
    data_directory: str | Path | None, output_path: str, passphrase: str
) -> dict[str, Any]:
    root = _root(data_directory)
    if not isinstance(output_path, str) or not output_path:
        raise ValueError("backup output must be an absolute local file path")
    destination = Path(output_path).expanduser()
    if not destination.is_absolute() or destination.is_symlink():
        raise ValueError("backup output must be an absolute regular local file path")
    destination = destination.resolve()
    if destination == root or root in destination.parents:
        raise ValueError("store the installation backup outside the active customer data directory")
    if destination.exists():
        raise FileExistsError("the installation backup destination already exists")
    secret = _passphrase(passphrase)
    destination.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".verity-backup-", dir=destination.parent))
    try:
        try:
            os.chmod(work, 0o700)
        except OSError:
            pass
        staged = work / "data"
        files, workspace_count = _snapshot_installation(root, staged)
        manifest = {
            "product": "Thorio Verity",
            "engine_version": __version__,
            "schema": _SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "files": files,
        }
        archive = work / "installation.zip"
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
            bundle.writestr("manifest.json", json.dumps(
                manifest, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode("utf-8"))
            for relative in files:
                bundle.write(staged / relative, relative)
        if archive.stat().st_size + len(_MAGIC) + 44 > _MAX_ARCHIVE_BYTES:
            raise ValueError("the installation backup exceeds the supported size")
        _encrypt(archive, destination, secret)
        verified = verify_installation_backup(str(destination), secret)
        return {
            "backup_path": str(destination),
            "encrypted": True,
            "workspace_count": verified["workspace_count"],
            "database_count": sum(1 for name in files if name.endswith((".sqlite3", ".sqlite", ".db"))),
            "bytes": destination.stat().st_size,
        }
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


def verify_installation_backup(backup_path: str, passphrase: str) -> dict[str, Any]:
    archive = _absolute_file(backup_path, "installation backup")
    secret = _passphrase(passphrase)
    work = Path(tempfile.mkdtemp(prefix=".verity-verify-"))
    try:
        staged = work / "data"
        manifest = _read_archive(archive, secret, staged)
        workspace_count, evidence_count = _validate_staged(staged, manifest)
        return {
            "valid": True,
            "encrypted": True,
            "created_at": manifest["created_at"],
            "workspace_count": workspace_count,
            "evidence_database_count": evidence_count,
            "file_count": len(manifest["files"]),
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def restore_installation_backup(
    data_directory: str | Path | None, backup_path: str, passphrase: str
) -> dict[str, Any]:
    root = _root(data_directory)
    archive = _absolute_file(backup_path, "installation backup")
    if archive == root or root in archive.parents:
        raise ValueError("select an installation backup stored outside the active customer data directory")
    secret = _passphrase(passphrase)
    root.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".verity-restore-", dir=root.parent))
    staged = work / "restored-data"
    previous: Path | None = None
    try:
        manifest = _read_archive(archive, secret, staged)
        workspace_count, evidence_count = _validate_staged(staged, manifest)
        if root.exists():
            previous = root.with_name(
                root.name + ".pre-restore-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                + "-" + uuid.uuid4().hex[:8]
            )
            os.replace(root, previous)
        try:
            os.replace(staged, root)
        except BaseException:
            if previous is not None and previous.exists() and not root.exists():
                os.replace(previous, root)
            raise
        return {
            "restored": True,
            "workspace_count": workspace_count,
            "evidence_database_count": evidence_count,
            "previous_installation_path": str(previous) if previous is not None else None,
            "sessions_restored": False,
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)
