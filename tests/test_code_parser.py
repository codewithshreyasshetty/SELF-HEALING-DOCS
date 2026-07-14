from docsentinel.code_parser import parse_file


SOURCE = '''
def process_payment(amount, currency="USD"):
    """Charge a payment."""
    return {"amount": amount, "currency": currency}


class Order:
    """A customer order."""

    def cancel(self):
        """Cancel the order."""
        self.status = "cancelled"
'''


def test_parse_file_extracts_function_and_class_and_method():
    chunks = {c.chunk_id: c for c in parse_file("payments.py", SOURCE)}

    assert "payments.py::process_payment" in chunks
    assert "payments.py::Order" in chunks
    assert "payments.py::Order.cancel" in chunks

    func = chunks["payments.py::process_payment"]
    assert func.kind == "function"
    assert func.docstring == "Charge a payment."
    assert "def process_payment" in func.signature

    method = chunks["payments.py::Order.cancel"]
    assert method.kind == "method"
    assert method.name == "Order.cancel"


def test_content_hash_changes_when_body_changes():
    chunks_a = {c.chunk_id: c for c in parse_file("p.py", SOURCE)}
    modified = SOURCE.replace('"amount": amount', '"amt": amount')
    chunks_b = {c.chunk_id: c for c in parse_file("p.py", modified)}

    a = chunks_a["p.py::process_payment"]
    b = chunks_b["p.py::process_payment"]
    assert a.content_hash != b.content_hash


def test_invalid_syntax_returns_empty():
    assert parse_file("broken.py", "def f(:\n") == []
