"""Pure-stdlib solar & lunar ephemeris for the Weather plugin's Daylight Dial.

Computes solar altitude/azimuth across the local 24-hour day, twilight bands (astronomical,
blue hour, sunrise/sunset, golden hour), remaining daylight, lunar illumination/phase, walk
suitability, and cross-timezone companion daylight states. Zero third-party dependencies.
"""

from __future__ import annotations

import datetime as _dt
import math
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_DEG = math.pi / 180.0
_RAD = 180.0 / math.pi

# Synodic lunar month reference: 2000-01-06 18:14 UTC (well-known New Moon epoch).
_SYNODIC_DAYS = 29.53058867
_NEW_MOON_EPOCH_UNIX = _dt.datetime(2000, 1, 6, 18, 14, tzinfo=_dt.timezone.utc).timestamp()


def tz_from_meta(tz_name: str | None, utc_offset_seconds: int | None, lon: float) -> _dt.tzinfo:
    """Resolve the best available tzinfo: IANA zone > explicit UTC offset > longitude estimate."""
    if tz_name:
        try:
            return ZoneInfo(str(tz_name))
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            pass
    if utc_offset_seconds is not None:
        try:
            return _dt.timezone(_dt.timedelta(seconds=int(utc_offset_seconds)))
        except (TypeError, ValueError):
            pass
    approx_hours = round(float(lon) / 15.0)
    return _dt.timezone(_dt.timedelta(hours=max(-12, min(14, approx_hours))))


def solar_position(lat: float, lon: float, dt_utc: _dt.datetime) -> tuple[float, float]:
    """Return ``(altitude_deg, azimuth_deg)`` for ``(lat, lon)`` at UTC datetime ``dt_utc``.

    Uses the standard NOAA low-precision solar coordinates (~0.01° accuracy, more than enough for
    twilight bands and a 24h dial).
    """
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=_dt.timezone.utc)
    else:
        dt_utc = dt_utc.astimezone(_dt.timezone.utc)

    # Julian Day & centuries since J2000.0
    jd = dt_utc.timestamp() / 86400.0 + 2440587.5
    t = (jd - 2451545.0) / 36525.0

    # Geometric mean longitude (deg) & mean anomaly (deg)
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    m_rad = m * _DEG

    # Eccentricity of Earth's orbit & Sun's equation of center
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    c = (
        (1.914602 - t * (0.004817 + 0.000014 * t)) * math.sin(m_rad)
        + (0.019993 - 0.000101 * t) * math.sin(2.0 * m_rad)
        + 0.000289 * math.sin(3.0 * m_rad)
    )
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(omega * _DEG)

    # Mean & corrected obliquity of the ecliptic
    eps0 = 23.0 + (26.0 + (21.448 - t * (46.815 + t * (0.00059 - 0.001813 * t))) / 60.0) / 60.0
    eps = eps0 + 0.00256 * math.cos(omega * _DEG)

    # Solar declination
    sin_dec = math.sin(eps * _DEG) * math.sin(app_long * _DEG)
    dec = math.asin(max(-1.0, min(1.0, sin_dec)))

    # Equation of time (minutes)
    y = math.tan((eps * _DEG) / 2.0) ** 2
    l0_rad = l0 * _DEG
    eq_time = 4.0 * _RAD * (
        y * math.sin(2.0 * l0_rad)
        - 2.0 * e * math.sin(m_rad)
        + 4.0 * e * y * math.sin(m_rad) * math.cos(2.0 * l0_rad)
        - 0.5 * y * y * math.sin(4.0 * l0_rad)
        - 1.25 * e * e * math.sin(2.0 * m_rad)
    )

    # True solar time & hour angle (deg)
    utc_minutes = dt_utc.hour * 60.0 + dt_utc.minute + dt_utc.second / 60.0
    true_solar_min = (utc_minutes + eq_time + 4.0 * lon) % 1440.0
    ha_deg = true_solar_min / 4.0 - 180.0
    ha = ha_deg * _DEG
    lat_r = lat * _DEG

    sin_alt = math.sin(lat_r) * math.sin(dec) + math.cos(lat_r) * math.cos(dec) * math.cos(ha)
    alt = math.asin(max(-1.0, min(1.0, sin_alt)))

    # Azimuth clockwise from North
    cos_alt = math.cos(alt)
    if abs(cos_alt) < 1e-9:
        az_deg = 180.0
    else:
        cos_az = (math.sin(dec) - math.sin(lat_r) * sin_alt) / (math.cos(lat_r) * cos_alt)
        az = math.acos(max(-1.0, min(1.0, cos_az))) * _RAD
        az_deg = (360.0 - az) if ha_deg > 0 else az

    return round(alt * _RAD, 2), round(az_deg % 360.0, 1)


def _fmt_min(minute: float | None) -> str | None:
    if minute is None:
        return None
    m = int(round(minute)) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def _find_crossings(samples: list[tuple[int, float]], threshold: float) -> tuple[float | None, float | None]:
    """Find first upward (morning) and last downward (evening) crossing of ``threshold`` deg."""
    up: float | None = None
    down: float | None = None
    for i in range(len(samples) - 1):
        m0, a0 = samples[i]
        m1, a1 = samples[i + 1]
        if a0 < threshold <= a1 and up is None:
            frac = (threshold - a0) / (a1 - a0) if a1 != a0 else 0.0
            up = m0 + frac * (m1 - m0)
        if a0 >= threshold > a1:
            frac = (a0 - threshold) / (a0 - a1) if a0 != a1 else 0.0
            down = m0 + frac * (m1 - m0)
    return up, down


def _parse_hhmm(iso_str: str | None) -> float | None:
    if not iso_str or "T" not in str(iso_str):
        return None
    try:
        hhmm = str(iso_str).split("T", 1)[1][:5]
        h, m = hhmm.split(":")
        return float(int(h) * 60 + int(m))
    except (ValueError, IndexError):
        return None


def _phase_for(alt: float, now_min: float, noon_min: float) -> str:
    """Classify the current light phase from solar altitude and whether it is morning or evening."""
    is_am = now_min <= noon_min
    if alt < -12.0:
        return "night"
    if alt < -6.0:
        return "twilight_am" if is_am else "twilight_pm"
    if alt < -0.833:
        return "blue_am" if is_am else "blue_pm"
    if alt < 6.0:
        return "golden_am" if is_am else "golden_pm"
    return "daylight"


def moon_phase(dt_utc: _dt.datetime) -> dict[str, Any]:
    """Synodic lunar age, illumination %, phase key, and emoji."""
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=_dt.timezone.utc)
    else:
        dt_utc = dt_utc.astimezone(_dt.timezone.utc)
    days_since = (dt_utc.timestamp() - _NEW_MOON_EPOCH_UNIX) / 86400.0
    age = days_since % _SYNODIC_DAYS
    frac = age / _SYNODIC_DAYS  # 0=new, 0.25=first quarter, 0.5=full, 0.75=last quarter
    illum = round((1.0 - math.cos(2.0 * math.pi * frac)) * 50.0)

    if frac < 0.03 or frac >= 0.97:
        key, icon = "moon.new", "🌑"
    elif frac < 0.22:
        key, icon = "moon.waxing_crescent", "🌒"
    elif frac < 0.28:
        key, icon = "moon.first_quarter", "🌓"
    elif frac < 0.47:
        key, icon = "moon.waxing_gibbous", "🌔"
    elif frac < 0.53:
        key, icon = "moon.full", "🌕"
    elif frac < 0.72:
        key, icon = "moon.waning_gibbous", "🌖"
    elif frac < 0.78:
        key, icon = "moon.last_quarter", "🌗"
    else:
        key, icon = "moon.waning_crescent", "🌘"

    return {
        "age_days": round(age, 1),
        "fraction": round(frac, 4),
        "illumination": int(illum),
        "phase_key": key,
        "icon": icon,
    }


def walk_advice(
    phase: str,
    remaining_min: int,
    weather_now: dict[str, Any] | None,
    today_pop: int | None,
) -> dict[str, Any]:
    """Judge whether right now is a good window to step outside for a walk."""
    w = weather_now or {}
    code = w.get("code")
    temp_c = w.get("temp")
    wind = w.get("wind")

    rainy = isinstance(code, int) and code >= 51
    storm = isinstance(code, int) and code >= 80
    heavy_wind = isinstance(wind, (int, float)) and wind >= 35
    too_hot = isinstance(temp_c, (int, float)) and temp_c >= 35
    too_cold = isinstance(temp_c, (int, float)) and temp_c <= -4

    if storm or (rainy and (today_pop or 0) >= 60):
        return {"level": "indoor", "score": 25, "reason_key": "walk.rain"}
    if heavy_wind:
        return {"level": "indoor", "score": 35, "reason_key": "walk.wind"}
    if too_hot:
        return {"level": "caution", "score": 45, "reason_key": "walk.hot"}
    if too_cold:
        return {"level": "caution", "score": 45, "reason_key": "walk.cold"}

    if phase in ("golden_am", "golden_pm"):
        if rainy:
            return {"level": "caution", "score": 55, "reason_key": "walk.drizzle"}
        return {"level": "golden", "score": 98, "reason_key": "walk.golden"}
    if phase == "daylight":
        if rainy:
            return {"level": "caution", "score": 52, "reason_key": "walk.drizzle"}
        if 0 < remaining_min <= 75:
            return {"level": "hurry", "score": 82, "reason_key": "walk.hurry"}
        return {"level": "ideal", "score": 92, "reason_key": "walk.ideal"}
    if phase in ("blue_am", "blue_pm"):
        return {"level": "blue", "score": 76, "reason_key": "walk.blue"}
    return {"level": "night", "score": 40, "reason_key": "walk.night"}


def daylight_snapshot(
    lat: float,
    lon: float,
    *,
    tz_name: str | None = None,
    utc_offset_seconds: int | None = None,
    weather_now: dict[str, Any] | None = None,
    today: dict[str, Any] | None = None,
    now_utc: _dt.datetime | None = None,
) -> dict[str, Any]:
    """Build the full 24h daylight dial payload for one location."""
    dt_utc = now_utc or _dt.datetime.now(_dt.timezone.utc)
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=_dt.timezone.utc)
    tz = tz_from_meta(tz_name, utc_offset_seconds, lon)
    local_now = dt_utc.astimezone(tz)
    now_min = local_now.hour * 60.0 + local_now.minute + local_now.second / 60.0

    midnight_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    samples: list[tuple[int, float]] = []
    curve: list[dict[str, float]] = []
    peak_alt = -90.0
    noon_min = 720.0

    # Sample every 15 minutes across 0..1440 (97 points) for smooth curve & crossings
    for m in range(0, 1441, 15):
        t_local = midnight_local + _dt.timedelta(minutes=m)
        alt, _az = solar_position(lat, lon, t_local.astimezone(_dt.timezone.utc))
        samples.append((m, alt))
        if m % 30 == 0:
            curve.append({"m": m, "alt": alt})
        if alt > peak_alt:
            peak_alt = alt
            noon_min = float(m)

    alt_now, az_now = solar_position(lat, lon, dt_utc)

    # Twilight & light boundaries
    astro_dawn, astro_dusk = _find_crossings(samples, -12.0)
    blue_am_start, blue_pm_end = _find_crossings(samples, -6.0)
    sr_calc, ss_calc = _find_crossings(samples, -0.833)
    gold_am_end, gold_pm_start = _find_crossings(samples, 6.0)

    # Prefer Open-Meteo sunrise/sunset when available for exact agreement with forecast
    sr_api = _parse_hhmm((today or {}).get("sunrise"))
    ss_api = _parse_hhmm((today or {}).get("sunset"))
    sunrise_min = sr_api if sr_api is not None else sr_calc
    sunset_min = ss_api if ss_api is not None else ss_calc

    if sunrise_min is not None and sunset_min is not None and sunset_min > sunrise_min:
        daylight_total_min = int(round(sunset_min - sunrise_min))
        if now_min < sunrise_min:
            remaining_min = daylight_total_min
            elapsed_min = 0
            progress = 0.0
            next_event = "sunrise"
            next_event_in_min = int(round(sunrise_min - now_min))
        elif now_min <= sunset_min:
            remaining_min = max(0, int(round(sunset_min - now_min)))
            elapsed_min = max(0, int(round(now_min - sunrise_min)))
            progress = round(min(1.0, max(0.0, (now_min - sunrise_min) / (sunset_min - sunrise_min))), 4)
            next_event = "sunset"
            next_event_in_min = remaining_min
        else:
            remaining_min = 0
            elapsed_min = daylight_total_min
            progress = 1.0
            next_event = "sunrise"
            next_event_in_min = int(round((1440.0 - now_min) + sunrise_min))
    else:
        # Polar day or polar night
        polar_day = peak_alt > -0.833
        daylight_total_min = 1440 if polar_day else 0
        remaining_min = int(round(1440.0 - now_min)) if polar_day else 0
        elapsed_min = int(round(now_min)) if polar_day else 0
        progress = round(now_min / 1440.0, 4) if polar_day else 0.0
        next_event = "noon" if polar_day else "dawn"
        next_event_in_min = 0

    phase = _phase_for(alt_now, now_min, noon_min)
    moon = moon_phase(dt_utc)
    walk = walk_advice(phase, remaining_min, weather_now, (today or {}).get("pop"))

    offset = local_now.utcoffset()
    offset_sec = int(offset.total_seconds()) if offset is not None else 0

    return {
        "local_time": local_now.strftime("%H:%M"),
        "local_date": local_now.strftime("%Y-%m-%d"),
        "now_min": round(now_min, 1),
        "timezone": tz_name or "",
        "utc_offset_seconds": offset_sec,
        "sun": {
            "altitude": alt_now,
            "azimuth": az_now,
            "peak_altitude": round(peak_alt, 1),
            "noon_min": int(round(noon_min)),
            "noon": _fmt_min(noon_min),
            "phase": phase,
        },
        "bands": {
            "astro_dawn": _fmt_min(astro_dawn),
            "astro_dawn_min": round(astro_dawn, 1) if astro_dawn is not None else None,
            "blue_am_start": _fmt_min(blue_am_start),
            "blue_am_start_min": round(blue_am_start, 1) if blue_am_start is not None else None,
            "sunrise": _fmt_min(sunrise_min),
            "sunrise_min": round(sunrise_min, 1) if sunrise_min is not None else None,
            "golden_am_end": _fmt_min(gold_am_end),
            "golden_am_end_min": round(gold_am_end, 1) if gold_am_end is not None else None,
            "golden_pm_start": _fmt_min(gold_pm_start),
            "golden_pm_start_min": round(gold_pm_start, 1) if gold_pm_start is not None else None,
            "sunset": _fmt_min(sunset_min),
            "sunset_min": round(sunset_min, 1) if sunset_min is not None else None,
            "blue_pm_end": _fmt_min(blue_pm_end),
            "blue_pm_end_min": round(blue_pm_end, 1) if blue_pm_end is not None else None,
            "astro_dusk": _fmt_min(astro_dusk),
            "astro_dusk_min": round(astro_dusk, 1) if astro_dusk is not None else None,
        },
        "daylight": {
            "total_min": daylight_total_min,
            "elapsed_min": elapsed_min,
            "remaining_min": remaining_min,
            "progress": progress,
            "next_event": next_event,
            "next_event_in_min": next_event_in_min,
        },
        "moon": moon,
        "walk": walk,
        "curve": curve,
    }


def companion_state(
    comp: dict[str, Any],
    *,
    primary_offset_seconds: int = 0,
    now_utc: _dt.datetime | None = None,
) -> dict[str, Any]:
    """Compute a lightweight live daylight state for one cross-timezone companion."""
    dt_utc = now_utc or _dt.datetime.now(_dt.timezone.utc)
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=_dt.timezone.utc)
    tz = tz_from_meta(comp.get("tz"), comp.get("utc_offset"), float(comp["lon"]))
    local_now = dt_utc.astimezone(tz)
    now_min = local_now.hour * 60.0 + local_now.minute + local_now.second / 60.0
    alt, az = solar_position(float(comp["lat"]), float(comp["lon"]), dt_utc)

    # Approximate local solar noon (~12:00) for AM/PM classification
    phase = _phase_for(alt, now_min, 720.0)
    offset = local_now.utcoffset()
    offset_sec = int(offset.total_seconds()) if offset is not None else 0
    diff_hours = round((offset_sec - primary_offset_seconds) / 3600.0, 1)
    # Friendly awake window: 07:30..23:00 local time
    awake = 450 <= now_min <= 1380

    return {
        "id": comp["id"],
        "label": comp.get("label") or comp["name"],
        "name": comp["name"],
        "lat": comp["lat"],
        "lon": comp["lon"],
        "tz": comp.get("tz") or "",
        "local_time": local_now.strftime("%H:%M"),
        "now_min": round(now_min, 1),
        "altitude": alt,
        "azimuth": az,
        "phase": phase,
        "diff_hours": diff_hours,
        "awake": awake,
    }
