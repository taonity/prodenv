import subprocess
from pathlib import Path


def project_running(project, metrics_directory):
    if not (Path(metrics_directory) / "host-health.prom").is_file():
        return True
    script = Path(__file__).resolve().parents[1] / "scripts/project-running.sh"
    try:
        result = subprocess.run(
            ["sh", str(script), project, str(metrics_directory)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return True
    return result.returncode != 1
