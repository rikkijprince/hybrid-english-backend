"""Stripe Checkout. Keys come from env vars only; missing keys raise a clear error."""
import os

import stripe

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:8001").rstrip("/")


class PaymentNotConfigured(Exception):
    pass


def create_checkout_session(amount_eur, metadata, customer_email=None):
    if not os.getenv("STRIPE_SECRET_KEY"):
        raise PaymentNotConfigured("STRIPE_SECRET_KEY is not set on the server")
    stripe.api_key = os.environ["STRIPE_SECRET_KEY"]
    session = stripe.checkout.Session.create(
        payment_method_types=["card"],
        line_items=[
            {
                "price_data": {
                    "currency": "eur",
                    "product_data": {"name": "Online English class (55 minutes, one-to-one)"},
                    "unit_amount": int(round(amount_eur * 100)),
                },
                "quantity": 1,
            }
        ],
        mode="payment",
        customer_email=customer_email,
        success_url=f"{FRONTEND_URL}/?booking=success",
        cancel_url=f"{FRONTEND_URL}/?booking=cancelled",
        metadata=metadata,
    )
    return session.url, session.id
