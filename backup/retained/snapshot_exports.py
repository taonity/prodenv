"""Short-lived whole-database exports, using the existing retention worker."""

import fcntl
import hashlib
import json
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from project_status import project_running


MANAGED_TAG = "managed-by:prodenv-retained-v1"
MAX_AGE = 43200
LEGACY_EXCLUDE = "/userdata/artist-insight*"


def metadata(directory):
    expected = {"database.dump", "globals.sql", "metadata.txt"}
    listed = set()
    for line in (directory / "checksums.sha256").read_text().splitlines():
        checksum, name = line.split(maxsplit=1)
        if name not in expected or name in listed or (directory / name).is_symlink():
            raise ValueError("Invalid snapshot export manifest")
        with (directory / name).open("rb") as stream:
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
            actual = digest.hexdigest()
        if actual != checksum:
            raise ValueError("Snapshot export checksum mismatch")
        listed.add(name)
    if listed != expected or {path.name for path in directory.iterdir()} != expected | {"checksums.sha256"}:
        raise ValueError("Incomplete snapshot export manifest")
    values = dict(line.split("=", 1) for line in (directory / "metadata.txt").read_text().splitlines() if "=" in line)
    start = int(datetime.fromisoformat(values["created_at"].replace("Z", "+00:00")).timestamp())
    if int(values["expires_at"]) != start + MAX_AGE:
        raise ValueError("Snapshot export must expire twelve hours after its database snapshot")
    return start, start + MAX_AGE


def expire_legacy(config, restic):
    """Remove only Artist Insight paths from old shared snapshots, then reclaim blobs.

    The completion marker is written after prune, so a crash retries both steps.
    The reconciled shared plan excludes these paths before this worker starts.
    """
    if not config.get("snapshotProjects"):
        return
    marker = Path(config["stateDirectory"]) / "artist-insight-legacy-scrub-v1.done"
    if marker.exists():
        return
    main_repo = {**config, "repositorySuffix": ""}
    restic(["rewrite", "--exclude", LEGACY_EXCLUDE, "--forget"], main_repo)
    restic(["prune", "--max-unused", "0"], main_repo)
    with marker.open("w") as stream:
        stream.write("Artist Insight paths removed from shared snapshots.\n")
        stream.flush()
        os.fsync(stream.fileno())


def validate_snapshot(source, snapshot_id, expires, config, restic, run):
    state = Path(config["stateDirectory"])
    scratch = state / "restore"
    scratch.mkdir(parents=True, exist_ok=True)
    with (state / "validation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pending = state / "validation.pending"
        # Leave recovery evidence if the process dies during a restore drill.
        with pending.open("ab") as stream:
            os.fsync(stream.fileno())
        common = ["psql", "-X", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-d", "postgres", "-c"]
        with tempfile.TemporaryDirectory(prefix="snapshot-", dir=scratch) as temporary:
            restic(["restore", snapshot_id, "--target", temporary], config)
            restored = Path(temporary) / str(source).lstrip("/")
            _, restored_expiry = metadata(restored)
            if restored_expiry != expires or time.time() >= expires - config["expirySafetySeconds"]:
                raise ValueError("Refusing expired restored snapshot")
            size = sum(path.stat().st_size for path in restored.iterdir())
            if size > config["maxRestoreBytes"] or shutil.disk_usage(scratch).free < size * 3:
                raise ValueError("Snapshot restore exceeds disk or size guardrails")
            run(common + ["DROP DATABASE IF EXISTS retained_validation WITH (FORCE)"], config)
            run(common + ["CREATE DATABASE retained_validation"], config)
            try:
                run(["pg_restore", "-U", "postgres", "--exit-on-error", "--no-owner", "--no-privileges", "-d", "retained_validation", str(restored / "database.dump")], config)
                run(["psql", "-X", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-d", "retained_validation", "-c", "SELECT count(*) FROM spotify_user"], config)
            finally:
                run(common + ["DROP DATABASE IF EXISTS retained_validation WITH (FORCE)"], config)
        pending.unlink()


def backup_exports(config, state, restic, run):
    projects = config.get("snapshotProjects", [])
    if not projects:
        return
    snapshots = json.loads(restic(["snapshots", "--json", "--tag", MANAGED_TAG], config)) or []
    results = state.setdefault("snapshotExports", {})
    failures = []
    for entry in projects:
        project = entry["project"]
        if not project_running(project, config["metricsDirectory"]):
            continue
        root = Path(config["coreRoot"]) / project
        values = results.setdefault(project, {})
        if not root.exists() and not entry.get("required", False):
            continue
        try:
            if root.is_symlink() or not project.startswith("artist-insight") or Path(project).name != project:
                raise ValueError("Invalid snapshot project")
            # Export publication and local expiration use this same lock.
            with (root / ".backup.lock").open("rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH)
                source = root / "postgres"
                if source.is_symlink():
                    raise ValueError("Symlinked snapshot export")
                start, expires = metadata(source)
                if sum(path.stat().st_size for path in source.iterdir()) > config["maxRestoreBytes"]:
                    raise ValueError("Snapshot export exceeds restore size guardrail")
                if start > time.time() or time.time() >= expires - config["expirySafetySeconds"]:
                    raise ValueError("Snapshot export is stale or dated in the future")
                fingerprint = hashlib.sha256((source / "checksums.sha256").read_bytes()).hexdigest()
                matching = next((snapshot for snapshot in snapshots if f"project:{project}" in snapshot.get("tags", []) and "dataset:postgres" in snapshot.get("tags", []) and f"checksum:{fingerprint}" in snapshot.get("tags", [])), None)
                if matching:
                    snapshot_id = matching["id"]
                else:
                    arguments = ["backup", "--json", "--host", os.environ["BACKREST_INSTANCE"]]
                    for tag in [MANAGED_TAG, f"created-by:{os.environ['BACKREST_INSTANCE']}", f"project:{project}", "dataset:postgres", f"plan:{project}-postgres", f"expires-at:{expires}", f"checksum:{fingerprint}"]:
                        arguments += ["--tag", tag]
                    output = restic(arguments + [str(source)], config)
                    snapshot_id = next(json.loads(line)["snapshot_id"] for line in output.splitlines() if json.loads(line).get("message_type") == "summary")
                values.update(exportTimestamp=start, snapshotTimestamp=start)
                if values.get("validatedSnapshot") != snapshot_id:
                    validate_snapshot(source, snapshot_id, expires, config, restic, run)
                    values.update(validatedSnapshot=snapshot_id, validationTimestamp=int(time.time()))
                values["success"] = 1
        except Exception as error:
            values["success"] = 0
            failures.append(f"{project}: {type(error).__name__}")
    write_metrics(config, results)
    if failures:
        raise RuntimeError("Snapshot export upload/validation failed: " + "; ".join(failures))


def write_metrics(config, results):
    lines = []
    for entry in config.get("snapshotProjects", []):
        project = entry["project"]
        if not project_running(project, config["metricsDirectory"]):
            continue
        values = results.get(project, {})
        if not entry.get("required", False) and not values:
            continue
        for key, suffix in [("success", "success"), ("exportTimestamp", "export_timestamp_seconds"), ("snapshotTimestamp", "snapshot_timestamp_seconds"), ("validationTimestamp", "validation_timestamp_seconds")]:
            lines.append(f'prodenv_backup_short_snapshot_{suffix}{{project="{project}"}} {values.get(key, 0)}')
    target = Path(config["metricsDirectory"]) / "short-snapshots.prom"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text("\n".join(lines) + "\n")
    temporary.chmod(0o644)
    temporary.replace(target)
