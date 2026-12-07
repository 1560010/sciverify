import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from sciverify.reproduce import reproduce_repo
from sciverify.reproduce import runner as runner_mod


def _make_git_repo(tmp_path: Path, *, with_dockerfile: bool = False) -> Path:
    src = Path(__file__).resolve().parents[1] / "examples" / "sample_repo"
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    (repo / "main.py").write_text((src / "main.py").read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "requirements.txt").write_text("# none\n", encoding="utf-8")
    if with_dockerfile:
        (repo / "Dockerfile").write_text(
            "FROM python:3.11-slim\nWORKDIR /app\nCOPY main.py .\nCMD [\"python\", \"main.py\"]\n",
            encoding="utf-8",
        )
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    return repo


def test_reproduce_local_git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Force venv path so CI without Docker stays deterministic.
    monkeypatch.setattr(runner_mod, "_docker_status", lambda: runner_mod._DockerStatus(False, "forced off in test"))
    repo = _make_git_repo(tmp_path)
    result = reproduce_repo(repo.as_uri(), timeout=120, work_root=tmp_path / "work")
    assert result.attempted is True
    assert result.backend == "venv"
    assert result.success is True, result.log_tail or result.error
    assert any("Docker unavailable" in n for n in result.notes)


def test_docker_unavailable_notes_are_clear(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        runner_mod,
        "_docker_status",
        lambda: runner_mod._DockerStatus(False, "docker binary not found on PATH"),
    )
    repo = _make_git_repo(tmp_path)
    result = reproduce_repo(repo.as_uri(), timeout=120, work_root=tmp_path / "work")
    assert result.backend == "venv"
    assert result.success is True
    assert result.notes[0].startswith("Docker unavailable:")


def test_sandbox_docker_path_when_no_repo_dockerfile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When Docker is up and the repo has no Dockerfile, use SciVerify docker/ sandbox."""
    repo = _make_git_repo(tmp_path, with_dockerfile=False)
    calls: list[list[str]] = []

    def fake_run(cmd, *, cwd=None, timeout=180):  # noqa: ANN001
        calls.append(list(cmd))
        joined = " ".join(cmd)
        if cmd[:2] == ["docker", "build"]:
            return SimpleNamespace(returncode=0, stdout="built\n", stderr="")
        if cmd[:2] == ["docker", "run"]:
            return SimpleNamespace(returncode=0, stdout="SciVerify sample repo OK\n", stderr="")
        if cmd[:3] == ["git", "clone", "--depth"]:
            # Perform a real local clone so the workdir looks like a repo.
            return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
        raise AssertionError(f"unexpected command: {joined}")

    monkeypatch.setattr(runner_mod, "_docker_status", lambda: runner_mod._DockerStatus(True, "ok"))
    monkeypatch.setattr(runner_mod, "_run", fake_run)

    result = reproduce_repo(repo.as_uri(), timeout=60, work_root=tmp_path / "work")
    assert result.attempted is True
    assert result.backend == "docker"
    assert result.success is True, result.error
    assert any("sandbox" in n.lower() for n in result.notes)
    assert any(c[:2] == ["docker", "build"] for c in calls)
    assert any(c[:2] == ["docker", "run"] for c in calls)
    # Volume mount of clone into /work
    run_cmds = [c for c in calls if c[:2] == ["docker", "run"]]
    assert any("-v" in c for c in run_cmds)


def test_repo_dockerfile_preferred(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _make_git_repo(tmp_path, with_dockerfile=True)
    builds: list[list[str]] = []

    def fake_run(cmd, *, cwd=None, timeout=180):  # noqa: ANN001
        if cmd[:2] == ["git", "clone"]:
            return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
        if cmd[:2] == ["docker", "build"]:
            builds.append(list(cmd))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if cmd[:2] == ["docker", "run"]:
            return SimpleNamespace(returncode=0, stdout="ok\n", stderr="")
        raise AssertionError(cmd)

    monkeypatch.setattr(runner_mod, "_docker_status", lambda: runner_mod._DockerStatus(True, "ok"))
    monkeypatch.setattr(runner_mod, "_run", fake_run)

    result = reproduce_repo(repo.as_uri(), timeout=60, work_root=tmp_path / "work")
    assert result.backend == "docker"
    assert result.success is True
    assert any("repo Dockerfile" in n for n in result.notes)
    assert builds and builds[0] == ["docker", "build", "-t", runner_mod._REPO_IMAGE, "."]


def test_find_docker_assets_locates_repo_dockerfile() -> None:
    assets = runner_mod._find_docker_assets()
    assert assets is not None
    assert (assets / "Dockerfile").is_file()
    text = (assets / "Dockerfile").read_text(encoding="utf-8")
    assert "python:3.11-slim" in text


@pytest.mark.skipif(not runner_mod._docker_available(), reason="Docker CLI/daemon not available on this VM")
def test_docker_smoke_sandbox_real(tmp_path: Path) -> None:
    """Optional live smoke: build sandbox image + run sample_repo when Docker works."""
    repo = _make_git_repo(tmp_path, with_dockerfile=False)
    result = reproduce_repo(repo.as_uri(), timeout=300, work_root=tmp_path / "work")
    assert result.attempted is True
    assert result.backend == "docker"
    assert result.success is True, result.log_tail or result.error
