"""Tests for scripts/sync_manifest.py."""

import importlib.util
import json
from pathlib import Path

import pytest

# Imported so the autouse conftest patches can resolve their targets.
from custom_components import moonraker  # noqa: F401

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "sync_manifest.py"
_spec = importlib.util.spec_from_file_location("sync_manifest", SCRIPT)
sync_manifest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync_manifest)


@pytest.fixture(name="files")
def files_fixture(tmp_path, monkeypatch):
    """Point the script at temporary files."""
    requirements = tmp_path / "requirements.txt"
    manifest = tmp_path / "manifest.json"
    requirements.write_text("ruff==1.0.0\nmoonraker-api==4.1.2\n")
    manifest.write_text(
        '{\n  "requirements": ["moonraker-api==4.1.1"],\n  "version": "1.16.0"\n}\n'
    )
    monkeypatch.setattr(sync_manifest, "REQUIREMENTS", requirements)
    monkeypatch.setattr(sync_manifest, "MANIFEST", manifest)
    return requirements, manifest


@pytest.mark.parametrize(
    ("pin", "version"),
    [
        ("4.1.2", "4.1.2"),
        ("4.1.1", "4.1.1"),
        ("5.0.0rc1", "5.0.0rc1"),
        ("5.0.0-1", "5.0.0-1"),
        ("5.0.0+local.1", "5.0.0+local.1"),
        ("4.1.2  # comment", "4.1.2"),
    ],
)
def test_sync(files, capsys, pin, version):
    """The pinned version is copied and the rest of the manifest is kept."""
    requirements, manifest = files
    requirements.write_text(f"ruff==1.0.0\nmoonraker-api=={pin}\n")

    assert sync_manifest.main() == 0
    assert capsys.readouterr().out == f"{version}\n"
    assert json.loads(manifest.read_text()) == {
        "requirements": [f"moonraker-api=={version}"],
        "version": "1.16.0",
    }


@pytest.mark.parametrize("line", ["", "moonraker-api>=4.1.2", 'moonraker-api==4"$(x)'])
def test_invalid_pin(files, capsys, line):
    """A missing or malformed pin fails and leaves the manifest alone."""
    requirements, manifest = files
    before = manifest.read_text()
    requirements.write_text(f"{line}\n")

    assert sync_manifest.main() == 1
    assert "No valid moonraker-api pin" in capsys.readouterr().err
    assert manifest.read_text() == before


def test_missing_manifest_requirement(files, capsys):
    """A manifest without the requirement fails."""
    _, manifest = files
    manifest.write_text('{"requirements": []}\n')

    assert sync_manifest.main() == 1
    assert "Expected one moonraker-api requirement" in capsys.readouterr().err
