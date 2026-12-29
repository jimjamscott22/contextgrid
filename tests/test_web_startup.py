"""The legacy UI must start as a script: `python web/app.py`."""

import os
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "web" / "app.py"


def test_web_app_imports_without_repo_root_on_path(tmp_path):
    """Run in a fresh interpreter: pytest itself already has the repo root on sys.path."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    # Any run_name but "__main__" loads the file without starting the server.
    code = "import runpy, sys; runpy.run_path(sys.argv[1], run_name='web_app')"
    result = subprocess.run(
        [sys.executable, "-c", code, str(APP)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
