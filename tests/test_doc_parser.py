from docsentinel.doc_parser import parse_markdown


DOC = """# Payments

## Charging a customer

Use `process_payment` to charge a customer.

## Cancelling an order

Call `Order.cancel` to cancel an order. Also see `--dry-run`.
"""


def test_parse_markdown_splits_by_heading_and_builds_path():
    sections = {s.heading_path: s for s in parse_markdown("payments.md", DOC)}

    assert "Payments" in sections
    assert "Payments > Charging a customer" in sections
    assert "Payments > Cancelling an order" in sections


def test_parse_markdown_extracts_code_refs():
    sections = {s.heading_path: s for s in parse_markdown("payments.md", DOC)}
    charge_section = sections["Payments > Charging a customer"]
    cancel_section = sections["Payments > Cancelling an order"]

    assert "process_payment" in charge_section.code_refs
    assert "Order.cancel" in cancel_section.code_refs
    assert "--dry-run" in cancel_section.code_refs


def test_empty_doc_returns_no_sections():
    assert parse_markdown("empty.md", "no headings here") == []
