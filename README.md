# Online English Classes — Backend

FastAPI service for one-to-one online English classes: sign up, sign in,
see available slots, book a 55-minute class for €30, pay via Stripe Checkout.
Bookings are stored in SQLite and mirrored to Google Calendar.

## Run locally

```bash
pip install -r requirements.txt
cp .env.example .env   # set at least SESSION_SECRET
SESSION_SECRET=dev-secret python run_local.py
```

Without Stripe/Google credentials the API still runs: slots come from the
weekly schedule below, and `/api/book` returns a clear 503 until
`STRIPE_SECRET_KEY` is set.

## Endpoints

- `GET /api/health`, `GET /api/price`
- `POST /api/auth/signup`, `POST /api/auth/login` → `{token, user}`
- `GET /api/me` (Bearer token)
- `GET /api/slots` → available 55-minute slots (Europe/Madrid)
- `POST /api/book` (Bearer token) → `{checkout_url}`; redirect the user there
- `GET /api/my-bookings` (Bearer token)
- `POST /stripe-webhook` → confirms/cancels the booking and calendar event

## Availability

Slots are generated Mon–Fri, hourly starts 09:00–17:00 Europe/Madrid,
14 days ahead, minimum 12 hours' notice. Tune with `WORK_DAYS`,
`WORK_START_HOUR`, `WORK_END_HOUR`, `DAYS_AHEAD`, `MIN_NOTICE_HOURS`.
When `GOOGLE_SERVICE_ACCOUNT_JSON` is set, busy times from `CALENDAR_ID`
(default `rikkijprince@gmail.com`) are removed and bookings create
tentative calendar events, confirmed on payment.

## Deploy (Render)

1. New Web Service from this repo — `render.yaml` is picked up automatically
   (it includes a 1 GB disk so the SQLite database survives deploys).
2. Set env vars: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`,
   `GOOGLE_SERVICE_ACCOUNT_JSON`, `FRONTEND_URL` (the frontend's public URL).
   `SESSION_SECRET` is generated for you.
3. In Stripe, add a webhook endpoint `https://<your-service>/stripe-webhook`
   listening for `checkout.session.completed` and `checkout.session.expired`;
   put its signing secret in `STRIPE_WEBHOOK_SECRET`.
4. In Google Cloud, create a service account, download its JSON key, and
   share the `rikkijprince@gmail.com` calendar with the service account's
   email address ("Make changes to events"). Put the JSON in
   `GOOGLE_SERVICE_ACCOUNT_JSON`.

Railway/Fly.io work too via the `Procfile`; just make sure `DATABASE_PATH`
points at persistent storage.
