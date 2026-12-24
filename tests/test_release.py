"""bin/release: the parts that can be checked without a build, GitHub or PyPI."""
import importlib.machinery
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "release"


def load(path=SCRIPT):
    loader = importlib.machinery.SourceFileLoader("release_script", str(path))
    spec = importlib.util.spec_from_loader("release_script", loader)
    module = importlib.util.module_from_spec(spec)
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


R = load()
LOG = "# Changelog\n\n## Unreleased\n\n- One\n- Two\n\n## 0.1.5 - 2026-01-01\n\n- Old\n"


def test_versions():
    assert R.parse("0.1.10") > R.parse("0.1.9")
    for bad in ("v0.1.6", "0.1", "0.1.6rc1", "0.01.6", "0.1.6 ", ""):
        with pytest.raises(R.Stop):
            R.parse(bad)


def test_both_version_files_agree_in_this_repo():
    R.parse(R.current_version({n: (R.ROOT / n).read_text(encoding="utf-8") for n in R.VERSION_LINES}))


def test_two_different_versions_stop():
    with pytest.raises(R.Stop, match="differs"):
        R.current_version({"pyproject.toml": 'version = "1.0.0"\n', "fallacy_detector/__init__.py": '__version__ = "1.0.1"\n'})


def test_the_changelog_section_is_dated_and_unreleased_left_empty():
    assert R.release_changelog(LOG, "0.1.6", "2026-02-03") == (
        "# Changelog\n\n## Unreleased\n\n## 0.1.6 - 2026-02-03\n\n- One\n- Two\n\n## 0.1.5 - 2026-01-01\n\n- Old\n")


@pytest.mark.parametrize("text, why", [
    ("# Changelog\n", "no .* heading"),
    ("## Unreleased\n\n## 0.1.5\n\n- Old\n", "nothing to release"),
    ("## Unreleased\n\n## 0.1.6\n\n- Done\n", "only your steps are left"),
    ("## Unreleased\n\n- New\n\n## 0.1.6\n\n- Done\n", "already has a section"),
])
def test_a_changelog_that_cannot_be_released(text, why):
    with pytest.raises(R.Stop, match=why):
        R.release_changelog(text, "0.1.6", "2026-02-03")


def test_an_unexpected_or_missing_file_is_named():
    R.compare("x.whl", ["a"], {"a"})
    with pytest.raises(R.Stop, match="unexpected: .env\n  missing: a"):
        R.compare("x.whl", [".env"], {"a"})


@pytest.mark.parametrize("branch, extra, why", [
    ("other", None, "You're on other"),
    ("master", "new.txt", "uncommitted changes"),
])
def test_refuses_the_wrong_branch_and_uncommitted_changes(tmp_path, branch, extra, why):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/release").write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", branch)
    git("add", ".")
    git("commit", "-q", "-m", "x")
    if extra:
        (tmp_path / extra).write_text("x", encoding="utf-8")
    r = subprocess.run([sys.executable, "bin/release", "0.1.6"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 1
    assert why in r.stderr and "Nothing was changed" in r.stderr
