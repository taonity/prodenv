"""Encrypted repository checks; run with RUN_RESTIC_INTEGRATION=1 and restic on PATH."""
import hashlib
import json
import os
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import snapshot_exports
import worker


@unittest.skipUnless(os.environ.get("RUN_RESTIC_INTEGRATION") == "1" or os.environ.get("RUN_BACKUP_INTEGRATION") == "1", "Enable encrypted repository integration checks explicitly")
class SnapshotResticTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        password = self.root / "password"
        password.write_text("fictional integration password")
        self.environment = mock.patch.dict(os.environ, BACKREST_REPOSITORY_URI=str(self.root / "repo"), RESTIC_PASSWORD_FILE=str(password), BACKREST_INSTANCE="fixture")
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.config = {"repositorySuffix": "-retained", "commandTimeoutSeconds": 60, "coreRoot": str(self.root / "userdata"), "stagingRoot": str(self.root / "cohorts"), "stateDirectory": str(self.root / "state"), "metricsDirectory": str(self.root / "metrics"), "allowedProjects": [], "snapshotProjects": [{"project": "artist-insight-fixture", "required": True}], "expirySafetySeconds": 3600, "maxRestoreBytes": 1000000}
        Path(self.config["stateDirectory"]).mkdir()

    def test_legacy_rewrite_preserves_other_projects_and_prunes_artist_blobs(self):
        config = {**self.config, "repositorySuffix": ""}
        worker.restic(["init"], config)
        artist = Path(config["coreRoot"]) / "artist-insight-fixture/postgres/database.dump"
        other = Path(config["coreRoot"]) / "another-project/postgres/database.dump"
        for path, content in [(artist, "unique fictional private Spotify account"), (other, "keep this unrelated project")]:
            path.parent.mkdir(parents=True)
            path.write_text(content)
        output = worker.restic(["backup", "--json", config["coreRoot"]], config)
        snapshot = next(json.loads(line)["snapshot_id"] for line in output.splitlines() if json.loads(line).get("message_type") == "summary")
        nodes = json.loads(worker.restic(["cat", "tree", f"{snapshot}:{artist.parent}"], config))["nodes"]
        node = next(node for node in nodes if node["name"] == artist.name)
        blob = node["content"][0]
        with mock.patch.object(snapshot_exports, "LEGACY_EXCLUDE", str(Path(config["coreRoot"]) / "artist-insight*")):
            snapshot_exports.expire_legacy(self.config, worker.restic)
        self.assertEqual(worker.restic(["dump", "latest", str(other)], config), "keep this unrelated project")
        with self.assertRaises(subprocess.CalledProcessError):
            worker.restic(["cat", "blob", blob], config)

    def test_whole_dump_round_trip_expires_without_new_exports(self):
        worker.restic(["init"], self.config)
        source = Path(self.config["coreRoot"]) / "artist-insight-fixture/postgres"
        source.mkdir(parents=True)
        (source.parent / ".backup.lock").touch()
        start = int(time.time())
        stamp = datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        (source / "database.dump").write_text("fictional dump contents")
        (source / "globals.sql").write_text("fictional roles")
        (source / "metadata.txt").write_text(f"created_at={stamp}\nexpires_at={start + 43200}\n")
        (source / "checksums.sha256").write_text("".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in sorted(source.iterdir())))
        state = {}
        with mock.patch.object(snapshot_exports, "validate_snapshot"):
            snapshot_exports.backup_exports(self.config, state, worker.restic, worker.run)
        snapshot_id = state["snapshotExports"]["artist-insight-fixture"]["validatedSnapshot"]
        with tempfile.TemporaryDirectory(dir=self.root) as target:
            worker.restic(["restore", snapshot_id, "--target", target], self.config)
            restored = Path(target) / str(source).lstrip("/")
            self.assertEqual((restored / "database.dump").read_text(), "fictional dump contents")
        with mock.patch.object(worker.time, "time", return_value=start + 43200):
            self.assertEqual(worker.expire(self.config), 1)
        self.assertEqual(json.loads(worker.restic(["snapshots", "--json"], self.config)) or [], [])


if __name__ == "__main__":
    unittest.main()
