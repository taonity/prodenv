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

import snapshot_exports as snapshots
from test_project_status import write_health


class SnapshotExportsTest(unittest.TestCase):
    def test_stopped_app_skips_missing_exports_and_resumes_after_start(self):
        write_health(self.config["metricsDirectory"], {"artist-insight-service-prod": 0})
        state = {"snapshotExports": {"artist-insight-service-prod": {"success": 0}}}
        restic = mock.Mock(return_value="[]")
        snapshots.backup_exports(self.config, state, restic, mock.Mock())
        metrics = Path(self.config["metricsDirectory"]) / "short-snapshots.prom"
        self.assertNotIn("artist-insight-service-prod", metrics.read_text())
        write_health(self.config["metricsDirectory"], {"artist-insight-service-prod": 1})
        with self.assertRaises(RuntimeError):
            snapshots.backup_exports(self.config, state, restic, mock.Mock())
        self.assertIn('success{project="artist-insight-service-prod"} 0', metrics.read_text())

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = {"coreRoot": str(self.root / "core"), "stateDirectory": str(self.root / "state"), "metricsDirectory": str(self.root / "metrics"), "snapshotProjects": [{"project": "artist-insight-service-prod", "required": True}], "expirySafetySeconds": 3600, "maxRestoreBytes": 1000000}
        Path(self.config["stateDirectory"]).mkdir()

    def export(self, start=None):
        start = int(time.time()) if start is None else start
        project = Path(self.config["coreRoot"]) / "artist-insight-service-prod"
        directory = project / "postgres"
        directory.mkdir(parents=True)
        (project / ".backup.lock").touch()
        (directory / "database.dump").write_bytes(b"fictional personal data")
        (directory / "globals.sql").write_bytes(b"roles")
        stamp = datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        (directory / "metadata.txt").write_text(f"created_at={stamp}\nexpires_at={start + 43200}\n")
        (directory / "checksums.sha256").write_text("".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in sorted(directory.iterdir())))
        return directory, start

    def test_expiry_is_anchored_to_database_snapshot_not_upload_time(self):
        directory, start = self.export(int(time.time()) - 1000)
        restic = mock.Mock(side_effect=["[]", '{"message_type":"summary","snapshot_id":"new"}'])
        state = {}
        with mock.patch.dict(os.environ, BACKREST_INSTANCE="test"), mock.patch.object(snapshots, "validate_snapshot"):
            snapshots.backup_exports(self.config, state, restic, mock.Mock())
        arguments = restic.call_args_list[1].args[0]
        self.assertIn(f"expires-at:{start + 43200}", arguments)
        self.assertEqual(arguments[-1], str(directory))
        self.assertEqual(state["snapshotExports"]["artist-insight-service-prod"]["snapshotTimestamp"], start)

    def test_stale_export_and_missing_required_export_fail_with_metrics(self):
        restic = mock.Mock(return_value="[]")
        state = {}
        with self.assertRaises(RuntimeError):
            snapshots.backup_exports(self.config, state, restic, mock.Mock())
        self.assertIn('success{project="artist-insight-service-prod"} 0', (Path(self.config["metricsDirectory"]) / "short-snapshots.prom").read_text())
        self.export(int(time.time()) - 43200)
        with self.assertRaises(RuntimeError):
            snapshots.backup_exports(self.config, state, restic, mock.Mock())
        self.assertEqual(restic.call_count, 2)  # Only list; neither case uploads data.

    def test_identical_snapshot_is_reused_and_validated_only_once(self):
        directory, _ = self.export()
        fingerprint = hashlib.sha256((directory / "checksums.sha256").read_bytes()).hexdigest()
        remote = {"id": "existing", "tags": ["project:artist-insight-service-prod", "dataset:postgres", f"checksum:{fingerprint}"]}
        restic = mock.Mock(return_value=json.dumps([remote]))
        state = {}
        with mock.patch.object(snapshots, "validate_snapshot") as validate:
            snapshots.backup_exports(self.config, state, restic, mock.Mock())
            snapshots.backup_exports(self.config, state, restic, mock.Mock())
        self.assertEqual(validate.call_count, 1)
        self.assertTrue(all(call.args[0][0] == "snapshots" for call in restic.call_args_list))

    def test_legacy_migration_retries_failed_prune_before_recording_completion(self):
        restic = mock.Mock(side_effect=["", subprocess.TimeoutExpired("prune", 1)])
        marker = Path(self.config["stateDirectory"]) / "artist-insight-legacy-scrub-v1.done"
        with self.assertRaises(subprocess.TimeoutExpired):
            snapshots.expire_legacy(self.config, restic)
        self.assertFalse(marker.exists())
        restic = mock.Mock(return_value="")
        snapshots.expire_legacy(self.config, restic)
        snapshots.expire_legacy(self.config, restic)
        self.assertEqual(restic.call_count, 2)
        self.assertEqual(restic.call_args_list[0].args[0], ["rewrite", "--exclude", "/userdata/artist-insight*", "--forget"])
        self.assertEqual(restic.call_args_list[1].args[0], ["prune", "--max-unused", "0"])
        self.assertEqual(restic.call_args.args[1]["repositorySuffix"], "")

    def test_manifest_tampering_is_rejected(self):
        directory, _ = self.export()
        (directory / "metadata.txt").write_text("expires_at=999999999999\n")
        with self.assertRaisesRegex(ValueError, "checksum"):
            snapshots.metadata(directory)


if __name__ == "__main__":
    unittest.main()
