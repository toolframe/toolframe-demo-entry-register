"""Test the source and installed candidate with the same published dependencies."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run(*args: str | Path, cwd: Path, env: dict[str, str]) -> None:
    command = [str(arg) for arg in args]
    print(f"+ {shlex.join(command)}", flush=True)
    subprocess.run(command, cwd=cwd, env=env, check=True)


def snapshot(source: Path, destination: Path) -> None:
    """Include current tracked and unignored edits, without copying local build state."""
    paths = subprocess.check_output(
        [
            "git",
            "-C",
            str(source),
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ]
    )
    for item in set(paths.split(b"\0")) - {b""}:
        relative = Path(os.fsdecode(item))
        original = source / relative
        if original.is_file():
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(original, target)


def validate(source: Path, work: Path, output: Path) -> None:
    project = work / source.name
    snapshot(source, project)

    env = os.environ.copy()
    for name in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env.update(
        UV_PYTHON=sys.executable,
        UV_PROJECT_ENVIRONMENT=str(work / "test-env"),
        UV_CACHE_DIR=env.get("UV_CACHE_DIR", str(work / "uv-cache")),
        UV_NO_PROGRESS="1",
        PYTHONNOUSERSITE="1",
    )

    def call(*args: str | Path, cwd: Path = project) -> None:
        run(*args, cwd=cwd, env=env)

    dist = work / "dist"
    call("uv", "build", "--no-sources", "--out-dir", dist)
    (wheel,) = dist.glob("*.whl")
    (sdist,) = dist.glob("*.tar.gz")
    selection = Path(
        os.environ.get("TOOLFRAME_CI_SELECTION", work / "selection")
    ).resolve()
    constraints = work / "wheel-constraints.txt"
    call(
        sys.executable,
        project / "scripts/ci_dependencies.py",
        "select",
        wheel,
        selection,
        "--install-constraints",
        constraints,
    )
    call("uv", "venv", work / "test-env")
    test_python = work / "test-env/bin/python"
    call(
        "uv",
        "pip",
        "install",
        "--no-sources",
        "--python",
        test_python,
        "--constraint",
        constraints,
        "--group",
        "dev",
        "--editable",
        f"{project}[ui]",
    )
    if os.environ.get("TOOLFRAME_CI_RUFF_CHECKED") != "1":
        call(test_python, "-m", "ruff", "check", ".")
        call(test_python, "-m", "ruff", "format", "--check", "src", "tests", "scripts")
    call(test_python, "-m", "pytest", "-q")

    call("uv", "venv", work / "metadata-env")
    metadata_python = work / "metadata-env/bin/python"
    call("uv", "pip", "install", "--python", metadata_python, "twine==7.0.0")
    call(metadata_python, "-m", "twine", "check", "--strict", wheel, sdist)

    call("uv", "venv", work / "wheel-env")
    wheel_python = work / "wheel-env/bin/python"
    wheel_run = work / "wheel-run"
    wheel_run.mkdir()
    call(
        "uv",
        "pip",
        "install",
        "--python",
        wheel_python,
        "--constraint",
        constraints,
        wheel,
        cwd=wheel_run,
    )
    call("uv", "pip", "check", "--python", wheel_python, cwd=wheel_run)
    call(
        wheel_python,
        "-I",
        project / "scripts/verify_wheel.py",
        project,
        dist,
        cwd=wheel_run,
    )

    # Exercise the installed wheel's page and storage integration as well as source tests.
    call(
        "uv",
        "pip",
        "install",
        "--python",
        wheel_python,
        "--constraint",
        constraints,
        "--group",
        "dev",
        "--no-sources",
        f"{wheel}[ui]",
    )
    call("uv", "pip", "check", "--python", wheel_python, cwd=wheel_run)
    installed_tests = work / "installed-tests"
    shutil.copytree(
        project / "tests", installed_tests, ignore=shutil.ignore_patterns("__pycache__")
    )
    call(
        wheel_python,
        "-I",
        "-m",
        "pytest",
        "-q",
        "--import-mode=importlib",
        "-c",
        project / "pyproject.toml",
        installed_tests,
        cwd=wheel_run,
    )

    output.mkdir(parents=True, exist_ok=True)
    for artifact in (wheel, sdist):
        shutil.copy2(artifact, output / artifact.name)
    print(f"Validated distributions: {output}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", required=True, type=Path, help="New or empty artifact directory"
    )
    parser.add_argument(
        "--keep-workdir",
        action="store_true",
        help="Keep temporary environments for inspection",
    )
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 14):
        parser.error("Run this command with Python 3.14 (CI uses 3.14.7).")
    source = Path(__file__).resolve().parents[1]
    output = args.output_dir.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error(
            "--output-dir must be absent or empty; existing artifacts are never reused."
        )
    work = Path(tempfile.mkdtemp(prefix="entry-register-ci-"))
    print(f"Isolated workspace: {work}", flush=True)
    try:
        validate(source, work, output)
    finally:
        if args.keep_workdir:
            print(f"Kept isolated workspace: {work}", flush=True)
        else:
            shutil.rmtree(work)


if __name__ == "__main__":
    main()
