"""Hourly temperature line for Norfolk Int'l (NDFD hourly temps, next 48 h) with big drops marked.

A "big drop" is a fall of hrtemp_drop_f (default 10) degrees or more within hrtemp_drop_hours (default 6) hours.
Each one gets a red band over the hours it covers and a callout with the size, the hours it takes and the start/end times.
Data: pkg["hourly_ext"] (time, temp).  Config: hrtemp_hours (48), hrtemp_drop_f (10), hrtemp_drop_hours (6).
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from .theme import C, Canvas

RAMP = [(10, (150, 110, 230)), (32, (80, 140, 255)), (50, (70, 200, 230)), (65, (120, 210, 120)),
        (78, (250, 210, 70)), (88, (250, 150, 50)), (98, (235, 70, 60))]
RED = (235, 70, 70)


def _col(t):
    if t <= RAMP[0][0]:
        return RAMP[0][1]
    for (a, ca), (b, cb) in zip(RAMP, RAMP[1:]):
        if t <= b:
            k = (t - a) / (b - a)
            return tuple(int(ca[i] + (cb[i] - ca[i]) * k) for i in range(3))
    return RAMP[-1][1]


def find_drops(temps, min_drop, within):
    """-> [(i, j, drop)] non-overlapping, biggest first: temps[i] - temps[j] >= min_drop with 0 < j - i <= within."""
    cand = []
    for i in range(len(temps)):
        best = max(((temps[i] - temps[j], j) for j in range(i + 1, min(len(temps), i + within + 1))), default=None)
        if best and best[0] >= min_drop:
            cand.append((best[0], i, best[1]))
    out = []
    for d, i, j in sorted(cand, key=lambda c: (-c[0], c[1])):
        if all(j < a or i > b for a, b, _ in out):
            out.append((i, j, d))
    return sorted(out)


def _hr(t):
    return t.strftime("%-I %p")


def hourly_temp_line(pkg, cfg):
    tz = ZoneInfo(cfg["timezone"])
    rows = []
    for h in (pkg.get("hourly_ext") or [])[:cfg.get("hrtemp_hours", 48) + 1]:
        if h.get("temp") is not None:
            rows.append((datetime.fromisoformat(h["time"]).astimezone(tz), float(h["temp"])))
    if len(rows) < 12:
        return None
    ts = [t for t, _ in rows]
    tv = [v for _, v in rows]
    drops = find_drops(tv, cfg.get("hrtemp_drop_f", 10), cfg.get("hrtemp_drop_hours", 6))
    cv = Canvas(cfg)
    name = (pkg.get("location") or {}).get("name", "Norfolk Int'l")
    cv.header("HOURLY TEMPERATURES", f"{name}  ·  NEXT {len(rows) - 1} HOURS")
    M, W, tall = cv.M, cv.W, cv.tall
    x0, y0 = M, 205
    pw, ph = W - 2 * M, cv.H - 205 - 105
    cv.rect(x0, y0, pw, ph, C["panel"], r=18)
    px0, px1 = x0 + 90, x0 + pw - 40
    top_pad = 140 if drops else 70
    py0, py1 = y0 + top_pad, y0 + ph - 110
    lo, hi = min(tv), max(tv)
    g0, g1 = int(lo // 10) * 10 - 10, int(hi // 10) * 10 + 20
    n = len(rows) - 1

    def X(i):
        return px0 + (px1 - px0) * i / n

    def Y(v):
        return py1 - (py1 - py0) * (v - g0) / (g1 - g0)

    for g in range(g0, g1 + 1, 10):
        cv.rect(px0, Y(g), px1 - px0, 1.5, (255, 255, 255, 28))
        cv.text(px0 - 14, Y(g), f"{g}°", 20, "bold", C["muted"], anchor="rm")
    # day boundaries
    for i, t in enumerate(ts):
        if t.hour == 0 and i > 0:
            cv.rect(X(i) - 1, py0 - 10, 2, py1 - py0 + 10, (255, 255, 255, 45))
    days = []
    s = 0
    for i, t in enumerate(ts + [None]):
        if t is None or (i > 0 and ts[i - 1].date() != t.date()):
            days.append((s, i - 1))
            s = i
    for a, b in days:
        if b - a >= 3:
            cx = (X(a) + X(b)) / 2
            cv.text(cx, py1 + 56, ts[a].strftime("%a").upper(), 24 if not tall else 20, "bold", anchor="mm")
            cv.text(cx, py1 + 82, f"{ts[a].month}/{ts[a].day}", 16, "medium", C["muted"], anchor="mm")
    lab = 6 if tall else 3
    for i, t in enumerate(ts):  # a tick for every hour, longer every 3 h, label every 3 h (6 h on tall)
        big = t.hour % 3 == 0
        tl = 14 if big else 8
        cv.rect(X(i) - 1, py1, 2, tl, (255, 255, 255, 150 if big else 90))
        if t.hour % lab == 0:
            cv.text(X(i), py1 + 28, _hr(t).replace(" ", "").lower(), 14, "medium", C["muted"], anchor="mm")
    # drop bands (behind the line)
    for i, j, d in drops:
        cv.rect(X(i), py0 - 10, X(j) - X(i), py1 - py0 + 10, (*RED, 55), r=6)
    # line, coloured by temperature
    for i in range(n):
        cv.line([(X(i), Y(tv[i])), (X(i + 1), Y(tv[i + 1]))], (*_col((tv[i] + tv[i + 1]) / 2), 255), 7 if not tall else 8)
    for i, j, d in drops:
        cv.line([(X(k), Y(tv[k])) for k in range(i, j + 1)], (*RED, 255), 11 if not tall else 12)
    # point values every 3 hours, high and low always
    hi_i, lo_i = tv.index(hi), tv.index(lo)
    dd = cv.d
    for i in range(len(rows)):
        key = i in (hi_i, lo_i)
        if abs(i - hi_i) <= 2 and i != hi_i or abs(i - lo_i) <= 2 and i != lo_i:
            continue  # keep clear of the high / low labels
        if key or (i % 3 == 0 and not tall) or (i % 6 == 0 and tall):
            r = 9 if key else 5
            cv.rect(X(i) - r, Y(tv[i]) - r, 2 * r, 2 * r, (255, 255, 255, 255) if key else (*_col(tv[i]), 255), r=r)
            up = i != lo_i and not (i in [j for _, j, _ in drops])
            if key or i % (3 if not tall else 6) == 0:
                cv.text(X(i), Y(tv[i]) + (-24 if up else 26), f"{tv[i]:.0f}°", 26 if key else 20, "bold",
                        anchor="mm", stroke=2)
    # now marker
    cv.rect(X(0) - 2, py0 - 10, 4, py1 - py0 + 10, (255, 255, 255, 170))
    cv.text(X(0) + 8, py0 - 18, "NOW", 16, "bold", C["muted"], anchor="lm")
    # callouts
    for k, (i, j, d) in enumerate(drops):
        w = 250 if not tall else 230
        cx = min(max((X(i) + X(j)) / 2, px0 + w / 2), px1 - w / 2)
        by = y0 + 20
        cv.rect(cx - w / 2, by, w, 104, (*RED, 255), r=14)
        cv.text(cx, by + 34, f"−{d:.0f}° DROP", 32 if not tall else 28, "bold", (255, 255, 255), anchor="mm")
        cv.text(cx, by + 68, f"IN {j - i} HOURS", 22, "bold", (255, 255, 255), anchor="mm")
        cv.text(cx, by + 92, f"{_hr(ts[i])} to {_hr(ts[j])}  ·  {tv[i]:.0f}° to {tv[j]:.0f}°", 15, "medium", (255, 255, 255), anchor="mm", maxw=w - 16)
        cv.rect(X(i) if False else cx - 1, by + 104, 2, max(0, py0 - 10 - by - 104), (*RED, 160))
    if not drops:
        cv.text(px1, y0 + 34, f"NO DROPS OF {cfg.get('hrtemp_drop_f', 10)}°+ WITHIN {cfg.get('hrtemp_drop_hours', 6)} HOURS",
                20, "bold", C["muted"], anchor="rm")
    cv.footer(pkg)
    return cv


def hourly_temp_graphics(pkg, cfg):
    g = hourly_temp_line(pkg, cfg)
    return [("hourly_temp_line", g)] if g else None
