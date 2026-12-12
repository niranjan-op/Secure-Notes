import configparser
from datetime import datetime
import json
import os
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any

try:
    # FIXED: Use relative import for sibling file
    from . import secure_storage as ss
    print("Success! Module loaded.")
except ImportError:
    try:
        import secure_storage as ss
    except ImportError as e:
        print(f"Failed to load secure_storage: {e}")
        ss = None

import sys

CONFIG_FILE = "config.ini"
APP_NAME = "Secure Notes"


def _default_base_path() -> str:
    if os.name == "nt":
        return os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    if sys.platform == "darwin":
        return str(Path.home() / "Library" / "Application Support")
    return os.getenv("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")


base_path = _default_base_path()

def vault_path(name: str) -> Path:
    """Return the private on-device directory for one vault."""
    return Path(base_path) / APP_NAME / name

def ensure_config():
    config_path = os.path.join(base_path, APP_NAME, CONFIG_FILE)
    if not os.path.exists(config_path):
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        config = configparser.ConfigParser()
        config['vaults'] = {'items': ''}
        config['last_open_vault'] = {'value': ''}
        with open(config_path, "w") as f:
            config.write(f)
    return config_path

def load_config(password, name):
    if is_filesystem_vault(name):
        return get_vault_dir(name).exists()
    # FIXED: Path must include vault name to match create_db structure
    app_data_path = vault_path(name)
    
    if os.path.exists(app_data_path):
        print("Attempting db recovery...")
        db = ss.DbOperations(str(app_data_path))
        try:
            if db.connect(str(password), str(name)):
                print("Connection successful! Database recovered successfully.")
                return True
            print("Database recovery failed!")
            return False
        finally:
            db.close()
    else:
        # Fallback or error if directory doesn't exist
        print(f"Vault directory not found: {app_data_path}")
        return False
        
def write_config_file(path, theme):
    config = configparser.ConfigParser()
    config['setup'] = { 'db_path': path }
    config['preferences'] = { 'theme': theme }
    
    with open(os.path.join(path,CONFIG_FILE), 'w') as f:
        config.write(f)
    
    # Print absolute path of the created config file
    abs_config_path = os.path.abspath(CONFIG_FILE)
    print(f"Config file updated successfully at: {abs_config_path}")

def search_config():
    if os.path.exists(os.path.join(base_path,APP_NAME,CONFIG_FILE)):
        return True
    else:
        return False

def read_config():
    config_path = ensure_config()
    config = configparser.ConfigParser()
    config.read(config_path)
    vaults_csv = config.get('vaults', 'items', fallback='')
    vaults = [v for v in vaults_csv.split(',') if v]
    last_open_vault = config.get('last_open_vault', 'value', fallback='')
    return vaults, last_open_vault

def create_config(vault_name: str):
    config_path = ensure_config()
    config = configparser.ConfigParser()
    config.read(config_path)

    vaults_csv = config.get('vaults', 'items', fallback='')
    vaults = [v for v in vaults_csv.split(',') if v]
    if vault_name not in vaults:
        vaults.append(vault_name)

    config['vaults'] = {'items': ','.join(vaults)}
    config['last_open_vault'] = {'value': vault_name}

    with open(config_path, "w") as f:
        config.write(f)

    print(f"Vaults:{vaults}")
    print(f"last_open_vault:{vault_name}")
    print("Config Creation Successful!")
    return True

def default_filesystem_root() -> Path:
    """Default parent directory for Obsidian-style local filesystem vaults."""
    if base_path == _default_base_path():
        docs = Path.home() / "Documents"
        if docs.exists():
            return docs / APP_NAME
    return Path(base_path) / APP_NAME / "Vaults"


def get_vault_mode(name: str) -> str:
    """Return ``'filesystem'`` or ``'encrypted'`` (default) for ``name``."""
    if not name or not search_config():
        return "encrypted"
    config = configparser.ConfigParser(interpolation=None)
    config.read(ensure_config())
    key = name.casefold()
    mode = config.get("vault_modes", key, fallback="").strip().lower()
    if mode == "filesystem" or (not mode and config.has_option("vault_paths", key)):
        return "filesystem"
    return "encrypted"


def is_filesystem_vault(name: str) -> bool:
    return get_vault_mode(name) == "filesystem"


def get_vault_dir(name: str) -> Path:
    """Return the on-disk directory for ``name`` (either encrypted DB dir or filesystem vault folder)."""
    if is_filesystem_vault(name):
        config = configparser.ConfigParser(interpolation=None)
        config.read(ensure_config())
        saved = config.get("vault_paths", name.casefold(), fallback="").strip()
        if saved:
            return Path(saved)
        return default_filesystem_root() / name
    return vault_path(name)


def update_config(vault_name: str, mode: str | None = None, custom_path: str | Path | None = None):
    config_path = ensure_config()
    config = configparser.ConfigParser(interpolation=None)
    config.read(config_path)

    vaults_csv = config.get('vaults', 'items', fallback='')
    vaults = [v for v in vaults_csv.split(',') if v]
    if vault_name not in vaults:
        vaults.append(vault_name)

    config['vaults'] = {'items': ','.join(vaults)}
    config['last_open_vault'] = {'value': vault_name}
    if mode is not None:
        if not config.has_section('vault_modes'):
            config.add_section('vault_modes')
        config.set('vault_modes', vault_name.casefold(), mode)
    if custom_path is not None:
        if not config.has_section('vault_paths'):
            config.add_section('vault_paths')
        config.set('vault_paths', vault_name.casefold(), str(custom_path))

    with open(config_path, "w") as f:
        config.write(f)

    print("Successfully updated config file")
    print(f"Vaults:{vaults}")
    print(f"last_open_vault:{vault_name}")
    return True

_INVALID_NAME_CHARS = set('<>:"/\\|?*')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def validate_vault_name(name: str) -> str | None:
    """Return a user-facing problem with a vault name, or None when it is usable."""
    if not name:
        return "Enter a vault name."
    if len(name) > 64:
        return "Use 64 characters or fewer."
    if any(char in _INVALID_NAME_CHARS or ord(char) < 32 for char in name):
        return 'Vault names cannot contain < > : " / \\ | ? *'
    if name.endswith((".", " ")) or name.split(".")[0].upper() in _RESERVED_NAMES:
        return "That name is reserved by Windows."
    return None


def delete_vault(name: str) -> None:
    """Permanently remove a vault's files and its config entry.

    Files are removed first so a failure (for example a locked database) leaves
    the vault listed and recoverable. Raises ValueError for unsafe names and
    OSError when the files cannot be removed.
    """
    if validate_vault_name(name):
        raise ValueError("Invalid vault name.")
    if is_filesystem_vault(name):
        target = get_vault_dir(name).resolve()
        if target.exists():
            shutil.rmtree(target)
    else:
        root = (Path(base_path) / APP_NAME).resolve()
        target = vault_path(name).resolve()
        if target.parent != root:
            raise ValueError("Invalid vault name.")
        if target.exists():
            shutil.rmtree(target)

    config_path = ensure_config()
    config = configparser.ConfigParser()
    config.read(config_path)
    vaults = [v for v in config.get('vaults', 'items', fallback='').split(',') if v and v != name]
    last_open = config.get('last_open_vault', 'value', fallback='')
    config['vaults'] = {'items': ','.join(vaults)}
    config['last_open_vault'] = {'value': last_open if last_open != name else (vaults[-1] if vaults else '')}
    for sec in ('vault_modes', 'vault_paths'):
        if config.has_section(sec):
            config.remove_option(sec, name.casefold())
    with open(config_path, "w") as f:
        config.write(f)


def rename_vault(old_name: str, new_name: str) -> str:
    """Rename an existing vault in config (and its on-disk directory/.db when encrypted).

    For local-folder vaults, updates the vault label while keeping the folder path on disk.
    """
    cleaned = (new_name or "").strip()
    problem = validate_vault_name(cleaned)
    if problem:
        raise ValueError(problem)

    config_path = ensure_config()
    config = configparser.ConfigParser(interpolation=None)
    config.read(config_path)
    vaults = [v for v in config.get("vaults", "items", fallback="").split(",") if v]
    if old_name not in vaults:
        raise ValueError("Vault does not exist.")
    if cleaned == old_name:
        return cleaned
    if any(v.casefold() == cleaned.casefold() and v != old_name for v in vaults):
        raise FileExistsError(f"A vault named “{cleaned}” already exists.")

    is_fs = is_filesystem_vault(old_name)
    if not is_fs:
        root = (Path(base_path) / APP_NAME).resolve()
        src_dir = vault_path(old_name).resolve()
        dst_dir = vault_path(cleaned).resolve()
        if src_dir.parent != root or dst_dir.parent != root:
            raise ValueError("Invalid vault name.")
        same_ci = src_dir.name.casefold() == dst_dir.name.casefold()
        if not same_ci and dst_dir.exists():
            raise FileExistsError(f"A folder for “{cleaned}” already exists.")
        if src_dir.exists():
            if not same_ci:
                src_dir.rename(dst_dir)
            else:
                dst_dir = src_dir
            for suffix in (".db", ".db-wal", ".db-shm"):
                old_db = dst_dir / f"{old_name}{suffix}"
                new_db = dst_dir / f"{cleaned}{suffix}"
                if old_db.exists():
                    old_db.rename(new_db)

    updated_vaults = [cleaned if v == old_name else v for v in vaults]
    config["vaults"] = {"items": ",".join(updated_vaults)}
    if config.get("last_open_vault", "value", fallback="") == old_name:
        config["last_open_vault"] = {"value": cleaned}

    old_key = old_name.casefold()
    new_key = cleaned.casefold()
    for sec in ("vault_modes", "vault_paths"):
        if config.has_section(sec) and config.has_option(sec, old_key):
            val = config.get(sec, old_key)
            config.remove_option(sec, old_key)
            config.set(sec, new_key, val)

    with open(config_path, "w") as f:
        config.write(f)
    return cleaned


def validate_filesystem_vault_path(
    name: str,
    parent_dir: str | Path | None = None,
    target_dir: str | Path | None = None,
    allow_existing: bool = True,
) -> str | None:
    """Return a user-facing problem if the target folder conflicts with an existing vault."""
    problem = validate_vault_name(name)
    if problem:
        return problem
    default_root = default_filesystem_root().resolve()
    if target_dir is not None:
        target = Path(target_dir).expanduser().resolve()
        parent = target.parent
    else:
        parent = Path(parent_dir).expanduser().resolve() if parent_dir is not None else default_root
        target = (parent / name).resolve()
        if target.parent != parent:
            return "Invalid vault name."

    existing_vaults, _ = read_config() if search_config() else ([], "")
    for v in existing_vaults:
        if v.casefold() == name.casefold():
            continue
        existing_dir = get_vault_dir(v).resolve()
        if target == existing_dir:
            return f"That folder is already used by vault “{v}”."
        if target.is_relative_to(existing_dir):
            return f"Cannot create a vault inside existing vault “{v}”."
        if existing_dir.is_relative_to(target):
            return f"That folder already contains existing vault “{v}”."
        if (
            target_dir is None
            and parent_dir is not None
            and parent != default_root
            and is_filesystem_vault(v)
            and existing_dir.parent == parent
        ):
            return f"That folder already contains vault “{v}”. Choose a unique folder for each vault."

    if not allow_existing and target.exists() and any(target.iterdir()):
        return "That folder already exists and is not empty."
    return None


def create_filesystem_vault(
    name: str,
    parent_dir: str | Path | None = None,
    target_dir: str | Path | None = None,
    allow_existing: bool = False,
) -> Path:
    """Create or open an Obsidian-style Windows directory vault on disk and register it in config."""
    problem = validate_vault_name(name)
    if problem:
        raise ValueError(problem)
    default_root = default_filesystem_root().resolve()
    if target_dir is not None:
        target = Path(target_dir).expanduser().resolve()
    else:
        parent = Path(parent_dir).expanduser().resolve() if parent_dir is not None else default_root
        target = (parent / name).resolve()
        if target.parent != parent:
            raise ValueError("Invalid vault name.")
    path_problem = validate_filesystem_vault_path(
        name, parent_dir=parent_dir, target_dir=target_dir, allow_existing=allow_existing
    )
    if path_problem:
        raise FileExistsError(path_problem)
    os.makedirs(target / "assets", exist_ok=True)
    update_config(name, mode="filesystem", custom_path=target)
    return target


def open_existing_filesystem_vault(folder_path: str | Path, name: str | None = None) -> tuple[str, Path]:
    """Register an existing directory on disk as a local-folder vault and return ``(vault_name, path)``."""
    target = Path(folder_path).expanduser().resolve()
    if not target.is_dir():
        raise ValueError("Choose an existing folder on disk.")
    existing_vaults, _ = read_config() if search_config() else ([], "")
    for v in existing_vaults:
        if is_filesystem_vault(v) and get_vault_dir(v).resolve() == target:
            update_config(v)
            return v, target
    raw_name = (name or target.name or "Vault").strip()
    problem = validate_vault_name(raw_name)
    if problem:
        raise ValueError(problem)
    used_names = {v.casefold() for v in existing_vaults}
    candidate = raw_name
    suffix = 2
    while candidate.casefold() in used_names:
        candidate = f"{raw_name} ({suffix})"
        suffix += 1
    path_problem = validate_filesystem_vault_path(candidate, target_dir=target, allow_existing=True)
    if path_problem:
        raise FileExistsError(path_problem)
    os.makedirs(target / "assets", exist_ok=True)
    update_config(candidate, mode="filesystem", custom_path=target)
    return candidate, target


def get_preference(key: str, default: str = "") -> str:
    """Read a non-sensitive UI preference from the central config."""
    config = configparser.ConfigParser(interpolation=None)
    config.read(ensure_config())
    return config.get('preferences', key, fallback=default)


def set_preference(key: str, value: str) -> None:
    """Persist a non-sensitive UI preference in the central config."""
    config_path = ensure_config()
    config = configparser.ConfigParser(interpolation=None)
    config.read(config_path)
    if not config.has_section('preferences'):
        config.add_section('preferences')
    config.set('preferences', key, value)
    with open(config_path, "w") as f:
        config.write(f)


def get_json_preference(key: str, default: Any = None) -> Any:
    """Read a JSON-encoded non-sensitive UI preference from the central config."""
    raw = get_preference(key, "")
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def set_json_preference(key: str, value: Any) -> None:
    """Persist a JSON-serializable non-sensitive UI preference in the central config."""
    set_preference(key, json.dumps(value, separators=(",", ":")))


def create_db(password: str, name:str):
    if ss is None:
        raise ImportError("secure_storage module is missing.")
    
    # CHANGED: Create a sub-directory for the specific vault to avoid conflicts with global config
    clean_dir_path = vault_path(name)
    
    print(f"Full db path:{clean_dir_path}")

    if os.path.exists(clean_dir_path):
        raise FileExistsError(f"Vault directory already exists: {clean_dir_path}")
    
    # ADDED: Ensure the directory exists so C++ can create the .db file inside it
    os.makedirs(clean_dir_path, exist_ok=True)

    # 5. Connect and Create DB
    try:
        # Strategy A: Use Native OS Path
        print(f"Attempting creation with native path: {clean_dir_path}")
        
        db = ss.DbOperations(str(clean_dir_path))
        try:
            if db.connect(password, name):
                print("Connection successful! Database created.")
                return True
        finally:
            db.close()

        print("Native path failed. Attempting fallback...")
        fallback_path = str(clean_dir_path).replace("\\", "/")
        print(f"Attempting creation with fallback path: {fallback_path}")
        db_retry = ss.DbOperations(fallback_path)
        try:
            if db_retry.connect(password, name):
                print("Fallback connection successful!")
                return True
        finally:
            db_retry.close()

        print("All creation strategies failed.")
        return False
            
    except Exception as e:
        print(f"CRITICAL EXCEPTION during DB creation: {e}")
        return False


PORTABLE_BUNDLE_EXT = ".snbak"
_BUNDLE_FORMAT = "secure-notes-portable-bundle"
_BUNDLE_SKIP_DIRS = {".git", ".obsidian", ".trash", "__pycache__", "node_modules", ".venv", "venv"}


def export_portable_bundle(destination: str | Path) -> int:
    """Export all vaults (encrypted DBs + local folder vaults), folders, and UI preferences to a ``.snbak`` bundle.

    Encrypted vaults stay AES-256 encrypted inside the bundle without decrypting or prompting for passwords.
    Returns the number of vaults written.
    """
    vaults, last_open = read_config() if search_config() else ([], "")
    if not vaults:
        raise ValueError("There are no vaults to export.")

    dest = Path(destination)
    os.makedirs(dest.parent, exist_ok=True)
    tmp = dest.with_name(dest.name + ".partial")

    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(ensure_config())
    prefs = dict(cfg.items("preferences")) if cfg.has_section("preferences") else {}

    manifest_vaults: list[dict[str, str]] = []
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name in vaults:
                is_fs = is_filesystem_vault(name)
                src_dir = get_vault_dir(name)
                if not src_dir.exists():
                    continue
                if is_fs:
                    archive_root = f"folders/{name}"
                    zf.writestr(zipfile.ZipInfo(archive_root + "/"), "")
                    for cur_root, dirs, files in os.walk(src_dir):
                        dirs[:] = sorted(d for d in dirs if d not in _BUNDLE_SKIP_DIRS)
                        cur_path = Path(cur_root)
                        rel_dir = cur_path.relative_to(src_dir).as_posix()
                        if rel_dir != ".":
                            zf.writestr(zipfile.ZipInfo(f"{archive_root}/{rel_dir}/"), "")
                        for fname in sorted(files):
                            fpath = cur_path / fname
                            rel_file = fpath.relative_to(src_dir).as_posix()
                            zf.write(fpath, f"{archive_root}/{rel_file}")
                    manifest_vaults.append({"name": name, "mode": "filesystem", "archive_root": archive_root})
                else:
                    archive_root = f"encrypted/{name}"
                    zf.writestr(zipfile.ZipInfo(archive_root + "/"), "")
                    for entry in sorted(src_dir.iterdir(), key=lambda p: p.name.casefold()):
                        if entry.is_file():
                            zf.write(entry, f"{archive_root}/{entry.name}")
                    manifest_vaults.append({"name": name, "mode": "encrypted", "archive_root": archive_root})

            if not manifest_vaults:
                raise ValueError("No vault files were found on disk to export.")

            manifest = {
                "format": _BUNDLE_FORMAT,
                "version": 1,
                "exported_at": datetime.now().isoformat(timespec="seconds"),
                "last_open_vault": last_open,
                "preferences": prefs,
                "vaults": manifest_vaults,
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            tmp.unlink()
    return len(manifest_vaults)


def _unique_restored_name(base_name: str, used_ci: set[str], is_fs: bool) -> str:
    candidate = base_name
    suffix = 1
    while True:
        name_taken = candidate.casefold() in used_ci
        dir_taken = (
            (default_filesystem_root() / candidate).exists()
            if is_fs
            else vault_path(candidate).exists()
        )
        if not name_taken and not dir_taken and validate_vault_name(candidate) is None:
            used_ci.add(candidate.casefold())
            return candidate
        candidate = f"{base_name} (Restored)" if suffix == 1 else f"{base_name} (Restored {suffix})"
        suffix += 1


def import_portable_bundle(bundle_path: str | Path) -> list[str]:
    """Import all vaults, folders, and preferences from a ``.snbak`` portable bundle without overwriting existing vaults.

    Returns the list of restored vault names.
    """
    src = Path(bundle_path)
    if not src.is_file():
        raise ValueError("Backup file does not exist.")
    try:
        zf_check = zipfile.ZipFile(src, "r")
    except zipfile.BadZipFile as exc:
        raise ValueError("Not a valid Secure Notes backup file.") from exc

    restored: list[str] = []
    with zf_check as zf:
        try:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        except (KeyError, ValueError, UnicodeDecodeError) as exc:
            raise ValueError("Backup file is missing a valid manifest.") from exc

        if manifest.get("format") != _BUNDLE_FORMAT or manifest.get("version") != 1:
            raise ValueError("Unsupported backup format or version.")

        vault_entries = manifest.get("vaults")
        if not isinstance(vault_entries, list) or not vault_entries:
            raise ValueError("Backup contains no vaults.")

        existing_vaults, _ = read_config() if search_config() else ([], "")
        used_ci = {v.casefold() for v in existing_vaults}
        all_infos = zf.infolist()

        for entry in vault_entries:
            if not isinstance(entry, dict):
                continue
            orig_name = str(entry.get("name") or "").strip()
            mode = str(entry.get("mode") or "encrypted").strip().lower()
            archive_root = str(entry.get("archive_root") or "").strip().strip("/")
            if not orig_name or validate_vault_name(orig_name) or not archive_root:
                continue
            prefix = archive_root + "/"
            is_fs = mode == "filesystem"
            restored_name = _unique_restored_name(orig_name, used_ci, is_fs=is_fs)
            dest_dir = (default_filesystem_root() / restored_name) if is_fs else vault_path(restored_name)
            os.makedirs(dest_dir, exist_ok=True)
            dest_root = dest_dir.resolve()

            for info in all_infos:
                if not info.filename.startswith(prefix):
                    continue
                rel = info.filename[len(prefix):]
                if not rel:
                    continue
                target = (dest_root / rel).resolve()
                try:
                    target.relative_to(dest_root)
                except ValueError:
                    continue
                if info.is_dir() or rel.endswith("/"):
                    os.makedirs(target, exist_ok=True)
                else:
                    os.makedirs(target.parent, exist_ok=True)
                    with zf.open(info, "r") as src_stream, open(target, "wb") as dst_stream:
                        shutil.copyfileobj(src_stream, dst_stream)

            if is_fs:
                os.makedirs(dest_root / "assets", exist_ok=True)
                update_config(restored_name, mode="filesystem", custom_path=dest_root)
            else:
                if restored_name != orig_name:
                    for suffix in (".db", ".db-wal", ".db-shm"):
                        old_db = dest_root / f"{orig_name}{suffix}"
                        new_db = dest_root / f"{restored_name}{suffix}"
                        if old_db.exists() and not new_db.exists():
                            old_db.rename(new_db)
                update_config(restored_name, mode="encrypted")
            restored.append(restored_name)

        prefs = manifest.get("preferences")
        if isinstance(prefs, dict):
            for key, val in prefs.items():
                if isinstance(key, str) and isinstance(val, str) and not get_preference(key, ""):
                    set_preference(key, val)

    if not restored:
        raise ValueError("No valid vaults could be restored from this backup.")
    return restored




