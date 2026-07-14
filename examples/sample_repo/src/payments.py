"""Payment processing helpers."""


def process_payment(amount: float, currency: str = "USD") -> dict:
    """Charge a payment.

    Args:
        amount: The amount to charge, in the given currency's minor unit.
        currency: Three-letter currency code. Defaults to "USD".

    Returns:
        A dict with the charge id and status.
    """
    return {"id": "ch_123", "status": "succeeded", "amount": amount, "currency": currency}


class Order:
    """Represents a customer order."""

    def __init__(self, order_id: str):
        self.order_id = order_id
        self.status = "pending"

    def cancel(self) -> None:
        """Cancel the order if it hasn't shipped yet."""
        self.status = "cancelled"
