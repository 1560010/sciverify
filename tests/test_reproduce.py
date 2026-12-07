import subprocess
from pathlib import Path

from sciverify.reproduce import reproduce_repo


def test_reproduce_local_git_repo(tmp_path: Path) -> None:
    src = Path(__file__).resolve().parents[1] / "examples" / "sample_repo"
    repo = tmp_path / "sample_repo"
    # Copy sample files into a fresh git repo so clone works over file://
    repo.mkdir()
    (repo / "main.py").write_text((src / "main.py").read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "requirements.txt").write_text("# none\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    url = repo.as_uri()
    result = reproduce_repo(url, timeout=120, work_root=tmp_path / "work")
    assert result.attempted is True
    assert result.backend == "venv"
    assert result.success is True, result.log_tail or result.error
