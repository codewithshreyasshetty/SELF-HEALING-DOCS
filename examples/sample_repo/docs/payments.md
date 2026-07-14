# Payments

## Charging a customer

Use `process_payment` to charge a customer. It takes an `amount` and an
optional `currency`, which defaults to `USD`, and returns a dict containing
the charge id and status.

## Cancelling an order

Call `Order.cancel` to cancel an order before it ships. It sets the order's
status to `cancelled`.
