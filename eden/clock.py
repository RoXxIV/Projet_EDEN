"""Temps virtuel : un pas moteur = `minutes_per_step` minutes (5 par défaut).

Le pas n couvre l'intervalle [t, t + 5 min) avec t = start_minute + 5 n,
en minutes absolues depuis le jour 1 à 00 h 00.
"""
from __future__ import annotations

import re

MIN_PER_DAY = 1440


def abs_minute(sc: dict, step: int) -> int:
    return sc["start_minute"] + step * sc["minutes_per_step"]


def day(sc: dict, step: int) -> int:
    return abs_minute(sc, step) // MIN_PER_DAY + 1


def minute_of_day(sc: dict, step: int) -> int:
    return abs_minute(sc, step) % MIN_PER_DAY


def hhmm(minutes: int) -> str:
    minutes %= MIN_PER_DAY
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def label(sc: dict, step: int) -> str:
    return f"jour {day(sc, step)}, {hhmm(minute_of_day(sc, step))}"


def duration(minutes: int) -> str:
    minutes = max(0, int(minutes))
    return f"{minutes // 60} h {minutes % 60:02d}" if minutes >= 60 else f"{minutes} min"


def steps_per_day(sc: dict) -> int:
    return MIN_PER_DAY // sc["minutes_per_step"]


def step_at_abs(sc: dict, minute_abs: int) -> int:
    """Premier pas qui commence à `minute_abs` ou après."""
    mps = sc["minutes_per_step"]
    delta = minute_abs - sc["start_minute"]
    return -(-delta // mps)  # division plafond


_HHMM = re.compile(r"^\s*(\d{1,2})\s*[h:H]\s*(\d{0,2})\s*$")
_DAY = re.compile(r"(?:jour|j)\s*(\d+)", re.IGNORECASE)
_PLUS = re.compile(r"^\s*(?:\+|dans\s*)(\d+)\s*(min|minutes?|h|heures?)?\s*$", re.IGNORECASE)


def parse_hhmm(text: str) -> int | None:
    m = _HHMM.match(text or "")
    if not m:
        return None
    h, mn = int(m.group(1)), int(m.group(2) or 0)
    if h > 24 or mn > 59 or (h == 24 and mn):
        return None
    return h * 60 + mn


def parse_until(sc: dict, step: int, value, strict: bool = False) -> int:
    """Convertit une échéance en numéro de pas (borne de fin exclusive).

    Formats acceptés : "18:05", "18h05", "jour 2 18:05", {"day": 2, "time": "18:05"},
    "+30" ou "dans 2 h". Une heure seule désigne sa prochaine occurrence ; avec strict=True
    (décision directe d'un habitant), une heure seule déjà passée aujourd'hui est refusée :
    le passage au lendemain doit être écrit avec son jour.
    Lève ValueError si l'échéance est absente, passée ou à plus de 24 h.
    """
    now_abs = abs_minute(sc, step)
    target_abs: int | None = None
    if isinstance(value, dict):
        t = parse_hhmm(str(value.get("time", "")))
        d = value.get("day")
        if t is None or not isinstance(d, int):
            raise ValueError("échéance invalide (attendu {\"day\": N, \"time\": \"HH:MM\"})")
        target_abs = (d - 1) * MIN_PER_DAY + t
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        plus = _PLUS.match(text)
        if plus:
            n = int(plus.group(1))
            unit = (plus.group(2) or "min").lower()
            target_abs = now_abs + (n * 60 if unit.startswith("h") else n)
        else:
            dm = _DAY.search(text)
            rest = _DAY.sub("", text).replace(",", " ").replace("à", " ").strip()
            t = parse_hhmm(rest)
            if t is None:
                raise ValueError(f"heure illisible : « {value} » (attendu HH:MM)")
            if dm:
                target_abs = (int(dm.group(1)) - 1) * MIN_PER_DAY + t
            else:
                today = (now_abs // MIN_PER_DAY) * MIN_PER_DAY
                target_abs = today + t
                if target_abs <= now_abs:
                    if strict:
                        tomorrow = now_abs // MIN_PER_DAY + 2
                        raise ValueError(f"« {value} » est déjà passé aujourd'hui (il est {hhmm(now_abs)}) ; "
                                         f"pour demain, écris \"jour {tomorrow} {hhmm(t)}\"")
                    target_abs += MIN_PER_DAY
    else:
        raise ValueError("échéance manquante")
    until = step_at_abs(sc, target_abs)
    if until <= step:
        raise ValueError("cette échéance est déjà passée")
    if until > step + steps_per_day(sc):
        raise ValueError("échéance trop lointaine (24 h maximum)")
    return until
