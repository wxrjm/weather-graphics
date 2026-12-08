"""Output folder layout.

"category" (default): output/<run>/<Category>/<name>.png for wide, plus Vertical/, Post/, Square/ inside each category
                      e.g. "Rain & Flooding/3 Day Rainfall Potential.png", "Rain & Flooding/Square/3 Day Rainfall Potential Big Text.png"
"flat"    (old):      output/<run>/<name>.png (wide), vertical/, post/, square/, Tropical/
Pick with config "output_layout". The same layout is mirrored into output/latest_rickywx.
"""
import re

CATEGORIES = [  # (folder, test on the graphic name with _full/_big removed) - first match wins
    ("Holidays", lambda n: n == "holiday_countdown" or n.endswith("_forecast")),
    ("Model Data", lambda n: n.startswith(("model_", "rrfs_"))),
    ("Forecast", lambda n: n in ("daily", "what_to_know", "key_messages", "7day", "hourly", "hourly_temp_line", "current", "commute", "weekend",
                                    "holiday_countdown", "rain_timing", "sunset_quality", "precip_timeline", "pressure_trend", "aches_pains", "today_vs_tomorrow", "today_vs_tomorrow_pm", "week_warmest_vs_coldest_morning", "week_warmest_vs_coldest_afternoon", "what_to_expect", "what_to_expect_impacts") or n.startswith(("fronts_", "city_table", "rain_timing_event"))),
    ("Hazard Outlooks", lambda n: n.startswith("hazout")),
    ("Safety Graphics", lambda n: n.startswith("safety_")),
    ("SPC Outlooks", lambda n: n.startswith(("spc_", "state_spc"))),
    ("Severe & Alerts", lambda n: n.startswith(("nadocast", "alert", "weather_aware", "warning_count"))),
    ("Temperature", lambda n: n.startswith(("feels_like", "wind_chill", "dewpoints", "above_average", "below_average", "record_watch",
                                               "first_freeze", "asos_", "nbm_", "frost_", "freeze_", "temp_drop", "state_highs", "state_lows", "state_windchill", "state_dew", "state_frost", "hr_highs", "hr_lows", "degree_days", "temp_vs_normal"))),
    ("Rain & Flooding", lambda n: n.startswith(("rain_totals", "wpc_qpf", "ero_", "state_qpf", "state_ero", "obs_rain", "state_pop", "ffg_", "rain_reports",
                                                   "storm_rain_reports", "river"))),
    ("Snow & Ice", lambda n: n.startswith(("snow", "state_snow", "ice_", "wssi", "storm_snow_reports"))),
    ("Wind", lambda n: n.startswith(("state_wind", "state_gust", "hr_gust", "big_gust", "gust_peaks_24")) or n in ("wind", "wind_map", "gust_map", "storm_wind_reports", "gust_table_48", "gust_peaks", "gust_bars_48", "gust_bars_48_dir", "outage_risk", "outage_map", "wind_color", "peak_wind_hourly", "gust_peak_map")),
    ("Tides & Coast", lambda n: n.startswith(("tides", "tide_error", "high_tides", "tidal_flood", "beach", "sound_flood"))),
    ("Tropical", lambda n: n.startswith(("tropics", "Tropical/"))),
    ("Long Range", lambda n: n.startswith("cpc_")),
    ("Climate & Drought", lambda n: n in ("yesterday", "month_rain", "month_highs_cal", "month_rain_cal", "month_last_highs_cal", "month_last_rain_cal", "month_review_highs_cal", "month_review_rain_cal", "drought", "drought_stencil")),
    ("Air Quality & Sun", lambda n: n in ("air_quality", "sun_uv", "aurora")),
    ("Aviation", lambda n: n == "aviation"),
    ("More", lambda n: True),
]
SIZES = {"wide": "Wide", "vertical": "Vertical", "post": "Post", "square": "Square"}
SIZE_KEYS = {v: k for k, v in SIZES.items()}


ACRONYMS = {"spc", "ero", "qpf", "wpc", "ndfd", "cpc", "ffg", "uv", "nws", "va", "nc", "hrbt", "mmmbt", "wssi", "nhc", "aqi",
            "ahps", "obx", "nao", "enso", "dma", "orf", "cwg", "oem", "mrms", "pm", "am", "id", "tv"}
WORDS = {"obs": "Observed", "pop": "Rain Chance", "dew": "Dew Points", "gust": "Gusts", "gusts": "Gusts", "hr": "Hampton Roads",
         "wx": "Weather", "temps": "Temperatures", "temp": "Temperature", "ero": "Excessive Rain", "feels": "Feels", "wo": "With",
         "d8": "Days 8-14", "d3": "Days 3-7", "tidal": "Tidal", "t": ""}
SMALL = {"of", "and", "vs", "to", "the", "in", "for", "at", "on"}
RAW_PREFIX = ("alert_", "river_")  # kept lower-case with their number so OBS can still find alert_1.png ... via the latest-folder rename


TITLES = {
    "tidal_flood_highest": "Highest Tides - Callouts",
    "tidal_flood_values": "Tidal Flooding - Plotted Levels", "tidal_flood_values_bay": "Bay Tidal Flooding - Plotted Levels",
    **{f"rain_timing_event{_i}": f"Rain Timing - Event {_i}" for _i in range(1, 6)},
    **{f"hr_gust_day{_i}": f"Hampton Roads Gusts Day {_i}" for _i in range(1, 8)},
    "spc_tornado_day1": "SPC Day 1 Tornado Outlook", "spc_wind_day1": "SPC Day 1 Damaging Wind Outlook", "spc_hail_day1": "SPC Day 1 Large Hail Outlook", "spc_tornado_day2": "SPC Day 2 Tornado Outlook", "spc_wind_day2": "SPC Day 2 Damaging Wind Outlook", "spc_hail_day2": "SPC Day 2 Large Hail Outlook", "spc_3panel_day1": "SPC Day 1 Severe Risks Hampton Roads 3 Panel", "spc_3panel_day2": "SPC Day 2 Severe Risks Hampton Roads 3 Panel", 
    "model_compare_rain": "Model Rainfall Comparison", "model_compare_gust": "Model Wind Gust Comparison", "model_compare_rain_5day": "5 Day Model Rainfall Comparison", "model_compare_ai_rain": "GFS and Euro vs AI Models Rainfall", "model_compare_ai_wind": "GFS and Euro vs AI Models Max Winds", "model_compare_gust_5day": "5 Day Model Max Wind Gust Comparison",
    "rrfs_rain": "RRFS Rainfall Forecast", "rrfs_gust": "RRFS Peak Gusts", "rrfs_wind": "RRFS Sustained Winds", "rrfs_radar": "RRFS Future Radar",
    "precip_timeline": "Precipitation Timeline", "today_vs_tomorrow": "Today vs Tomorrow Morning", "today_vs_tomorrow_pm": "Today vs Tomorrow Afternoon", "week_warmest_vs_coldest_morning": "Warmest Day vs Coldest Morning", "week_warmest_vs_coldest_afternoon": "Warmest Day vs Coldest Afternoon", "what_to_expect": "What To Expect", "what_to_expect_impacts": "What To Expect - Impacts",
    "safety_hurricane_hunters": "Hurricane Hunters Plane Comparison", "safety_urban_flooding": "Urban Area Flooding",
    "safety_high_risk_damage": "High Risk Days Flood Damage", "safety_flood_risk_levels": "Flood Risk Levels",
    "safety_tire_pressure": "Tire Pressure Dropping", "safety_freezing_rain": "Freezing Rain Setup", "safety_wind_impacts": "Wind Impacts",
    "safety_how_hail_forms": "How Hail Forms", "safety_severe_risk_levels": "Severe Weather Risk Levels",
    "safety_tornado_safety": "Tornado Safety",
    "safety_svr_watch_vs_warning": "Severe Thunderstorm Watch vs Warning",
    "safety_derecho": "What Is a Derecho",
    "safety_shelf_cloud": "Shelf Cloud",
    "safety_lightning_safety": "Lightning Safety",
    "safety_hail_safety": "Hail Safety",
    "safety_ef_scale": "Enhanced Fujita Scale",
    "safety_tornado_emergency": "Tornado Emergency",
    "safety_waterspouts": "Waterspouts",
    "safety_tropical_tornadoes": "Tropical Tornadoes",
    "safety_vehicle_tornado": "Tornado While Driving",
    "safety_ffw_watch_vs_warning": "Flash Flood Watch vs Warning",
    "safety_flood_depth": "How Deep Is Too Deep",
    "safety_tidal_flooding": "Tidal Flooding",  # whole-name / prefix overrides for the graphics whose snake_case doesn't title-case well
    "tide_error": "Tide Forecast Check", "snow_probability": "Snow Probability", "temp_vs_normal": "Above or Below Average", "big_gust_24": "24 Hour Max Gusts - Big Text", "outage_risk": "Power Outage Risk", "outage_map": "Power Outage Risk Map", "wind_color": "Peak Wind Gusts - Color Coded", "peak_wind_hourly": "Peak Wind Day - Hourly Gusts", "gust_peak_map": "Peak Gust Map - Windiest Day", "sun_uv": "Sun & UV", "city_table": "City Forecast Table",
    "obs_rain": "Observed Rainfall", "gust_bars_48": "48 Hour Gust Bars", "gust_bars_48_dir": "48 Hour Gust Bars With Wind Direction", "gust_table_48": "48 Hour Gust Table",
    "gust_peaks": "Peak Gusts", "gust_peaks_24": "Peak Gusts - 24 Hours", "gust_peaks_24_big": "Peak Gusts - 24 Hours - Big Text", "cpc_8_14": "CPC 8-14 Day", "cpc_3_7": "CPC 3-7 Day", "sound_flood": "Sound Side Flooding",
    "what_to_know": "What to Know", "key_messages": "Key Messages", "weather_aware": "Be Weather Aware", "feels_like": "Heat Index", "month_rain": "Rainfall So Far",
    "yesterday": "Climate Report", "aches_pains": "Aches and Pains Forecast", "nbm_10day": "NBM 10 Day Highs and Lows", "month_highs_cal": "Month Highs Calendar", "hourly_temp_line": "Hourly Temperatures - Drops Marked", "month_last_highs_cal": "Last Month - Temperature Calendar", "month_last_rain_cal": "Last Month - Rainfall Calendar", "month_review_highs_cal": "Month in Review - Temperature Calendar", "month_review_rain_cal": "Month in Review - Rain and Snow Calendar", "month_rain_cal": "Month Rainfall Calendar", "pressure_trend": "7 Day Pressure Trend", "frost_trend": "Frost & Freeze Forecast", "state_spc_day4_8": "SPC Day 4-8 Severe Outlook", "drought_stencil": "Drought Monitor VA NC Stencil", "drought": "Drought Monitor", "temp_drop": "Temperature Drop", "wpc_qpf": "Rainfall Potential", "rain_totals_big": "Rain Totals Big Text",
}


for _k, _l in {"gfs": "GFS", "ecmwf": "ECMWF", "icon": "ICON", "gem": "GEM", "hrrr": "HRRR", "nbm": "NBM", "aifs": "AIFS", "aigfs": "AIGFS"}.items():
    TITLES[f"model_rain_{_k}"] = f"{_l} Rainfall Forecast"
    TITLES[f"model_gust_{_k}"] = f"{_l} Peak Gusts"


def pretty(name):
    """'obs_rain_24hr_state_full' -> 'Observed Rain 24 Hour State Full Screen': Title Case with spaces, ready to share.
    Config "pretty_filenames": false keeps the old snake_case names."""
    name = re.sub(r"^(T_)?\d+_", "", name)  # hurricane-set order numbers ("05_wind_chances") are dropped from the title
    suffix = ""
    for tag, label in (("_full", " Full Screen"), ("_big", " Big Text")):
        if name.endswith(tag):
            name, suffix = name[: -len(tag)], label
    m = re.fullmatch(r"wpc_qpf_(\d+)day(_.+)?", name)  # WPC rainfall: "3 Day Rainfall Potential" (+ " State")
    if m:
        name = f"{m.group(1)}_day_rainfall_potential{m.group(2) or ''}"
    m = re.fullmatch(r"wpc_qpf_day(\d+)(_.+)?", name)
    if m:
        name = f"day_{m.group(1)}_rainfall_potential{m.group(2) or ''}"
    m = re.fullmatch(r"wpc_qpf_d(\d+)_(\d+)(_.+)?", name)
    if m:
        name = f"day_{m.group(1)}-{m.group(2)}_rainfall_potential{m.group(3) or ''}"
    m = re.fullmatch(r"hazout_(.+)_day(\d+)", name)  # Hazard Outlooks: "Frost Freeze Outlook Day 2"
    if m:
        name = f"{m.group(1)}_outlook_day{m.group(2)}"
    elif name == "hazout_week":
        name = "7_day_hazard_outlook"
    m = re.fullmatch(r"asos_(low|high)_(map|table)", name)
    if m:
        name = f"recorded_{m.group(1)}s_so_far_today_{m.group(2)}"
    out = []
    head = ""
    for k in sorted(TITLES, key=len, reverse=True):  # longest prefix wins: "obs_rain_24hr" -> "Observed Rainfall" + rest
        if name == k or name.startswith(k + "_"):
            head, name = TITLES[k], name[len(k) + 1:]
            break
    if head:
        out.append(head)
    for i, w in enumerate(name.split("_") if name else []):
        lw = w.lower()
        m = re.fullmatch(r"(\d+)(day|days|hr|hrs|hour|hours|min|mm|in)", lw)
        if lw == "7day":
            out.append("7-Day")
        elif lw == "rain" and i == 0 and name.startswith("rain_"):
            out.append("Rain")
        elif m:
            unit = {"day": "Day", "days": "Day", "hr": "Hour", "hrs": "Hour", "hour": "Hour", "hours": "Hour", "min": "Min"}.get(m.group(2))
            out.append(f"{m.group(1)} {unit}" if unit else w)
        elif re.fullmatch(r"day\d+", lw):
            out.append("Day " + lw[3:])
        elif lw in WORDS:
            if WORDS[lw]:
                out.append(WORDS[lw])
        elif lw in ACRONYMS:
            out.append(lw.upper())
        elif lw in SMALL and i:
            out.append(lw)
        else:
            out.append(w[:1].upper() + w[1:])
    return (" ".join(out) + suffix).strip()


def file_stem(name, cfg):
    return name if cfg.get("pretty_filenames") is False else pretty(name)


def base_name(name):
    return re.sub(r"_(full|big)$", "", name)


def category(name):
    b = base_name(name)
    return next(folder for folder, test in CATEGORIES if test(b))


def path_for(out_dir, name, fmt, cfg):
    """Where graphic `name` (may start with "Tropical/") in format `fmt` is saved."""
    if (cfg.get("output_layout") or "category") == "flat":
        if name.startswith("Tropical/"):
            return out_dir / "Tropical" / ("" if fmt == "wide" else fmt) / f"{file_stem(name.split('/', 1)[1], cfg)}.png"
        return (out_dir if fmt == "wide" else out_dir / fmt) / f"{file_stem(name, cfg)}.png"
    leaf = file_stem(name.split("/", 1)[1] if name.startswith("Tropical/") else name, cfg)
    if fmt == "wide":  # wide sits right in the category folder so it's the first thing you see
        return out_dir / category(name) / f"{leaf}.png"
    return out_dir / category(name) / SIZES.get(fmt, fmt) / f"{leaf}.png"
