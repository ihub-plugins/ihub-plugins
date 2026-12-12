"""Weather & Daylight Dial adapter (third-party plugin): one wall cell per configured location.

The plugin declares three of the host's faces and they all read the same config:

* ``faces.routes`` — ``/api/weather`` (one location + astronomical daylight dial + companions),
  ``/api/weather/config``, ``/api/weather/search``, ``/api/weather/locations`` and
  ``/api/weather/companions`` (up to 2 cross-timezone companion pins)
* ``faces.cli``    — ``ihub weather now | forecast | search | list | add | remove``
* ``presentation.tiles`` via ``TOOL_META["tiles"]`` — **one cell per location**, produced from
  ``weather.json`` at discovery time, rendered as a flowing 24-hour natural light ribbon card.

Rootless: open-meteo is free and needs no key, so there is nothing to configure before it works —
``ihub weather add 北京`` is enough (the place is looked up; coordinates only pin a same-named one).
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

from ihub.plugin_api import ToolError, clip, err, lang as ui_lang, ok, translator

_HERE = pathlib.Path(__file__).resolve().parent


def _load_impl(name: str):
    """Execute ``<name>.py`` from this plugin directory — always the file that is on disk now.

    A plain ``import`` would hand back whatever module is already in ``sys.modules``. The host
    re-executes ``plugin.py`` when the plugin is reinstalled or updated while it runs
    (``restart_required: false``), so ``plugin.py`` would be the new code while its helper module
    stayed the copy the restarted-nothing process loaded at startup — nil handlers, or a message that
    blames the network for an ``AttributeError``. Loading by path under this plugin's own module name
    keeps both halves from the same install.
    """
    spec = importlib.util.spec_from_file_location(f"ihub_plugin_{name}", _HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


W = _load_impl("weather_impl")
A = _load_impl("weather_astro")

t = translator("weather")

#: WMO code → localized text, built with **literal** keys: a `t(variable)` call cannot be checked
#: against the catalogs statically, and `scripts/verify-i18n.py` (rightly) rejects it.
WMO_LABEL = {
    0: t("wmo.clear"), 1: t("wmo.mainly_clear"), 2: t("wmo.partly_cloudy"), 3: t("wmo.overcast"),
    45: t("wmo.fog"), 48: t("wmo.rime"),
    51: t("wmo.drizzle"), 53: t("wmo.drizzle"), 55: t("wmo.drizzle"),
    56: t("wmo.freezing_drizzle"), 57: t("wmo.freezing_drizzle"),
    61: t("wmo.rain"), 63: t("wmo.rain"), 65: t("wmo.rain"),
    66: t("wmo.freezing_rain"), 67: t("wmo.freezing_rain"),
    71: t("wmo.snow"), 73: t("wmo.snow"), 75: t("wmo.snow"), 77: t("wmo.snow_grains"),
    80: t("wmo.showers"), 81: t("wmo.showers"), 82: t("wmo.showers"),
    85: t("wmo.snow_showers"), 86: t("wmo.snow_showers"),
    95: t("wmo.thunderstorm"), 96: t("wmo.thunderstorm"), 99: t("wmo.thunderstorm"),
}
UNKNOWN_LABEL = t("wmo.unknown")

PHASE_LABEL = {
    "night": t("phase.night"),
    "twilight_am": t("phase.twilight_am"),
    "blue_am": t("phase.blue_am"),
    "golden_am": t("phase.golden_am"),
    "daylight": t("phase.daylight"),
    "golden_pm": t("phase.golden_pm"),
    "blue_pm": t("phase.blue_pm"),
    "twilight_pm": t("phase.twilight_pm"),
}

MOON_LABEL = {
    "moon.new": t("moon.new"),
    "moon.waxing_crescent": t("moon.waxing_crescent"),
    "moon.first_quarter": t("moon.first_quarter"),
    "moon.waxing_gibbous": t("moon.waxing_gibbous"),
    "moon.full": t("moon.full"),
    "moon.waning_gibbous": t("moon.waning_gibbous"),
    "moon.last_quarter": t("moon.last_quarter"),
    "moon.waning_crescent": t("moon.waning_crescent"),
}

WALK_LABEL = {
    "walk.golden": t("walk.golden"),
    "walk.ideal": t("walk.ideal"),
    "walk.hurry": t("walk.hurry"),
    "walk.blue": t("walk.blue"),
    "walk.drizzle": t("walk.drizzle"),
    "walk.rain": t("walk.rain"),
    "walk.wind": t("walk.wind"),
    "walk.hot": t("walk.hot"),
    "walk.cold": t("walk.cold"),
    "walk.night": t("walk.night"),
}


def _label(code: object) -> str:
    return WMO_LABEL.get(code if isinstance(code, int) else -1, UNKNOWN_LABEL)


def _fmt_dur(minutes: int) -> str:
    m = max(0, int(minutes))
    h, rem = divmod(m, 60)
    if h and rem:
        return f"{h}h {rem:02d}m"
    if h:
        return f"{h}h"
    return f"{rem}m"


def _geo_lang() -> str:
    """open-meteo's own language code for place names (it answers ``上海`` for ``上海`` and ``Shanghai``)."""
    return "zh" if ui_lang().lower().startswith("zh") else "en"


def _places(query: str, count: int = 8) -> list[dict]:
    """Geocode in the UI language, with one retry in the other one."""
    if not (query or "").strip():
        return []
    lang = _geo_lang()
    try:
        found = W.geocode(query, count=count, language=lang)
        if found:
            return found
        return W.geocode(query, count=count, language="en" if lang == "zh" else "zh")
    except Exception:  # noqa: BLE001
        raise ToolError(t("err.geocode"), hint=t("err.geocode_hint"))


def _field(payload: object, key: str):
    """One field of a route body: FastAPI hands over a model, a direct call hands over a dict."""
    if isinstance(payload, dict):
        return payload.get(key)
    return getattr(payload, key, None)


def _build_daylight(data: dict, loc: dict, cfg: dict) -> tuple[dict, list[dict]]:
    """Compute today's astronomical daylight dial + up to 2 cross-timezone companion states."""
    today = (data.get("days") or [{}])[0]
    dial = A.daylight_snapshot(
        float(loc["lat"]),
        float(loc["lon"]),
        tz_name=data.get("timezone") or loc.get("tz"),
        utc_offset_seconds=data.get("utc_offset_seconds"),
        weather_now=data.get("now"),
        today=today,
    )
    dial["sun"]["phase_text"] = PHASE_LABEL.get(dial["sun"]["phase"], dial["sun"]["phase"])
    dial["moon"]["phase_text"] = MOON_LABEL.get(dial["moon"]["phase_key"], "")
    dial["walk"]["text"] = WALK_LABEL.get(dial["walk"]["reason_key"], "")

    primary_offset = int(dial.get("utc_offset_seconds") or 0)
    companions = []
    for comp in (cfg.get("companions") or [])[:W.MAX_COMPANIONS]:
        st = A.companion_state(comp, primary_offset_seconds=primary_offset)
        st["phase_text"] = PHASE_LABEL.get(st["phase"], st["phase"])
        companions.append(st)
    return dial, companions


# ---------------------------------------------------------------- declarations


def _status() -> str:
    cfg = W.load()
    if not cfg["locations"]:
        return t("status.none")
    return t("status.ready", count=len(cfg["locations"]))


def _tiles() -> list[dict]:
    """One cell per location: the producer the host calls on every discovery pass."""
    cfg = W.load()
    tiles = []
    for i, loc in enumerate(cfg["locations"]):
        tiles.append({
            "id": f"weather.{loc['id']}",
            "zone": "status",
            "order": 60 + i,
            "title": loc["name"][:16],       # the location's own name: user data, never translated
            "source": f"weather:{loc['id']}",
            "stale_after": 2700,
            "refresh": 120,
            "href": "/?tool=weather",
            "group": "weather",
            "critical": False,
            "enabled": True,
            "params": {"location": loc["id"]},
            "fetch": _fetch_tiles,
            "span": "md",
            "page": 1,
        })
    return tiles


#: The wall card draws itself as a living natural-light ribbon:
#: Top row — weather icon, temperature, condition, and walk/daylight badge.
#: Center — a flowing 24-hour astronomical light ribbon (night -> blue -> golden -> daylight ->
#: golden -> blue -> night) with a live glowing sun/moon beacon and subtle companion dots.
#: Bottom — H/L range, sunrise/sunset marks, and lunar phase.
HERO = """<!doctype html><meta charset="utf-8">
<style>
  :root { color-scheme: dark light; }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 2px 1px 0; color: #e6e8ea; background: transparent;
    font: 12px/1.3 system-ui, -apple-system, "PingFang SC", sans-serif;
    -webkit-font-smoothing: antialiased; overflow: hidden;
    display: flex; flex-direction: column; justify-content: space-between; height: 100vh;
  }
  body.light { color: #14181d; }
  .top { display: flex; align-items: baseline; gap: 6px; min-width: 0; }
  .icon { font-size: 19px; line-height: 1; flex: 0 0 auto; }
  .temp { font-size: 26px; font-weight: 300; letter-spacing: -0.8px; font-variant-numeric: tabular-nums; flex: 0 0 auto; }
  .cond { color: #93a0ad; font-size: 11.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
  .pill {
    margin-left: auto; flex: 0 0 auto; font-size: 10.5px; font-weight: 500;
    padding: 2px 7px; border-radius: 999px; white-space: nowrap;
    background: rgba(124, 196, 255, .14); color: #9ad4ff;
    border: 1px solid rgba(124, 196, 255, .25);
  }
  .pill.golden { background: rgba(251, 176, 59, .18); color: #ffd07a; border-color: rgba(251, 176, 59, .36); }
  .pill.ideal { background: rgba(74, 222, 128, .15); color: #86efac; border-color: rgba(74, 222, 128, .3); }
  .pill.hurry { background: rgba(251, 146, 60, .18); color: #fdba74; border-color: rgba(251, 146, 60, .36); }
  .pill.blue { background: rgba(96, 165, 250, .18); color: #93c5fd; border-color: rgba(96, 165, 250, .34); }
  .pill.indoor, .pill.caution { background: rgba(248, 113, 113, .14); color: #fca5a5; border-color: rgba(248, 113, 113, .28); }
  .pill.night { background: rgba(148, 163, 184, .14); color: #cbd5e1; border-color: rgba(148, 163, 184, .24); }
  body.light .cond, body.light .foot { color: #5c6773; }
  body.light .pill { background: rgba(11, 116, 196, .1); color: #0b63a8; border-color: rgba(11, 116, 196, .24); }
  body.light .pill.golden { background: rgba(217, 119, 6, .12); color: #b45309; border-color: rgba(217, 119, 6, .3); }
  body.light .pill.ideal { background: rgba(22, 163, 74, .12); color: #15803d; border-color: rgba(22, 163, 74, .28); }
  body.light .pill.hurry { background: rgba(234, 88, 12, .12); color: #c2410c; border-color: rgba(234, 88, 12, .28); }
  body.light .pill.indoor, body.light .pill.caution { background: rgba(220, 38, 38, .1); color: #b91c1c; border-color: rgba(220, 38, 38, .24); }
  body.light .pill.night { background: rgba(71, 85, 105, .1); color: #475569; border-color: rgba(71, 85, 105, .22); }

  .ribbon-wrap { position: relative; margin: 5px 0 3px; }
  .ribbon {
    position: relative; height: 14px; border-radius: 999px; overflow: hidden;
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .14);
  }
  body.light .ribbon { box-shadow: inset 0 0 0 1px rgba(0, 0, 0, .12); }
  .ribbon-shimmer {
    position: absolute; inset: 0;
    background: linear-gradient(105deg, transparent 0%, rgba(255,255,255,.16) 48%, transparent 64%);
    background-size: 220% 100%;
    animation: flow 9s ease-in-out infinite;
    pointer-events: none;
  }
  @keyframes flow {
    0% { background-position: 130% 0; }
    100% { background-position: -130% 0; }
  }
  .tick {
    position: absolute; top: 2px; bottom: 2px; width: 1px;
    background: rgba(255, 255, 255, .42); pointer-events: none;
  }
  .now-dot {
    position: absolute; top: 50%; width: 10px; height: 10px;
    transform: translate(-50%, -50%); border-radius: 50%;
    background: #fff9db; border: 1.5px solid rgba(15, 23, 42, .65);
    box-shadow: 0 0 8px 2px rgba(255, 224, 130, .85);
    z-index: 3;
  }
  .now-dot.night {
    background: #dbeafe; box-shadow: 0 0 7px 2px rgba(147, 197, 253, .75);
  }
  .comp-dot {
    position: absolute; top: 50%; width: 6px; height: 6px;
    transform: translate(-50%, -50%); border-radius: 50%;
    background: #f8fafc; border: 1px solid rgba(15, 23, 42, .7);
    opacity: .9; z-index: 2;
  }
  .foot {
    display: flex; align-items: center; gap: 6px; color: #93a0ad;
    font-size: 11px; font-variant-numeric: tabular-nums;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .foot b { font-weight: 600; color: inherit; }
  .foot .right { margin-left: auto; flex: 0 0 auto; }
</style>
<div class="top">
  <span class="icon" id="icon">·</span>
  <span class="temp" id="temp">—</span>
  <span class="cond" id="cond"></span>
  <span class="pill" id="pill"></span>
</div>
<div class="ribbon-wrap">
  <div class="ribbon" id="ribbon">
    <div class="ribbon-shimmer"></div>
  </div>
</div>
<div class="foot">
  <span id="facts"></span>
  <span class="right" id="astro"></span>
</div>
<script>
  const $ = (id) => document.getElementById(id)
  const pct = (m) => Math.max(0, Math.min(100, (m / 1440) * 100)).toFixed(2) + '%'
  const buildGradient = (b) => {
    const ba = b.blue_am_start_min ?? 320
    const sr = b.sunrise_min ?? 380
    const ga = b.golden_am_end_min ?? 430
    const gp = b.golden_pm_start_min ?? 1020
    const ss = b.sunset_min ?? 1080
    const bp = b.blue_pm_end_min ?? 1130
    const mid = (ga + gp) / 2
    return 'linear-gradient(90deg,'
      + '#0b1124 0%,'
      + '#0f1b38 ' + pct(Math.max(0, ba - 35)) + ','
      + '#265394 ' + pct(ba) + ','
      + '#ea7b47 ' + pct(sr) + ','
      + '#f8c468 ' + pct(ga) + ','
      + '#78c8f5 ' + pct(ga + (mid - ga) * 0.45) + ','
      + '#bae6fd ' + pct(mid) + ','
      + '#78c8f5 ' + pct(gp - (gp - mid) * 0.45) + ','
      + '#f7b955 ' + pct(gp) + ','
      + '#e6653d ' + pct(ss) + ','
      + '#285292 ' + pct(bp) + ','
      + '#0f1b38 ' + pct(Math.min(1440, bp + 40)) + ','
      + '#0b1124 100%)'
  }
  const paint = (msg) => {
    const d = msg.data || {}
    document.body.classList.toggle('light', msg.theme === 'light')
    $('icon').textContent = d.icon || '·'
    $('temp').textContent = d.temp == null ? '—' : Math.round(d.temp) + '°'
    $('cond').textContent = d.text || ''
    const pill = $('pill')
    pill.textContent = d.walk_text || d.countdown || ''
    pill.className = 'pill ' + (d.walk_level || '')
    pill.style.display = pill.textContent ? '' : 'none'

    const ribbon = $('ribbon')
    const b = d.bands || {}
    ribbon.style.background = buildGradient(b)
    let html = '<div class="ribbon-shimmer"></div>'
    if (b.sunrise_min != null) html += '<span class="tick" style="left:' + pct(b.sunrise_min) + '"></span>'
    if (b.sunset_min != null) html += '<span class="tick" style="left:' + pct(b.sunset_min) + '"></span>'
    const comps = Array.isArray(d.companions) ? d.companions : []
    comps.forEach((c) => {
      if (c && c.now_min != null) {
        html += '<span class="comp-dot" title="' + (c.label || '') + ' ' + (c.local_time || '') + '" style="left:' + pct(c.now_min) + '"></span>'
      }
    })
    if (d.now_min != null) {
      const isNight = d.phase === 'night' || d.phase === 'twilight_am' || d.phase === 'twilight_pm'
      html += '<span class="now-dot' + (isNight ? ' night' : '') + '" style="left:' + pct(d.now_min) + '"></span>'
    }
    ribbon.innerHTML = html

    const L = d.labels || {}
    $('facts').innerHTML = [
      d.hi != null ? (L.hi || 'H') + ' <b>' + Math.round(d.hi) + '°</b>' : '',
      d.lo != null ? (L.lo || 'L') + ' <b>' + Math.round(d.lo) + '°</b>' : '',
      d.countdown ? '<b>' + d.countdown + '</b>' : '',
    ].filter(Boolean).join(' · ')
    $('astro').textContent = [
      b.sunrise && b.sunset ? b.sunrise + '–' + b.sunset : '',
      d.moon_icon ? d.moon_icon + (d.moon_illum != null ? ' ' + d.moon_illum + '%' : '') : '',
    ].filter(Boolean).join(' · ')
  }
  addEventListener('message', (event) => {
    const msg = event.data
    if (!msg || msg.type !== 'ihub:cell') return
    paint(msg)
  })
</script>
"""


def _hero(data: dict, loc: dict, unit: str, dial: dict, companions: list[dict]) -> dict:
    """The card's own drawing payload: weather + flowing light ribbon + moon + companions."""
    now, today = data["now"], (data["days"] or [{}])[0]
    dl = dial["daylight"]
    if dl["next_event"] == "sunset" and dl["remaining_min"] > 0:
        countdown = t("hero.daylight_left", time=_fmt_dur(dl["remaining_min"]))
    elif dl["next_event"] == "sunrise" and dl["next_event_in_min"] > 0:
        countdown = t("hero.sunrise_in", time=_fmt_dur(dl["next_event_in_min"]))
    else:
        countdown = dial["sun"]["phase_text"]

    return {
        "name": loc["name"],
        "icon": W.wmo_emoji(now["code"]),
        "text": _label(now["code"]),
        "temp": now["temp"],
        "hi": today.get("hi"),
        "lo": today.get("lo"),
        "unit": unit,
        "now_min": dial["now_min"],
        "phase": dial["sun"]["phase"],
        "bands": dial["bands"],
        "countdown": countdown,
        "walk_level": dial["walk"]["level"],
        "walk_text": dial["walk"]["text"],
        "moon_icon": dial["moon"]["icon"],
        "moon_illum": dial["moon"]["illumination"],
        "companions": [
            {"label": c["label"], "local_time": c["local_time"], "now_min": c["now_min"]}
            for c in companions
        ],
        "labels": {"hi": t("hero.hi"), "lo": t("hero.lo")},
    }


TOOL_META = {"ready": lambda: True, "status": _status, "tiles": _tiles}


# ---------------------------------------------------------------- cells


def _fetch_tiles(specs: list[dict]) -> dict:
    """`{cell_id: outcome}` for the whole batch; one failure is one cell's problem, never the batch."""
    cfg = W.load()
    by_id = {loc["id"]: loc for loc in cfg["locations"]}
    out: dict[str, dict] = {}
    for spec in specs:
        loc_id = str((spec.get("params") or {}).get("location") or "")
        loc = by_id.get(loc_id)
        if loc is None:
            out[spec["id"]] = err(t("err.unknown_location", id=loc_id),
                                  t("err.unknown_location_hint"))
            continue
        try:
            data = W.fetch(loc)
        except Exception:  # noqa: BLE001 — a network failure is this cell's status, not an exception
            out[spec["id"]] = err(t("err.fetch"), t("err.fetch_hint"))
            continue
        now, today = data["now"], (data["days"] or [{}])[0]
        unit = cfg["unit"]
        dial, companions = _build_daylight(data, loc, cfg)
        summary = t(
            "cell.header",
            text=_label(now["code"]),
            hi=W.temp(today.get("hi"), unit),
            lo=W.temp(today.get("lo"), unit),
        )
        detail = [
            {"text": t("cell.detail.day",
                       date=day["date"][5:],
                       text=_label(day["code"]),
                       hi=W.temp(day["hi"], unit),
                       lo=W.temp(day["lo"], unit),
                       pop=day["pop"] if day.get("pop") is not None else "—")}
            for day in data["days"][1:4]
        ]
        out[spec["id"]] = ok(clip(summary, 80), detail=detail, updated_at=None,
                             blocks=[{"label": t("cell.block.temp"), "value": W.temp(now["temp"], unit)},
                                     {"label": t("cell.block.hi"), "value": W.temp(today.get("hi"), unit)},
                                     {"label": t("cell.block.lo"), "value": W.temp(today.get("lo"), unit)}],
                             embed={"html": HERO, "data": _hero(data, loc, unit, dial, companions)})
    return out


# ---------------------------------------------------------------- routes


def _pick(location: str | None) -> dict:
    """The location to read: by id/name when configured, otherwise geocoded on the spot."""
    cfg = W.load()
    if not location:
        if not cfg["locations"]:
            raise ToolError(t("status.none"), hint=t("err.config_hint"))
        return cfg["locations"][0]
    for loc in cfg["locations"]:
        if loc["id"] == location or loc["name"] == location:
            return loc
    found = _places(location, count=1)
    if not found:
        raise ToolError(t("err.unknown_location", id=location), hint=t("err.unknown_location_hint"))
    try:
        return W.make_location(found[0]["name"], found[0]["lat"], found[0]["lon"], tz=found[0].get("tz"))
    except (TypeError, ValueError):
        raise ToolError(t("err.unknown_location", id=location), hint=t("err.unknown_location_hint"))


def _config_get() -> dict:
    cfg = W.load()
    return {"ok": True, "config": cfg, "path": str(W.config_path())}


def _config_save(payload: dict | None = None) -> dict:
    """Accept `{unit, locations}`; a location is `{name, lat, lon}` (id is derived from the name)."""
    cfg = W.load()
    unit = _field(payload, "unit")
    raw = _field(payload, "locations")
    if unit in ("c", "f"):
        cfg["unit"] = unit
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ToolError(t("err.config"), hint=t("err.config_hint"))
    if isinstance(raw, list):
        locations = []
        for item in raw:
            if not isinstance(item, dict):
                raise ToolError(t("err.config"), hint=t("err.config_hint"))
            try:
                locations.append(W.make_location(item.get("name"), item.get("lat"), item.get("lon"),
                                                 loc_id=item.get("id"), tz=item.get("tz")))
            except (TypeError, ValueError):
                raise ToolError(t("err.config"), hint=t("err.config_hint"))
        cfg["locations"] = locations
    W.save(cfg)
    return {"ok": True, "config": W.load(), "path": str(W.config_path())}


def _search(q: str) -> dict:
    """Place search for the panel's "add a location" box; an empty list is a normal answer."""
    return {"ok": True, "query": q, "results": _places(q)}


def _location_add(payload: dict | None = None) -> dict:
    """Add one place: coordinates from a search result, or just a name this plugin geocodes itself."""
    name = str(_field(payload, "name") or "").strip()
    lat, lon = _field(payload, "lat"), _field(payload, "lon")
    region, tz = "", ""
    if lat is None or lon is None:
        if not name:
            raise ToolError(t("err.config"), hint=t("err.config_hint"))
        found = _places(name, count=1)
        if not found:
            raise ToolError(t("search.none", q=name), hint=t("search.hint"))
        lat, lon, region, tz = found[0]["lat"], found[0]["lon"], found[0]["region"], found[0].get("tz", "")
    try:
        loc = W.make_location(name, lat, lon, tz=tz)
    except (TypeError, ValueError):
        raise ToolError(t("err.config"), hint=t("err.config_hint"))
    cfg = W.save(W.add_location(W.load(), loc))
    return {"ok": True, "location": loc, "region": region, "config": cfg,
            "path": str(W.config_path())}


def _location_remove(location: str) -> dict:
    cfg, removed = W.drop_location(W.load(), location)
    if not removed:
        raise ToolError(t("err.unknown_location", id=location), hint=t("err.unknown_location_hint"))
    return {"ok": True, "removed": location, "config": W.save(cfg),
            "path": str(W.config_path())}


def _companion_add(payload: dict | None = None) -> dict:
    """Add or update up to 2 cross-timezone companion overlays for the Daylight Dial."""
    name = str(_field(payload, "name") or "").strip()
    label = str(_field(payload, "label") or "").strip()
    lat, lon = _field(payload, "lat"), _field(payload, "lon")
    tz = str(_field(payload, "tz") or "").strip()
    if lat is None or lon is None:
        if not name:
            raise ToolError(t("err.config"), hint=t("err.config_hint"))
        found = _places(name, count=1)
        if not found:
            raise ToolError(t("search.none", q=name), hint=t("search.hint"))
        lat, lon = found[0]["lat"], found[0]["lon"]
        tz = tz or str(found[0].get("tz") or "")
    try:
        comp = W.make_companion(name, lat, lon, label=label or name, tz=tz)
    except (TypeError, ValueError):
        raise ToolError(t("err.config"), hint=t("err.config_hint"))
    cfg = W.save(W.add_companion(W.load(), comp))
    return {"ok": True, "companion": comp, "config": cfg, "path": str(W.config_path())}


def _companion_remove(companion: str) -> dict:
    cfg, removed = W.drop_companion(W.load(), companion)
    if not removed:
        raise ToolError(t("err.unknown_companion", id=companion), hint=t("err.config_hint"))
    return {"ok": True, "removed": companion, "config": W.save(cfg),
            "path": str(W.config_path())}


def _forecast(location: str | None = None) -> dict:
    loc = _pick(location)
    try:
        data = W.fetch(loc)
    except Exception:
        raise ToolError(t("err.fetch"), hint=t("err.fetch_hint"))
    cfg = W.load()
    unit = cfg["unit"]
    dial, companions = _build_daylight(data, loc, cfg)
    for day in data["days"]:
        day["text"] = _label(day["code"])
        day["icon"] = W.wmo_emoji(day["code"])
    for hour in data["hours"]:
        hour["icon"] = W.wmo_emoji(hour["code"])
    for key in ("temp", "apparent"):
        if data["now"].get(key) is not None:
            data["now"][key] = round(data["now"][key]) if unit == "c" else round(data["now"][key] * 9 / 5 + 32)
    data["now"]["text"] = _label(data["now"]["code"])
    data["now"]["icon"] = W.wmo_emoji(data["now"]["code"])
    data["unit"] = W.unit_label(unit)
    data["daylight"] = dial
    data["companions"] = companions
    return {"ok": True, **data}


# ---------------------------------------------------------------- CLI


def _cli_now(location: str = "") -> int:
    data = _forecast(location or None)
    now = data["now"]
    print(t(
        "cli.now_line",
        name=data["location"]["name"],
        temp=f"{now['temp']}{data['unit']}",
        icon=now["icon"],
        text=now["text"],
        humidity=now["humidity"],
        wind=now["wind"],
    ))
    return 0


def _cli_forecast(location: str = "") -> int:
    data = _forecast(location or None)
    print(data["location"]["name"])
    for day in data["days"]:
        print(t(
            "cli.day_line",
            date=day["date"],
            icon=day["icon"],
            text=day["text"].ljust(8),
            hi=day["hi"],
            lo=day["lo"],
            pop=day["pop"],
        ))
    return 0


def _cli_list() -> int:
    cfg = W.load()
    if not cfg["locations"]:
        print(t("status.none"))
        return 0
    for loc in cfg["locations"]:
        print(t("cli.list_line", id=loc["id"].ljust(14), name=loc["name"].ljust(12),
                lat=loc["lat"], lon=loc["lon"]))
    return 0


def _cli_search(q: str = "", json_out: bool = False) -> int:
    q = str(q or "").strip()
    if not q:
        raise ToolError(t("cli.search_usage"))
    found = _places(q)
    if json_out:
        print(json.dumps({"ok": True, "query": q, "results": found}, ensure_ascii=False, indent=2))
        return 0
    if not found:
        raise ToolError(t("search.none", q=q), hint=t("search.hint"))
    for item in found:
        print(t("cli.search_line", name=item["name"].ljust(12), region=item["region"],
                lat=item["lat"], lon=item["lon"]))
    print(t("cli.search_tip", name=found[0]["name"]))
    return 0


def _cli_add(name: str = "", lat: str = "", lon: str = "", json_out: bool = False) -> int:
    """`add <name>` looks the place up; `add <name> <lat> <lon>` keeps coordinates as typed."""
    name = str(name or "").strip()
    lat, lon = str(lat or "").strip(), str(lon or "").strip()
    region, tz, others = "", "", []
    if not name:
        raise ToolError(t("cli.add_usage"))
    if not lat or not lon:
        found = _places(name)
        if not found:
            raise ToolError(t("search.none", q=name), hint=t("search.hint"))
        lat, lon = str(found[0]["lat"]), str(found[0]["lon"])
        region, tz = found[0]["region"], str(found[0].get("tz") or "")
        seen, others = {found[0]["region"]}, []
        for item in found[1:]:
            if item["region"] in seen:
                continue
            seen.add(item["region"])
            others.append(item)
        others = others[:3]
    try:
        loc = W.make_location(name, lat, lon, tz=tz)
    except (TypeError, ValueError):
        raise ToolError(t("err.config"), hint=t("cli.add_usage"))
    W.save(W.add_location(W.load(), loc))
    if json_out:
        print(json.dumps({"ok": True, "location": loc, "region": region},
                         ensure_ascii=False, indent=2))
        return 0
    if region:
        print(t("cli.added_where", name=loc["name"], region=region, id=loc["id"]))
    else:
        print(t("cli.added", name=loc["name"], id=loc["id"]))
    if others:
        listing = "; ".join(f"{x['name']} ({x['region']})" if x["region"] else x["name"] for x in others)
        print(t("cli.more_matches", list=listing))
    return 0


def _cli_remove(location: str = "") -> int:
    location = str(location or "").strip()
    cfg, removed = W.drop_location(W.load(), location)
    if not removed:
        raise ToolError(t("err.unknown_location", id=location), hint=t("err.unknown_location_hint"))
    W.save(cfg)
    print(t("cli.removed", id=location))
    return 0
