"""NDFD gridded maps on the county stencil: snowfall forecast and wind speed / gust forecast.

Data: the official NDFD GRIB2 files on tgftp.nws.noaa.gov (free, no key), full 2.5 km grid.
  snow  = ds.snow.bin  (6-hr snowfall, metres)       -> total over the next N hours
  wind  = ds.wspd.bin  (sustained wind, m/s)          -> max over the next 24 hours
  gust  = ds.wgust.bin (wind gust, m/s)                -> max over the next 24 hours
GRIB2 decoding needs the free ecCodes library + numpy (see README: `pip install eccodes numpy`).
If they're missing these graphics are skipped with a message; nothing else is affected.
"""
import os
import tempfile
import warnings
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import outlookmap
from .alertmap import _paste_rounded
from .theme import Canvas, C, z

TGFTP = "https://tgftp.nws.noaa.gov/SL.us008001/ST.opnl/DF.gr2/DC.ndfd/AR.{sector}/VP.{vp}/ds.{elem}.bin"

SNOW_BINS = [  # inches -> color (light blue -> purple -> pink, broadcast-style)
    (0.1, (200, 226, 246)), (0.5, (150, 200, 240)), (1, (98, 164, 232)), (2, (52, 120, 214)),
    (3, (32, 82, 190)), (4, (22, 52, 150)), (6, (112, 80, 200)), (8, (150, 60, 190)),
    (10, (192, 52, 168)), (12, (226, 64, 128)), (18, (244, 120, 120)), (24, (252, 180, 180)),
]
WIND_BINS = [  # mph -> color (Ricky's wind gust table)
    (5, (169, 222, 235)), (10, (107, 194, 211)), (15, (68, 169, 173)), (20, (113, 198, 92)),
    (25, (221, 219, 69)), (30, (248, 189, 50)), (35, (245, 137, 40)), (40, (233, 87, 38)),
    (50, (208, 41, 55)), (60, (171, 31, 133)), (75, (204, 92, 224)),
]


WIND_VIEW = (-78.3, -74.65, 35.65, 38.4)  # w, e, s, n -- Richmond to the Atlantic, Salisbury to Nags Head


def _wind_box(cfg):
    return tuple(cfg.get("wind_view") or WIND_VIEW)


MARGIN = 2.6  # degrees of data kept around a map's box so contours reach every edge of the graphic


def _bin(v, bins):
    col = None
    for t, c in bins:
        if v + 1e-9 >= t:
            col = c
    return col


# ------------------------------------------------------------------ fetch + decode
def _download(url, dest, ua, max_age_s=1800):
    p = Path(dest)
    if p.exists() and time.time() - p.stat().st_mtime < max_age_s:
        return p
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=120) as r, open(str(p) + ".part", "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    os.replace(str(p) + ".part", p)
    return p


SCAN_INFO = {}  # what the last decoded GRIB looked like (shown by tools/frost_probe.py)


def _fix_row_order(vals, lon=None, flip=None):
    """Some NDFD files decode with every other row mirrored left-to-right relative to its coordinates (alternate-row
    scanning), which drops values from the far western grid edge (cold, inland) next to the coast in stripes.
    Un-mirrors those rows when that makes neighbouring rows MUCH more alike; smooth fields already in order are
    left alone. `lon` (2-D) says which rows run east-to-west; `flip` re-uses an earlier decision (boolean per row).
    -> (values, flip rows or None)"""
    import numpy as np
    if flip is not None:
        out = vals.copy()
        out[flip] = out[flip, ::-1]
        return out, flip
    if vals.ndim != 2 or vals.shape[0] < 6 or vals.shape[1] < 6:
        return vals, None

    def rough(a):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanmean(np.abs(np.diff(a, axis=0)))

    base = rough(vals)
    if not np.isfinite(base) or base <= 0:
        return vals, None
    cands = []
    if lon is not None:
        dec = lon[:, -1] < lon[:, 0]  # rows whose coordinates run east -> west
        if dec.any() and not dec.all():
            cands.append(dec)
    odd = np.zeros(vals.shape[0], dtype=bool)
    odd[1::2] = True
    cands += [odd, ~odd]
    for k, rows in enumerate(cands):
        t = vals.copy()
        t[rows] = t[rows, ::-1]
        r = rough(t)
        if np.isfinite(r) and r < 0.6 * base:  # first candidate that clearly repairs it wins (coordinate-based first)
            return t, rows
    return vals, None


def _messages(path, box):
    """Yield (valid_end_utc, lat2d, lon2d, values2d) cropped to box, using ecCodes."""
    import eccodes
    import numpy as np
    w, e, s, n = box
    crop = flip = None
    with open(path, "rb") as f:
        while True:
            gid = eccodes.codes_grib_new_from_file(f)
            if gid is None:
                break
            try:
                nx, ny = eccodes.codes_get(gid, "Nx"), eccodes.codes_get(gid, "Ny")
                vd, vt = eccodes.codes_get(gid, "validityDate"), eccodes.codes_get(gid, "validityTime")
                valid = datetime.strptime(f"{vd}{vt:04d}", "%Y%m%d%H%M").replace(tzinfo=timezone.utc)
                vals = eccodes.codes_get_values(gid).reshape(ny, nx)
                miss = eccodes.codes_get(gid, "missingValue")
                vals = np.where(vals == miss, np.nan, vals)
                if crop is None:
                    lat = eccodes.codes_get_array(gid, "latitudes").reshape(ny, nx)
                    lon = eccodes.codes_get_array(gid, "longitudes").reshape(ny, nx)
                    lon = np.where(lon > 180, lon - 360, lon)
                    vals, flip = _fix_row_order(vals, lon)
                    SCAN_INFO.update({"shape": (ny, nx), "rows_flipped": 0 if flip is None else int(flip.sum())})
                    for key in ("alternativeRowScanning", "jPointsAreConsecutive", "iScansNegatively", "jScansPositively", "gridType"):
                        try:
                            SCAN_INFO[key] = eccodes.codes_get(gid, key)
                        except Exception:
                            pass
                    # generous margin: the map view is stretched to the graphic's shape, so it shows more than `box`
                    m = (lon >= w - MARGIN) & (lon <= e + MARGIN) & (lat >= s - MARGIN) & (lat <= n + MARGIN)
                    if not m.any():
                        raise RuntimeError("sector does not cover the map area")
                    rows, cols = np.where(m)
                    crop = (rows.min(), rows.max() + 1, cols.min(), cols.max() + 1)
                    clat, clon = lat[crop[0]:crop[1], crop[2]:crop[3]], lon[crop[0]:crop[1], crop[2]:crop[3]]
                else:
                    vals, _ = _fix_row_order(vals, flip=flip) if flip is not None else (vals, None)
                yield valid, clat, clon, vals[crop[0]:crop[1], crop[2]:crop[3]]
            finally:
                eccodes.codes_release(gid)


def _covers(lat, lon, box):
    w, e, s, n = box  # a sector must reach a buffer around the map so the data fills the whole graphic
    w, e, s, n = w - 1.0, e + 1.0, s - 1.0, n + 1.0
    return lon.min() <= w + 0.5 and lon.max() >= e - 1.5 and lat.min() <= s + 0.3 and lat.max() >= n - 0.3


def fetch(cfg, cache_dir, now_utc, debug=False):
    """-> {"snow": {...}, "wind": {...}, "gust": {...}, "errors": [...]}; fields are numpy grids."""
    out = {"errors": []}
    try:
        import eccodes  # noqa: F401
        import numpy  # noqa: F401
    except Exception:
        out["errors"].append("snow/wind maps need ecCodes + numpy:  pip install eccodes numpy  "
                             "(or: conda install -c conda-forge python-eccodes numpy)")
        print("  ! " + out["errors"][-1])
        return out
    import numpy as np
    snow_box = tuple(cfg.get("outlook_view") or outlookmap.VIEW_BOX)
    ua = cfg["user_agent"]
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    sectors = cfg.get("ndfd_sectors", ["midatlan", "conus"])
    want = {"snow": ("snow", cfg.get("snow_hours", 72)), "wind": ("wspd", max(24, 24 * cfg.get("outage_days", 5))),
            "gust": ("wgust", max(24, 24 * cfg.get("outage_days", 5)))}  # wind / gust: also per-day fields (windiest day)
    for key, (elem, hours) in want.items():
        if key != "snow" and key not in (cfg.get("wind_maps") or ["wind", "gust"]):
            continue
        end = now_utc + timedelta(hours=hours)
        box = snow_box if key == "snow" else _wind_box(cfg)
        for sector in sectors:
            try:
                grids, lat = [], None
                for vp in ("001-003",) if hours <= 72 else ("001-003", "004-007"):
                    url = TGFTP.format(sector=sector, vp=vp, elem=elem)
                    path = _download(url, cache / f"ndfd_{sector}_{vp}_{elem}.bin", ua)
                    for valid, la, lo, v in _messages(path, box):
                        lat, lon = la, lo
                        if key == "snow":  # 6-h accumulations: keep periods ending after now, within window
                            if now_utc < valid <= end + timedelta(hours=5):
                                grids.append((valid, v))
                        elif now_utc - timedelta(hours=1) <= valid <= end:
                            grids.append((valid, v))
                if lat is None or not _covers(lat, lon, box):
                    raise RuntimeError(f"{sector} sector doesn't cover the map")
                if not grids:
                    raise RuntimeError("no forecast times in range")
                stack = np.stack([g for _, g in grids])
                if key == "snow":
                    field = np.nansum(stack, axis=0) * 39.3701  # m -> in
                else:
                    first = [g for t, g in grids if t <= now_utc + timedelta(hours=24)] or [grids[0][1]]
                    field = np.nanmax(np.stack(first), axis=0) * 2.23694  # m/s -> mph (next 24 h)
                    if key in ("gust", "wind"):
                        from zoneinfo import ZoneInfo
                        tz = ZoneInfo(cfg["timezone"])
                        byday = {}
                        for t, g in grids:
                            byday.setdefault(t.astimezone(tz).date(), []).append(g)
                        out[f"{key}_days"] = [{"date": d, "lat": lat, "lon": lon, "val": np.nanmax(np.stack(v), axis=0) * 2.23694,
                                             "start": now_utc, "end": end, "sector": sector} for d, v in sorted(byday.items())]
                out[key] = {"lat": lat, "lon": lon, "val": field,
                            "start": min(t for t, _ in grids) - (timedelta(hours=6) if key == "snow" else timedelta()),
                            "end": max(t for t, _ in grids), "sector": sector}
                if debug:
                    print(f"   [ndfd] {key}: {sector}, {len(grids)} times, max {np.nanmax(field):.1f}")
                break
            except Exception as ex:
                if debug:
                    print(f"   [ndfd] {key} from {sector} failed: {ex}")
                last = ex
        else:
            out["errors"].append(f"NDFD {key}: {last}")
            print(f"  ! NDFD {key} map unavailable: {last}")
    return out


# ------------------------------------------------------------------ drawing
def _box_blur(a, r, passes=3):
    """Separable box blur repeated `passes` times (~Gaussian), edge-padded. a: 2-D float array."""
    import numpy as np
    for _ in range(passes):
        for ax in (0, 1):
            pad = [(0, 0), (0, 0)]
            pad[ax] = (r + 1, r)
            c = np.cumsum(np.pad(a, pad, mode="edge"), axis=ax, dtype=np.float64)
            hi = np.take(c, range(2 * r + 1, c.shape[ax]), axis=ax)
            lo = np.take(c, range(0, c.shape[ax] - 2 * r - 1), axis=ax)
            a = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return a


def _cell_painter(field, bins, alpha=255, smooth=0, ramp=False):
    """Draw every grid cell as a quad whose corners are midpoints between cell centres."""
    import numpy as np
    lat, lon, val = field["lat"], field["lon"], field["val"]
    if smooth:  # blend neighbouring grid cells first (NaN-aware) so isolated spikes don't make speckles
        m0 = (~np.isnan(val)).astype(np.float32)
        r0 = max(1, int(round(smooth)))
        v0 = _box_blur(np.nan_to_num(val).astype(np.float32) * m0, r0, 3)
        w0 = _box_blur(m0, r0, 3)
        val = np.where(m0 > 0, v0 / np.maximum(w0, 1e-3), np.nan)

    def pad(a):
        a = np.pad(a, 1, mode="edge")
        a[0, :] = 2 * a[1, :] - a[2, :]
        a[-1, :] = 2 * a[-2, :] - a[-3, :]
        a[:, 0] = 2 * a[:, 1] - a[:, 2]
        a[:, -1] = 2 * a[:, -2] - a[:, -3]
        return (a[:-1, :-1] + a[1:, :-1] + a[:-1, 1:] + a[1:, 1:]) / 4  # corners, shape (ny+1, nx+1)

    clat, clon = pad(lat), pad(lon)

    def paint(d, proj):
        """Rasterize each cell's id, look up its value, blur the *values* (normalized by coverage so
        no-data doesn't drag edges down), then bin -> contours follow the interpolated field smoothly."""
        from PIL import Image, ImageDraw
        base = d._image
        W, H = base.size
        ids = Image.new("I", (W, H), 0)
        di = ImageDraw.Draw(ids)
        ny, nx = val.shape
        flat = np.full(ny * nx + 1, np.nan, dtype=np.float32)
        try:  # only paint cells that can show up in this view (the data is cropped with a wide margin)
            xs_, ys_ = proj(clon[:-1, :-1], clat[:-1, :-1])
            near = (xs_ > -220) & (xs_ < W + 220) & (ys_ > -220) & (ys_ < H + 220)
        except Exception:
            near = np.ones((ny, nx), dtype=bool)
        for j in range(ny):
            row = val[j]
            if not near[j].any():
                continue
            for i in range(nx):
                v = row[i]
                if v != v or not near[j, i]:
                    continue
                k = j * nx + i + 1
                flat[k] = v
                di.polygon([proj(clon[j, i], clat[j, i]), proj(clon[j, i + 1], clat[j, i + 1]),
                            proj(clon[j + 1, i + 1], clat[j + 1, i + 1]), proj(clon[j + 1, i], clat[j + 1, i])], fill=k)
        idarr = np.asarray(ids, dtype=np.int64)
        v = flat[idarr]
        m = (~np.isnan(v)).astype(np.float32)
        v = np.nan_to_num(v) * m
        cx0, cy0 = proj(clon[ny // 2, nx // 2], clat[ny // 2, nx // 2])
        cx1, _ = proj(clon[ny // 2, nx // 2 + 1], clat[ny // 2, nx // 2 + 1])
        cell = max(1.0, abs(cx1 - cx0))
        r = max(2, int(round(cell * (0.75 if not smooth else 1.1))))
        passes = 3 if not smooth else 5
        vs, ms = _box_blur(v, r, passes), _box_blur(m, r, passes)
        field_ = np.where(ms > 1e-3, vs / np.maximum(ms, 1e-3), np.nan)
        cls = np.zeros((H, W), dtype=np.uint8)
        for k, (t, _) in enumerate(bins):
            cls[field_ + 1e-9 >= t] = k + 1
        cols = np.array([(0, 0, 0)] + [c for _, c in bins], dtype=np.uint8)
        rgb = cols[cls]
        edge = np.clip((ms - 0.35) / 0.3, 0, 1)  # soft, anti-aliased outer edge
        a = (edge * alpha * (cls > 0)).astype(np.uint8)
        if ramp:  # smooth mode: blend colors continuously between the legend stops; the lightest values fade into the map
            ts = np.array([t for t, _ in bins], dtype=np.float32)
            fv = np.nan_to_num(field_, nan=0.0)
            rgb = np.stack([np.interp(fv, ts, np.array([c[ch] for _, c in bins], dtype=np.float32)) for ch in range(3)],
                           axis=-1).astype(np.uint8)
            t_hi = ts[min(3, len(ts) - 1)]
            fade = 0.55 + 0.45 * np.clip((fv - ts[0]) / max(1e-6, t_hi - ts[0]), 0, 1)
            a = (edge * alpha * fade * (fv >= ts[0] - 1e-9)).astype(np.uint8)
        layer = Image.fromarray(np.dstack([rgb, a]), "RGBA")
        base.alpha_composite(layer)
    return paint


def _value_at(field, lon, lat):
    import numpy as np
    d = (field["lat"] - lat) ** 2 + ((field["lon"] - lon) * np.cos(np.radians(lat))) ** 2
    j, i = np.unravel_index(np.nanargmin(d), d.shape)
    v = field["val"][j, i]
    return None if v != v else float(v)


def _plotted_range(field, ext):
    """(lowest, highest) value actually drawn inside the visible extent (w, e, s, n)."""
    import numpy as np
    w, e, so, n = ext
    m = (field["lon"] >= w) & (field["lon"] <= e) & (field["lat"] >= so) & (field["lat"] <= n) & ~np.isnan(field["val"])
    if not m.any():
        return None
    return float(field["val"][m].min()), float(field["val"][m].max())


def _trim_bins(bins, rng):
    """Keep only the legend bins that appear inside the plotted range (no unused high end)."""
    if not rng:
        return bins
    lo, hi = rng
    keep = [(t, c) for i, (t, c) in enumerate(bins)
            if t <= hi + 1e-9 and (i + 1 >= len(bins) or bins[i + 1][0] > lo + 1e-9)]
    return keep or bins


def _color_bar(cv, x, y, bins, unit, maxw):
    bw = min(maxw, 64 * len(bins) + 40)
    cv.rect(x, y, bw, 58, (13, 21, 38, 225), r=10)
    seg = (bw - 40) / len(bins)
    for i, (t, c) in enumerate(bins):
        cv.rect(x + 10 + i * seg, y + 8, seg, 18, (*c, 255))
        cv.text(x + 10 + i * seg, y + 48, f"{t:g}", 17, "bold", anchor="ls")
    cv.text(x + bw - 10, y + 48, unit, 15, "bold", C["muted"], anchor="rs")


def _snow_txt(v):
    if v is None or v < 0.1:
        return "NONE"
    if v < 1:
        return 'UNDER 1"'
    steps = [(2, '1–2"'), (3, '2–3"'), (4, '3–4"'), (6, '4–6"'), (8, '6–8"'), (10, '8–10"'),
             (12, '10–12"'), (18, '12–18"'), (24, '18–24"')]
    return next((t for lim, t in steps if v < lim), '24"+')


def _map_graphic(field, bins, unit, title, subtitle, head_txt, meaning, rows, pkg, cfg, fmt_row, view=None, smooth=0,
                 rows_title="LOCAL FORECAST", source=None, fs=None, day=None, fs_day=None):
    """fs = optional (field, subtitle, head_txt, meaning): the Full Screen twin shows that field instead (e.g. the windiest day)."""
    cv = Canvas(cfg)
    cv.header(title, subtitle)
    (mx, my, mw, mh), (px, py, pw_, ph_) = cv.split()
    lay = outlookmap.draw_map([], mw, mh, cfg, outline=False, painter=_cell_painter(field, bins, smooth=smooth, ramp=cfg.get('map_color_mode') == 'smooth'), view=view)
    _paste_rounded(cv, lay, mx, my)
    cv.d.rounded_rectangle([z(mx), z(my), z(mx + mw), z(my + mh)], radius=z(18), outline=(255, 255, 255, 90), width=z(2))
    ext = tuple(view or cfg.get("outlook_view") or outlookmap.VIEW_BOX)
    lbins = _trim_bins(bins, _plotted_range(field, ext))
    _color_bar(cv, mx + 16, my + mh - 70, lbins, unit, mw - 32)
    hv = _value_at(field, cfg["location"]["lon"], cfg["location"]["lat"])
    head_col = _bin(hv or 0, bins) or (70, 86, 112)
    side_rows = []
    for name, la, lo in cfg.get("outlook_points") or outlookmap.POINTS:
        v = _value_at(field, lo, la)
        side_rows.append((name, _bin(v or 0, bins), fmt_row(v)))
    area = cfg["location"].get("area", "Hampton Roads Area").upper()
    outlookmap._side(cv, px, py, pw_, ph_, head_col, f"{area}  ·  {day}" if day else area,
                     head_txt(hv), meaning(hv), side_rows, rows_title)
    src = ("SAMPLE DATA" + (f"  ·  {source.split('·')[-1].strip()}" if source and "Z RUN" in source else "")
           if "SAMPLE" in pkg.get("source", "") else (source or "National Weather Service (NDFD)"))
    cv.footer(pkg, source=src)
    from . import fullscreen
    if fs:  # the Full Screen twin uses a different field / label
        field, subtitle, head_txt, meaning = fs
        lbins = _trim_bins(bins, _plotted_range(field, ext))
        hv = _value_at(field, cfg["location"]["lon"], cfg["location"]["lat"])
        head_col = _bin(hv or 0, bins) or (70, 86, 112)
        side_rows = [(name, _bin(_value_at(field, lo, la) or 0, bins), fmt_row(_value_at(field, lo, la)))
                     for name, la, lo in cfg.get("outlook_points") or outlookmap.POINTS]
    fullscreen.attach(cv, title=title, subtitle=subtitle,
                      map_fn=lambda pw, ph, view: outlookmap.draw_map([], pw, ph, cfg, outline=False,
                                                                       painter=_cell_painter(field, bins, smooth=smooth, ramp=cfg.get('map_color_mode') == 'smooth'), view=view),
                      box=tuple(view or cfg.get("outlook_view") or outlookmap.VIEW_BOX),
                      head_label=(f"{area}  ·  {fs_day or day}" if (fs_day or day) else area), head_value=head_txt(hv),
                      head_col=head_col, meaning=meaning(hv), rows=side_rows,
                      overlay=lambda c, x, y, mw_: _color_bar(c, x, y, lbins, unit, mw_), source=src,
                      legend_fn=lambda ext: _plotted_range(field, ext), legend_bins=bins, legend_unit=unit)
    return cv


def windiest_day(data, key, cfg):
    """(field for the windiest local day of the period, 'FRIDAY NOV 27') -- the day with the highest value in the map area."""
    from datetime import datetime
    ext = tuple(_wind_box(cfg))
    best = None
    for d in (data or {}).get(f"{key}_days") or []:
        r = _plotted_range(d, ext)
        if r and (best is None or r[1] > best[1]):
            best = (d, r[1])
    if not best:
        return None
    dd = best[0]["date"]
    return best[0], dd.strftime("%A %b %-d").upper(), dd


def _when(t, tz):
    lt = t.astimezone(tz)
    return f"{lt.strftime('%a').upper()} {lt.strftime('%I %p').lstrip('0')}"


def ndfd_maps(pkg, cfg):
    data = pkg.get("_ndfdmaps")
    if not data:
        return None
    tz = ZoneInfo(cfg["timezone"])
    out = []
    snow = data.get("snow")
    if snow is not None:
        import numpy as np
        mx = float(np.nanmax(snow["val"])) if snow["val"].size else 0
        if mx >= cfg.get("snow_map_min", 0.1) or cfg.get("snow_map_always"):
            out.append(("snow_map", _map_graphic(
                snow, SNOW_BINS, "IN", "SNOWFALL FORECAST",
                f"THROUGH {_when(snow['end'], tz)}  ·  NATIONAL WEATHER SERVICE",
                lambda v: _snow_txt(v) if v and v >= 0.1 else "NO SNOW EXPECTED",
                lambda v: (f"NWS forecast snowfall for the Hampton Roads area: {_snow_txt(v).lower().replace('–', ' to ')}. "
                           "Totals can shift quickly with small changes in the storm track.") if v and v >= 0.1
                else "No accumulating snow is in the NWS forecast for the Hampton Roads area.",
                None, pkg, cfg, lambda v: _snow_txt(v).replace("UNDER", "<"))))
        else:
            print("  - snow_map: no snow in the forecast, skipped")
    for key, label in (("wind", "SUSTAINED WINDS"), ("gust", "WIND GUSTS")):
        f = data.get(key)
        if f is None:
            continue
        step = cfg.get("gust_round_to", 5) if key == "gust" else 1  # gusts: nearest 5 mph (10, 15, 20...)
        rnd = lambda v, step=step: int(step * round(v / step))
        pre = "MAX " if key == "wind" else ""
        what = "sustained winds" if key == "wind" else "peak gusts"
        head = lambda v, rnd=rnd: f"{rnd(v)} MPH" if v is not None else "N/A"

        def txt(day, key=key, rnd=rnd, what=what):
            when = f"on {day.title()}" if day else "over the next 24 hours"
            if key == "wind":
                return lambda v: (f"Strongest sustained winds in the Hampton Roads area {when}: around {rnd(v)} mph."
                                  if v is not None else "Wind data unavailable.")
            return lambda v: ((f"Peak gusts in the Hampton Roads area {when}: up to {rnd(v)} mph."
                               + (" Secure loose outdoor items." if v and v >= 35 else "")) if v is not None else "Wind data unavailable.")
        wd = windiest_day(data, key, cfg)
        title = "WIND FORECAST" if key == "wind" else "PEAK WIND GUSTS"
        _n = datetime.fromisoformat(pkg["issued"]).astimezone(tz)
        _d = lambda t: f"{t.strftime('%a').upper()} {t.strftime('%b').upper()} {t.day}"
        sub24 = f"NEXT 24 HOURS ({_d(_n)} – {_d(_n + timedelta(hours=24))})  ·  {pre}{label}  ·  NATIONAL WEATHER SERVICE"
        subw = f"WINDIEST DAY: {wd[1]}  ·  {pre}{label}  ·  NATIONAL WEATHER SERVICE" if wd else None
        kw = dict(view=_wind_box(cfg), smooth=cfg.get("wind_smooth", 2))
        fmt = lambda v, rnd=rnd: f"{rnd(v)} mph" if v is not None else "--"
        # normal graphic: next 24 hours; its Full Screen twin: the windiest day of the period
        out.append((f"{key}_map", _map_graphic(f, WIND_BINS, "MPH", title, sub24, head, txt(None), None, pkg, cfg, fmt,
                                               fs=(wd[0], subw, head, txt(wd[1])) if wd else None, fs_day=wd[1] if wd else None, **kw)))
        if key == "gust" and wd:  # dedicated windiest-day gust map (normal + Full Screen)
            out.append(("gust_peak_map", _map_graphic(wd[0], WIND_BINS, "MPH", "PEAK WIND GUSTS", subw, head, txt(wd[1]),
                                                      None, pkg, cfg, fmt, day=wd[1], **kw)))
    return out or None


# ------------------------------------------------------------------ sample data
def sample(now_utc):
    """Synthetic NDFD-like grids (2.5 km) for offline testing: a coastal snowstorm + windy day."""
    import numpy as np
    lat = np.linspace(32.0, 42.0, 300)[:, None] * np.ones((1, 330))
    lon = np.ones((300, 1)) * np.linspace(-82.0, -70.0, 330)[None, :]
    blob = lambda cx, cy, sx, sy: np.exp(-(((lon - cx) / sx) ** 2 + ((lat - cy) / sy) ** 2))
    snow = 9 * blob(-76.6, 36.7, 1.1, 0.55) + 3 * blob(-77.8, 37.4, 0.9, 0.6) - 0.6
    wind = 12 + 22 * blob(-75.4, 36.3, 1.2, 1.0) + 6 * blob(-76.2, 37.4, 0.8, 0.5)
    gust = wind * 1.45 + 3
    mk = lambda v, hrs: {"lat": lat, "lon": lon, "val": v, "start": now_utc, "end": now_utc + timedelta(hours=hrs),
                         "sector": "sample"}
    from datetime import date
    days, wdays = [], []
    for i, k in enumerate((0.8, 1.15, 0.9, 0.7, 0.6)):  # synthetic: day 2 is the windiest
        d = mk(gust * k, 24)
        d["date"] = (now_utc + timedelta(days=i)).date()
        days.append(d)
        w = mk(wind * k, 24)
        w["date"] = d["date"]
        wdays.append(w)
    return {"snow": mk(np.clip(snow, 0, None), 48), "wind": mk(wind, 24), "gust": mk(gust, 24), "gust_days": days, "wind_days": wdays, "errors": []}
