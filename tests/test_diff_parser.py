import subprocess

from docsentinel.diff_parser import detect_code_changes


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _init_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    return repo


def test_detect_code_changes_finds_signature_change(tmp_path):
    repo = _init_repo(tmp_path)
    f = repo / "payments.py"

    f.write_text('def process_payment(amount):\n    return amount\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    base_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()

    f.write_text('def process_payment(amount, currency="USD"):\n    return amount\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "add currency")
    head_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()

    changes = detect_code_changes(str(repo), base_sha, head_sha)
    chunk_ids = {c.chunk_id for c in changes}

    assert "payments.py::process_payment" in chunk_ids
    change = next(c for c in changes if c.chunk_id == "payments.py::process_payment")
    assert change.change_type == "modified"


def test_detect_code_changes_ignores_unrelated_function(tmp_path):
    repo = _init_repo(tmp_path)
    f = repo / "payments.py"
    f.write_text(
        'def process_payment(amount):\n    return amount\n\n\n'
        'def refund(amount):\n    return -amount\n'
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    base_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()

    f.write_text(
        'def process_payment(amount, currency="USD"):\n    return amount\n\n\n'
        'def refund(amount):\n    return -amount\n'
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "change payment only")
    head_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()

    changes = detect_code_changes(str(repo), base_sha, head_sha)
    chunk_ids = {c.chunk_id for c in changes}

    assert "payments.py::process_payment" in chunk_ids
    assert "payments.py::refund" not in chunk_ids
