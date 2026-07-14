from docsentinel.change_filter import is_meaningful
from docsentinel.code_parser import parse_file
from docsentinel.diff_parser import CodeChange


def _chunk(source, name="payments.py"):
    return {c.chunk_id: c for c in parse_file(name, source)}[f"{name}::process_payment"]


def test_signature_change_is_meaningful():
    old = _chunk('def process_payment(amount):\n    return amount\n')
    new = _chunk('def process_payment(amount, currency="USD"):\n    return amount\n')
    change = CodeChange(chunk_id=old.chunk_id, file_path="payments.py", old_chunk=old, new_chunk=new)

    result = is_meaningful(change)
    assert result is not None
    assert result.category == "signature"


def test_whitespace_only_change_is_not_meaningful():
    old = _chunk('def process_payment(amount):\n    return amount\n')
    new = _chunk('def process_payment(amount):\n\n    return amount\n')
    change = CodeChange(chunk_id=old.chunk_id, file_path="payments.py", old_chunk=old, new_chunk=new)

    assert is_meaningful(change) is None


def test_private_helper_body_change_is_not_meaningful():
    new_src = 'def _internal_helper(x):\n    return x + 2\n'
    new = {c.chunk_id: c for c in parse_file("p.py", new_src)}["p.py::_internal_helper"]
    old = {c.chunk_id: c for c in parse_file("p.py", 'def _internal_helper(x):\n    return x + 1\n')}["p.py::_internal_helper"]

    change = CodeChange(chunk_id=old.chunk_id, file_path="p.py", old_chunk=old, new_chunk=new)
    assert is_meaningful(change) is None


def test_new_function_is_meaningful():
    new = _chunk('def process_payment(amount):\n    return amount\n')
    change = CodeChange(chunk_id=new.chunk_id, file_path="payments.py", old_chunk=None, new_chunk=new)

    result = is_meaningful(change)
    assert result is not None
    assert result.category == "new"


def test_removed_function_is_meaningful():
    old = _chunk('def process_payment(amount):\n    return amount\n')
    change = CodeChange(chunk_id=old.chunk_id, file_path="payments.py", old_chunk=old, new_chunk=None)

    result = is_meaningful(change)
    assert result is not None
    assert result.category == "removed"
