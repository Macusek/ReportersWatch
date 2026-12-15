"""The distributable must fail closed if Git exposes private dev configuration."""

import importlib.util
import zipfile
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "package_beta", Path(__file__).resolve().parents[1] / "package_beta.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.mark.parametrize(
    "private", [".env", "backend/.env.local", "secrets/accounts.json", "key.pem"]
)
def test_private_git_visible_path_refuses_entire_package(
    tmp_path, monkeypatch, private
):
    monkeypatch.setattr(
        module.subprocess, "check_output", lambda *a, **k: private.encode() + b"\0"
    )
    output = tmp_path / "release.zip"
    with pytest.raises(ValueError, match="refusing package"):
        module.package(tmp_path, output)
    assert not output.exists()


def test_archive_excludes_ignored_private_files_and_preserves_env_template(
    tmp_path, monkeypatch
):
    (tmp_path / "README.md").write_text(
        "python scripts/configure_dev.py\ndocker compose up --build"
    )
    (tmp_path / ".env.example").write_text("RW_ENCRYPTION_KEY=\n")
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets/local.json").write_text("private-test-marker")
    monkeypatch.setattr(
        module.subprocess, "check_output", lambda *a, **k: b"README.md\0.env.example\0"
    )
    output = tmp_path / "release.zip"
    assert module.package(tmp_path, output) == 2
    with zipfile.ZipFile(output) as archive:
        assert sorted(archive.namelist()) == [
            "ReportersWatch/.env.example",
            "ReportersWatch/README.md",
        ]
        assert all(
            b"private-test-marker" not in archive.read(name)
            for name in archive.namelist()
        )


def test_beta_excludes_the_explicit_test_account_profile(tmp_path, monkeypatch):
    profile = "compose.uat-test.yaml"
    (tmp_path / profile).write_text("RW_ENABLE_TEST_ACCOUNT: 'true'")
    (tmp_path / "compose.yaml").write_text("services: {}")
    monkeypatch.setattr(
        module.subprocess,
        "check_output",
        lambda *a, **k: b"compose.yaml\0compose.uat-test.yaml\0",
    )
    output = tmp_path / "beta.zip"
    assert module.package(tmp_path, output) == 1
    with zipfile.ZipFile(output) as archive:
        assert archive.namelist() == ["ReportersWatch/compose.yaml"]
