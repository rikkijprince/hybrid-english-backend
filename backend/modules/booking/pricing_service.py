import json
from pathlib import Path

FEE_FILE = Path(__file__).resolve().parents[3] / "fee.json"
DEFAULTS = {"price_eur": 30, "session_length": 55}


def get_pricing():
    try:
        data = json.loads(FEE_FILE.read_text(encoding="utf-8"))
        return {
            "price_eur": data.get("price_eur", DEFAULTS["price_eur"]),
            "session_length": data.get("session_length", DEFAULTS["session_length"]),
            "currency": "EUR",
        }
    except Exception:
        return {**DEFAULTS, "currency": "EUR"}
