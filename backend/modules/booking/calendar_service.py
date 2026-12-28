"""Availability and calendar events.

With GOOGLE_SERVICE_ACCOUNT_JSON set, slots are derived from the free/busy
of CALENDAR_ID (default rikkijprince@gmail.com) and bookings create real
calendar events. Without credentials, a configurable weekly schedule is
used and event creation is a no-op, so the app runs locally.
"""
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo(os.getenv("TIMEZONE", "Europe/Madrid"))
CALENDAR_ID = os.getenv("CALENDAR_ID", "rikkijprince@gmail.com")
SLOT_MINUTES = 55
DAYS_AHEAD = int(os.getenv("DAYS_AHEAD", "14"))
MIN_NOTICE_HOURS = int(os.getenv("MIN_NOTICE_HOURS", "12"))
# Weekly schedule: weekday numbers Mon=0 .. Sun=6, start hours in TIMEZONE.
WORK_DAYS = [int(d) for d in os.getenv("WORK_DAYS", "0,1,2,3,4").split(",")]
WORK_START_HOUR = int(os.getenv("WORK_START_HOUR", "9"))
WORK_END_HOUR = int(os.getenv("WORK_END_HOUR", "18"))


def _service():
    creds_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not creds_json:
        return None
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    credentials = service_account.Credentials.from_service_account_info(
        json.loads(creds_json), scopes=["https://www.googleapis.com/auth/calendar"]
    )
    return build("calendar", "v3", credentials=credentials)


def _busy_times(service, time_min, time_max):
    result = service.freebusy().query(
        body={
            "timeMin": time_min.isoformat(),
            "timeMax": time_max.isoformat(),
            "items": [{"id": CALENDAR_ID}],
        }
    ).execute()
    return [
        (datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"]))
        for b in result["calendars"][CALENDAR_ID]["busy"]
    ]


def get_available_slots():
    now = datetime.now(TIMEZONE)
    cutoff = now + timedelta(hours=MIN_NOTICE_HOURS)
    end_window = now + timedelta(days=DAYS_AHEAD)
    busy = []
    service = _service()
    if service is not None:
        busy = _busy_times(service, now, end_window)

    slots = []
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end_window:
        if day.weekday() in WORK_DAYS:
            start = day.replace(hour=WORK_START_HOUR)
            last_start = day.replace(hour=WORK_END_HOUR) - timedelta(minutes=SLOT_MINUTES)
            while start <= last_start:
                end = start + timedelta(minutes=SLOT_MINUTES)
                if start > cutoff and not any(start < b_end and end > b_start for b_start, b_end in busy):
                    slots.append(start)
                start += timedelta(hours=1)
        day += timedelta(days=1)
    return slots


def is_slot_still_available(start_time):
    return any(abs((s - start_time).total_seconds()) < 1 for s in get_available_slots())


def create_tentative_event(user, start_time):
    service = _service()
    if service is None:
        return None
    event = {
        "summary": f"Online English class - {user.get('name') or user['email']}",
        "description": f"One-to-one online class (55 min). Student: {user['email']}. Pending payment.",
        "start": {"dateTime": start_time.isoformat(), "timeZone": str(TIMEZONE)},
        "end": {
            "dateTime": (start_time + timedelta(minutes=SLOT_MINUTES)).isoformat(),
            "timeZone": str(TIMEZONE),
        },
        "status": "tentative",
    }
    created = service.events().insert(calendarId=CALENDAR_ID, body=event).execute()
    return created["id"]


def confirm_event(event_id):
    service = _service()
    if service is None or not event_id:
        return
    event = service.events().get(calendarId=CALENDAR_ID, eventId=event_id).execute()
    event["status"] = "confirmed"
    event["description"] = "Paid and confirmed."
    service.events().update(calendarId=CALENDAR_ID, eventId=event_id, body=event).execute()


def cancel_event(event_id):
    service = _service()
    if service is None or not event_id:
        return
    service.events().delete(calendarId=CALENDAR_ID, eventId=event_id).execute()
