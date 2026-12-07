"""Clone a GitHub repo and attempt a simple isolated run (Docker → venv fallback)."""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = 180
_SANDBOX_IMAGE = "sciverify-sandbox:latest"
_REPO_IMAGE = "sciverify-tmp:latest"


@dataclass
class ReproduceResult:
    attempted: bool
    success: bool
    backend: str  # docker | venv | none | skipped
    repo_url: str | None = None
    workdir: str | None = None
    command: str | None = None
    exit_code: int | None = None
    log_tail: str = ""
    error: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class _DockerStatus:
    available: bool
    detail: str


def reproduce_repo(
    repo_url: str | None,
    *,
    timeout: int = _DEFAULT_TIMEOUT,
    work_root: str | Path | None = None,
) -> ReproduceResult:
    """Clone repo_url and run the simplest plausible entrypoint."""
    if not repo_url:
        return ReproduceResult(
            attempted=False,
            success=False,
            backend="skipped",
            notes=["No --repo URL provided; reproduce step skipped."],
        )

    if not _looks_like_git_url(repo_url):
        return ReproduceResult(
            attempted=False,
            success=False,
            backend="none",
            repo_url=repo_url,
            error="Repo URL does not look like a git HTTPS URL.",
        )

    root = Path(work_root) if work_root else Path(tempfile.mkdtemp(prefix="sciverify-"))
    root.mkdir(parents=True, exist_ok=True)
    clone_dir = root / "repo"

    logger.info("Cloning %s into %s", repo_url, clone_dir)
    clone = _run(["git", "clone", "--depth", "1", repo_url, str(clone_dir)], timeout=timeout)
    if clone.returncode != 0:
        return ReproduceResult(
            attempted=True,
            success=False,
            backend="none",
            repo_url=repo_url,
            workdir=str(root),
            command="git clone",
            exit_code=clone.returncode,
            log_tail=_tail(clone.stdout + clone.stderr),
            error="git clone failed",
        )

    docker = _docker_status()
    if docker.available:
        result = _run_with_docker(clone_dir, repo_url=repo_url, timeout=timeout)
        if result.attempted:
            result.workdir = str(root)
            return result
        # Declined (no usable Docker path) → fall through to venv with notes.
        carry_notes = list(result.notes)
        logger.info("Docker path declined (%s); falling back to venv.", "; ".join(carry_notes) or "no attempt")
        venv_result = _run_with_venv(clone_dir, repo_url=repo_url, timeout=timeout, workdir=str(root))
        venv_result.notes = carry_notes + list(venv_result.notes)
        return venv_result

    logger.info("Docker unavailable (%s); using venv fallback.", docker.detail)
    venv_result = _run_with_venv(clone_dir, repo_url=repo_url, timeout=timeout, workdir=str(root))
    venv_result.notes = [f"Docker unavailable: {docker.detail}", *venv_result.notes]
    return venv_result


def _looks_like_git_url(url: str) -> bool:
    parsed = urlparse(url)
    # file:// allowed for local fixture tests; http(s)/git for remotes.
    if parsed.scheme == "file":
        return bool(parsed.path)
    return parsed.scheme in {"http", "https", "git"} and bool(parsed.netloc)


def _docker_status() -> _DockerStatus:
    """Return whether the Docker CLI + daemon are usable for reproduce."""
    if shutil.which("docker") is None:
        detail = "docker binary not found on PATH"
        logger.info("Docker check failed: %s", detail)
        return _DockerStatus(False, detail)

    probe = _run(["docker", "info"], timeout=20)
    if probe.returncode != 0:
        err = (_tail(probe.stderr or probe.stdout, 300) or "docker info failed").strip()
        detail = f"docker daemon not reachable ({err})"
        logger.info("Docker check failed: %s", detail)
        return _DockerStatus(False, detail)

    return _DockerStatus(True, "docker CLI and daemon available")


def _docker_available() -> bool:
    """Backward-compatible boolean probe used by tests/callers."""
    return _docker_status().available


def _run_with_docker(clone_dir: Path, *, repo_url: str, timeout: int) -> ReproduceResult:
    """Prefer the repo Dockerfile; otherwise use SciVerify's docker/ sandbox image."""
    dockerfile = clone_dir / "Dockerfile"
    if dockerfile.is_file():
        logger.info("Building from repo Dockerfile at %s", dockerfile)
        build = _run(["docker", "build", "-t", _REPO_IMAGE, "."], cwd=clone_dir, timeout=timeout)
        if build.returncode != 0:
            return ReproduceResult(
                attempted=True,
                success=False,
                backend="docker",
                repo_url=repo_url,
                command="docker build",
                exit_code=build.returncode,
                log_tail=_tail(build.stdout + build.stderr),
                error="docker build failed",
                notes=["Used target repo Dockerfile."],
            )

        run = _run(["docker", "run", "--rm", _REPO_IMAGE], cwd=clone_dir, timeout=timeout)
        return ReproduceResult(
            attempted=True,
            success=run.returncode == 0,
            backend="docker",
            repo_url=repo_url,
            command="docker run",
            exit_code=run.returncode,
            log_tail=_tail(run.stdout + run.stderr),
            error=None if run.returncode == 0 else "docker run failed",
            notes=["Used target repo Dockerfile."],
        )

    return _run_with_sandbox_image(clone_dir, repo_url=repo_url, timeout=timeout)


def _run_with_sandbox_image(clone_dir: Path, *, repo_url: str, timeout: int) -> ReproduceResult:
    """Build SciVerify docker/ assets and run a guessed entrypoint with a volume mount."""
    docker_dir = _find_docker_assets()
    if docker_dir is None:
        return ReproduceResult(
            attempted=False,
            success=False,
            backend="docker",
            repo_url=repo_url,
            notes=[
                "No Dockerfile in repo and SciVerify docker/ assets not found; falling back to venv.",
            ],
        )

    entrypoint = _guess_entrypoint(clone_dir)
    if not entrypoint:
        return ReproduceResult(
            attempted=False,
            success=False,
            backend="docker",
            repo_url=repo_url,
            notes=[
                "No Dockerfile in repo and could not guess a Python entrypoint for sandbox run; "
                "falling back to venv.",
            ],
        )

    logger.info("Building SciVerify sandbox image from %s", docker_dir)
    build = _run(
        ["docker", "build", "-t", _SANDBOX_IMAGE, "-f", str(docker_dir / "Dockerfile"), str(docker_dir)],
        timeout=timeout,
    )
    if build.returncode != 0:
        return ReproduceResult(
            attempted=True,
            success=False,
            backend="docker",
            repo_url=repo_url,
            command=f"docker build -t {_SANDBOX_IMAGE}",
            exit_code=build.returncode,
            log_tail=_tail(build.stdout + build.stderr),
            error="docker sandbox build failed",
            notes=[f"Built from SciVerify assets at {docker_dir}."],
        )

    shell_steps: list[str] = []
    if (clone_dir / "requirements.txt").is_file():
        shell_steps.append("pip install --no-cache-dir -r requirements.txt")
    shell_steps.append(" ".join(shlex.quote(part) for part in entrypoint))
    shell = " && ".join(shell_steps)

    abs_clone = str(clone_dir.resolve())
    run_cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{abs_clone}:/work",
        "-w",
        "/work",
        _SANDBOX_IMAGE,
        "bash",
        "-lc",
        shell,
    ]
    logger.info("Running sandbox reproduce: %s", run_cmd)
    run = _run(run_cmd, timeout=timeout)
    return ReproduceResult(
        attempted=True,
        success=run.returncode == 0,
        backend="docker",
        repo_url=repo_url,
        command=" ".join(run_cmd),
        exit_code=run.returncode,
        log_tail=_tail(run.stdout + run.stderr),
        error=None if run.returncode == 0 else "docker sandbox run failed",
        notes=[
            f"No Dockerfile in repo; used SciVerify sandbox image from {docker_dir}.",
            f"Entrypoint: {' '.join(entrypoint)}",
        ],
    )


def _find_docker_assets() -> Path | None:
    """Locate the repo's docker/ directory (editable install or CWD checkout)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "docker" / "Dockerfile"
        if candidate.is_file():
            return candidate.parent
    cwd_candidate = Path.cwd() / "docker" / "Dockerfile"
    if cwd_candidate.is_file():
        return cwd_candidate.parent
    env = os.environ.get("SCIVERIFY_DOCKER_DIR")
    if env:
        env_path = Path(env)
        if (env_path / "Dockerfile").is_file():
            return env_path
        if env_path.name == "Dockerfile" and env_path.is_file():
            return env_path.parent
    return None


def _run_with_venv(clone_dir: Path, *, repo_url: str, timeout: int, workdir: str) -> ReproduceResult:
    """Create a throwaway venv, install deps if present, run a guessed entrypoint."""
    notes: list[str] = ["Using subprocess + venv (Docker unavailable or unused)."]
    venv_dir = clone_dir / ".sciverify-venv"
    py = _venv_python(venv_dir)

    create = _run([os.sys.executable, "-m", "venv", str(venv_dir)], timeout=timeout)
    if create.returncode != 0:
        # Common on minimal Debian/Ubuntu images without python3-venv / ensurepip.
        notes.append(
            "venv creation failed; falling back to the current interpreter "
            f"({os.sys.executable}). Install python3-venv for isolation."
        )
        logger.warning("venv creation failed; using system interpreter. %s", _tail(create.stderr, 200))
        py = Path(os.sys.executable)
        use_isolated_venv = False
    else:
        use_isolated_venv = True

    req = clone_dir / "requirements.txt"
    if req.is_file():
        notes.append("Installing requirements.txt")
        pip = _run([str(py), "-m", "pip", "install", "-r", str(req)], cwd=clone_dir, timeout=timeout)
        if pip.returncode != 0:
            return ReproduceResult(
                attempted=True,
                success=False,
                backend="venv",
                repo_url=repo_url,
                workdir=workdir,
                command="pip install -r requirements.txt",
                exit_code=pip.returncode,
                log_tail=_tail(pip.stdout + pip.stderr),
                error="dependency install failed",
                notes=notes,
            )
    else:
        notes.append("No requirements.txt; running without extra installs.")

    cmd = _guess_entrypoint(clone_dir)
    if not cmd:
        return ReproduceResult(
            attempted=True,
            success=False,
            backend="venv",
            repo_url=repo_url,
            workdir=workdir,
            error="Could not guess a Python entrypoint (main.py / demo.py / run.py / __main__).",
            notes=notes,
        )

    # Replace leading 'python' with the chosen interpreter (venv or fallback).
    if cmd[0] in {"python", "python3"}:
        cmd = [str(py), *cmd[1:]]
    if use_isolated_venv:
        notes.append(f"Using isolated venv at {venv_dir}")

    logger.info("Running reproduce command: %s", cmd)
    run = _run(cmd, cwd=clone_dir, timeout=timeout)
    return ReproduceResult(
        attempted=True,
        success=run.returncode == 0,
        backend="venv",
        repo_url=repo_url,
        workdir=workdir,
        command=" ".join(cmd),
        exit_code=run.returncode,
        log_tail=_tail(run.stdout + run.stderr),
        error=None if run.returncode == 0 else "entrypoint exited non-zero",
        notes=notes,
    )


def _guess_entrypoint(clone_dir: Path) -> list[str] | None:
    for name in ("main.py", "demo.py", "run.py", "reproduce.py", "example.py"):
        if (clone_dir / name).is_file():
            return ["python", name]
    # package-style: python -m pkg if only one top-level package with __main__.py
    for child in clone_dir.iterdir():
        if child.is_dir() and (child / "__main__.py").is_file():
            return ["python", "-m", child.name]
    # pytest as last resort for tiny sample repos
    if (clone_dir / "tests").is_dir() or any(clone_dir.glob("test_*.py")):
        return ["python", "-m", "pytest", "-q"]
    return None


def _venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _run(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = _DEFAULT_TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    logger.debug("Running %s (cwd=%s)", cmd, cwd)
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") + (exc.stderr or "")
        return subprocess.CompletedProcess(cmd, returncode=124, stdout=out, stderr="timeout")
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(cmd, returncode=127, stdout="", stderr=str(exc))


def _tail(text: str, n: int = 4000) -> str:
    text = text or ""
    return text[-n:]
