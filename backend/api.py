"""Online English classes: accounts, slots, booking, Stripe payment.

Env vars: SESSION_SECRET (required), STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET,
GOOGLE_SERVICE_ACCOUNT_JSON, CALENDAR_ID, FRONTEND_URL, DATABASE_PATH.
See .env.example and README.md.
"""
import os
import re
import sqlite3
from datetime import datetime, timedelta

import stripe
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend import auth, db
from backend.modules.booking.calendar_service import (
    SLOT_MINUTES,
    cancel_event,
    confirm_event,
    create_tentative_event,
    get_available_slots,
    is_slot_still_available,
)
from backend.modules.booking.payment_service import PaymentNotConfigured, create_checkout_session
from backend.modules.booking.pricing_service import get_pricing

app = FastAPI(title="Online English Classes")
db.init_db()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://rikkijprince.com",
        "https://www.rikkijprince.com",
        "https://rikkijprince.github.io",
        "http://localhost:8001",
        "http://127.0.0.1:8001",
        "http://localhost:4000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Credentials(BaseModel):
    email: str
    password: str
    name: str = ""


class BookingRequest(BaseModel):
    slot: str


def current_user(authorization: str = Header(default="")):
    token = authorization.removeprefix("Bearer ").strip()
    user_id = auth.verify_token(token) if token else None
    user = db.get_user_by_id(user_id) if user_id else None
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in.")
    return user


def public_user(user):
    return {"id": user["id"], "email": user["email"], "name": user["name"]}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/price")
def api_price():
    return get_pricing()


@app.post("/api/auth/signup")
def signup(creds: Credentials):
    email = creds.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(creds.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    try:
        user_id = db.create_user(email, creds.name.strip(), auth.hash_password(creds.password))
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = db.get_user_by_id(user_id)
    return {"token": auth.make_token(user_id), "user": public_user(user)}


@app.post("/api/auth/login")
def login(creds: Credentials):
    user = db.get_user_by_email(creds.email.strip().lower())
    if not user or not auth.verify_password(creds.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return {"token": auth.make_token(user["id"]), "user": public_user(user)}


@app.get("/api/me")
def me(user=Depends(current_user)):
    return public_user(user)


@app.get("/api/slots")
def api_slots():
    return [
        {
            "label": slot.strftime("%a %d %b | %H:%M"),
            "datetime": slot.isoformat(),
            "taken": db.slot_is_taken(slot.isoformat()),
        }
        for slot in get_available_slots()
    ]


@app.post("/api/book")
def api_book(request: BookingRequest, user=Depends(current_user)):
    try:
        slot = datetime.fromisoformat(request.slot)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid slot.")
    if slot.tzinfo is None:
        raise HTTPException(status_code=400, detail="Slot must include a timezone.")
    if not is_slot_still_available(slot) or db.slot_is_taken(slot.isoformat()):
        raise HTTPException(status_code=400, detail="That slot is no longer available.")

    pricing = get_pricing()
    booking_id = db.create_booking(
        user["id"],
        slot.isoformat(),
        (slot + timedelta(minutes=SLOT_MINUTES)).isoformat(),
        pricing["price_eur"],
    )
    try:
        event_id = create_tentative_event(user, slot)
        checkout_url, session_id = create_checkout_session(
            amount_eur=pricing["price_eur"],
            metadata={"booking_id": str(booking_id), "event_id": event_id or ""},
            customer_email=user["email"],
        )
    except PaymentNotConfigured:
        db.update_booking(booking_id, status="cancelled")
        raise HTTPException(
            status_code=503,
            detail="Payments are not configured on the server yet (missing Stripe keys).",
        )
    db.update_booking(booking_id, stripe_session_id=session_id, calendar_event_id=event_id)
    return {"checkout_url": checkout_url, "session_id": session_id, "booking_id": booking_id}


@app.get("/api/my-bookings")
def my_bookings(user=Depends(current_user)):
    return [
        {
            "id": b["id"],
            "slot_start": b["slot_start"],
            "slot_end": b["slot_end"],
            "status": b["status"],
            "amount_eur": b["amount_eur"],
        }
        for b in db.list_bookings(user["id"])
    ]


@app.post("/stripe-webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    secret = os.getenv("STRIPE_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(status_code=503, detail="STRIPE_WEBHOOK_SECRET is not set.")
    try:
        event = stripe.Webhook.construct_event(
            payload, request.headers.get("stripe-signature"), secret
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    session = event["data"]["object"]
    booking = db.get_booking_by_session(session["id"])
    if booking:
        if event["type"] == "checkout.session.completed":
            db.update_booking(booking["id"], status="confirmed")
            confirm_event(booking["calendar_event_id"])
        elif event["type"] in ("checkout.session.expired", "payment_intent.payment_failed"):
            db.update_booking(booking["id"], status="cancelled")
            cancel_event(booking["calendar_event_id"])
    return {"status": "success"}
