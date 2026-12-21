import tempfile
import time
import unittest
from pathlib import Path

from project_status import project_running


def write_health(directory, projects, stamp=None, collected=1):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    lines = [
        f"prodenv_health_last_run_timestamp_seconds {int(time.time()) if stamp is None else stamp}",
        f'prodenv_health_collector_success{{collector="system"}} {collected}',
    ]
    for project, running in projects.items():
        lines.append(f'prodenv_health_container_running{{name="{project}-db-1",project="{project}",service="db"}} {running}')
        lines.append(f'prodenv_health_container_running{{name="{project}-postgres-export-1",project="{project}",service="postgres-export"}} 1')
    (directory / "host-health.prom").write_text("\n".join(lines) + "\n")


class ProjectStatusTest(unittest.TestCase):
    def test_stopped_and_removed_apps_resume_when_running(self):
        with tempfile.TemporaryDirectory() as directory:
            write_health(directory, {"app-prod": 0, "app-prod-other": 1})
            self.assertFalse(project_running("app-prod", directory))
            self.assertFalse(project_running("removed-app", directory))
            self.assertTrue(project_running("app-prod-other", directory))
            write_health(directory, {"app-prod": 1})
            self.assertTrue(project_running("app-prod", directory))

    def test_unavailable_or_stale_inventory_does_not_disable_backups(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertTrue(project_running("app", directory))
            for stamp, collected in [(time.time() - 601, 1), (time.time() + 60, 1), (time.time(), 0)]:
                with self.subTest(stamp=stamp, collected=collected):
                    write_health(directory, {"app": 0}, stamp=stamp, collected=collected)
                    self.assertTrue(project_running("app", directory))
