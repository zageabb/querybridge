import shutil
import subprocess
from pathlib import Path

import pytest


def test_source_editor_javascript():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node unavailable; hosted and ForgeBridge CI include Node")
    root = Path(__file__).resolve().parents[1]
    subprocess.run([node, "--check", str(root / "static/v3-source-editor.js")], check=True)
    subprocess.run([node, str(root / "tests/test_v3_source_editor.cjs")], check=True, cwd=root)
