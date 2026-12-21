"""Build the phone-friendly gallery page from output/latest_rickywx.

    python tools/build_site.py output/latest_rickywx _site

Makes _site/index.html (tabs for Wide / Vertical / Post / Square, grouped sections, light JPG thumbnails,
tap to view full size with Download + Share buttons) and copies the full-size PNGs next to it.
Used by the GitHub workflow; also works locally (open _site/index.html).
"""
import html
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root, for wxgfx
from wxgfx.timefmt import sft  # noqa: E402

FORMATS = [("wide", "Wide", "16:9 · TV / YouTube", ""), ("vertical", "Vertical", "9:16 · Stories / Reels", "vertical"),
           ("post", "Post", "4:5 · FB / IG feed", "post"), ("square", "Square", "1:1 · FB / IG", "square")]
SECTIONS = [  # (title, test on file stem) - first match wins
    ("Hurricane Threat", lambda n: n.startswith("T_")),
    ("Alerts & Be Weather Aware", lambda n: n.startswith(("alert", "weather_aware", "warning_count"))),
    ("Forecast", lambda n: n in ("daily", "what_to_know", "7day", "hourly", "current", "commute", "weekend",
                                 "above_average", "below_average", "holiday_countdown")),
    ("Charts", lambda n: n in ("feels_like", "wind_chill", "dewpoints", "rain_totals", "wind", "sun_uv",
                               "air_quality")),
    ("Big Text Maps", lambda n: n.endswith(("_big", " Big Text"))),
    ("Full-Screen Maps", lambda n: n.endswith(("_full", " Full Screen")) or n == "drought"),
    ("Severe & Rain Outlooks", lambda n: n.startswith(("spc_", "ero_", "wpc_qpf", "cpc_"))),
    ("Winter", lambda n: n.startswith(("snow", "ice_prob", "wssi"))),
    ("Wind Maps", lambda n: n in ("wind_map", "gust_map")),
    ("Tides & Flooding", lambda n: n.startswith(("tides", "high_tides", "tidal_flood", "river", "beach"))),
    ("Climate", lambda n: n in ("yesterday", "month_rain", "record_watch", "first_freeze")),
    ("Frost & Freeze", lambda n: n.startswith("frost_")),
    ("More", lambda n: True),
]
NICE = {"7day": "7-Day Forecast", "what_to_know": "What To Know", "weather_aware": "Be Weather Aware",
        "spc_day1": "SPC Day 1", "spc_day2": "SPC Day 2", "spc_day3": "SPC Day 3", "ero_day1": "Excessive Rain Day 1",
        "ero_day2": "Excessive Rain Day 2", "ero_day3": "Excessive Rain Day 3", "sun_uv": "Sun & UV",
        "yesterday": "Climate Report", "month_rain": "Rainfall So Far", "feels_like": "Heat Index"}


def nice(stem):
    import re as _re
    if " " in stem and "_" not in stem:  # already a share-ready title ("Observed Rainfall 24 Hour")
        return stem
    if _re.match(r"^(T_)?\d+_", stem):  # hurricane set: "05_wind_chances" -> "Wind Chances"
        return _re.sub(r"^(T_)?\d+_", "", stem).replace("_", " ").title().replace("Nhc", "NHC")
    if stem in NICE:
        return NICE[stem]
    full, big = stem.endswith("_full"), stem.endswith("_big")
    s = stem[:-5] if full else stem[:-4] if big else stem
    s = NICE.get(s, s.replace("wpc_qpf_", "Rain ").replace("_state", " (VA/NC)").replace("_", " ").title()
                 .replace("Day1", "Day 1").replace("Day2", "Day 2").replace("Day3", "Day 3").replace("Days1-3", "Days 1-3")
                 .replace("In ", '" ').replace("Cpc", "CPC").replace("Wssi", "WSSI").replace("Spc", "SPC")
                 .replace("Ero", "Excessive Rain").replace("D8 14", "Days 8-14").replace("D3 7", "Days 3-7"))
    return s + (" · Full Screen" if full else " · Big Text" if big else "")


CAT_ORDER = ["Forecast", "SPC Outlooks", "Severe & Alerts", "Temperature", "Rain & Flooding", "Snow & Ice", "Wind", "Tides & Coast",
             "Tropical", "Long Range", "Climate & Drought", "Air Quality & Sun", "Aviation", "More"]


def _collect(src):
    """-> {format key: [(section title, png path)]} for both the category layout
    ("04 Rain & Flooding/Square/x.png") and the old flat one (x.png, square/x.png, Tropical/square/x.png)."""
    import re as _re
    sizes = {"Wide": "wide", "Vertical": "vertical", "Post": "post", "Square": "square"}
    out = {}
    for p in sorted(src.rglob("*.png")):
        parts = p.relative_to(src).parts[:-1]
        m = _re.match(r"^(?:\d+ )?(.+)$", parts[0]) if parts else None
        if m and parts[0] in ("vertical", "post", "square"):  # old flat layout, not a category folder
            m = None
        if m and (len(parts) == 1 or (len(parts) == 2 and parts[1] in sizes)):  # category layout (wide at the top)
            sect, key = m.group(1), (sizes[parts[1]] if len(parts) == 2 else "wide")
            if sect == "Tropical":
                sect = "Hurricane Threat"
            ORDER[sect] = 0 if sect == "Hurricane Threat" else CAT_ORDER.index(sect) + 1 if sect in CAT_ORDER else 99  # storm set first, then 01, 02...
        else:  # flat layout
            trop = bool(parts) and parts[0] == "Tropical"
            rest = parts[1:] if trop else parts
            key = rest[0] if rest else "wide"
            if key not in sizes.values() or len(rest) > 1:
                continue
            sect = "Hurricane Threat" if trop else next(t for t, test in SECTIONS if test(p.stem))
            if trop:
                out.setdefault(key, []).append((sect, p, "T_" + p.name))
                continue
        out.setdefault(key, []).append((sect, p, p.name))
    return out


ORDER = {t: i for i, (t, _) in enumerate([("Hurricane Threat", 0)] + [(t, 0) for t, _ in SECTIONS])}


def build(src, dst, repo=None):
    src, dst = Path(src), Path(dst)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    issued, caption = None, ""
    fj = src / "forecast.json"
    if fj.exists():
        try:
            issued = json.loads(fj.read_text(encoding="utf-8")).get("issued_label")
        except (OSError, ValueError):
            pass
    if (src / "caption.txt").exists():
        caption = (src / "caption.txt").read_text(encoding="utf-8").strip()
    tabs = []
    found = _collect(src)
    for key, label, hint, sub in FORMATS:
        items = found.get(key) or []
        if not items:
            continue
        (dst / "img" / key).mkdir(parents=True)
        (dst / "thumb" / key).mkdir(parents=True)
        groups = {}
        for sect, p, pub in items:
            tgt = dst / "img" / key / pub
            shutil.copy2(p, tgt)
            im = Image.open(tgt).convert("RGB")
            im.thumbnail((480, 480), Image.LANCZOS)
            im.save(dst / "thumb" / key / (tgt.stem + ".jpg"), quality=78, optimize=True)
            groups.setdefault(sect, []).append(tgt)
        tabs.append((key, label, hint, dict(sorted(groups.items(), key=lambda kv: ORDER.get(kv[0], 99)))))
    keys = {}
    if (src / "graphic_keys.json").exists():  # file name -> graphic key (written by run.py), for the per-graphic "Render now"
        try:
            keys = json.loads((src / "graphic_keys.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    stamp = issued or sft(datetime.now(), "%-I:%M %p %a %b %-d")
    run_url = f"https://github.com/{repo}/actions/workflows/weather-graphics.yml" if repo else None
    parts = []
    for i, (key, label, hint, groups) in enumerate(tabs):
        body = []
        for title, items in groups.items():
            if not items:
                continue
            cards = "".join(
                f'<button class="card" data-full="img/{key}/{html.escape(p.name)}" data-name="{html.escape(p.name)}" data-key="{html.escape(keys.get(p.stem, ""))}">'
                f'<img loading="lazy" src="thumb/{key}/{html.escape(p.stem)}.jpg" alt="{html.escape(nice(p.stem))}">'
                f'<span>{html.escape(nice(p.stem))}</span></button>' for p in items)
            body.append(f'<h2>{html.escape(title)} <small>{len(items)}</small></h2><div class="grid g-{key}">{cards}</div>')
        parts.append(f'<section id="t-{key}" class="tab{" on" if i == 0 else ""}"><p class="hint">{html.escape(hint)}</p>'
                     + "".join(body) + "</section>")
    tabbar = "".join(f'<button class="tb{" on" if i == 0 else ""}" data-t="{k}">{html.escape(l)}</button>'
                     for i, (k, l, _, _) in enumerate(tabs))
    page = TEMPLATE.replace("{{STAMP}}", html.escape(stamp)).replace("{{TABS}}", tabbar).replace("{{BODY}}", "".join(parts)) \
        .replace("{{CAPTION}}", html.escape(caption)).replace("{{REPO}}", repo or "").replace("{{RUN}}", (
            f'<a class="run" href="{run_url}">Run now ↗</a>' if run_url else ""))
    (dst / "index.html").write_text(page, encoding="utf-8")
    (dst / ".nojekyll").write_text("")
    v = Path(__file__).with_name("viewer.html")  # OBS fullscreen viewer / picker
    if v.exists():
        shutil.copy2(v, dst / "viewer.html")
    print(f"Built {dst / 'index.html'}: {sum(len(v) for t in tabs for v in t[3].values())} images")


TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0d1526"><meta name="apple-mobile-web-app-capable" content="yes">
<title>Weather Graphics</title>
<style>
:root{--bg:#0d1526;--panel:#1b2a45;--panel2:#22345a;--text:#f3f6fb;--muted:#9fb0cc;--accent:#58c8ff}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--text);
font:15px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{position:sticky;top:0;z-index:5;background:linear-gradient(#1b2b46,#0d1526);padding:14px 16px 10px;
border-bottom:1px solid #2a3c60}
h1{margin:0;font-size:20px;letter-spacing:.3px}.sub{color:var(--muted);font-size:13px;margin-top:2px;
display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.run{color:var(--accent);text-decoration:none;font-weight:600}
.tabs{display:flex;gap:6px;margin-top:10px;overflow-x:auto}
.tb{flex:0 0 auto;border:0;border-radius:999px;padding:8px 14px;background:var(--panel);color:var(--muted);
font-weight:600;font-size:14px}.tb.on{background:var(--accent);color:#08213a}
main{padding:6px 16px 40px;max-width:1200px;margin:0 auto}
.tab{display:none}.tab.on{display:block}.hint{color:var(--muted);font-size:12px;margin:10px 0 0}
h2{font-size:15px;margin:22px 0 10px;color:var(--muted);text-transform:uppercase;letter-spacing:.6px}
h2 small{font-weight:400;opacity:.7}
.grid{display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(160px,1fr))}
.g-wide{grid-template-columns:repeat(auto-fill,minmax(260px,1fr))}
.card{border:0;padding:0;background:var(--panel);border-radius:12px;overflow:hidden;text-align:left;color:var(--text);
cursor:pointer}.card img{width:100%;display:block;background:#0a1120}
.card span{display:block;padding:7px 9px 9px;font-size:13px;font-weight:600}
.cap{background:var(--panel);border-radius:12px;padding:12px;margin-top:22px;white-space:pre-wrap;font-size:14px}
.btn{border:0;border-radius:10px;padding:10px 14px;font-weight:700;font-size:14px;background:var(--panel2);
color:var(--text);text-decoration:none;display:inline-block}.btn.pri{background:var(--accent);color:#08213a}
#v{position:fixed;inset:0;z-index:20;background:rgba(5,9,18,.96);display:none;flex-direction:column}
#v.on{display:flex}#v .top{display:flex;justify-content:space-between;align-items:center;padding:12px 14px;
padding-top:max(12px,env(safe-area-inset-top))}#v .nm{font-weight:700;font-size:14px;overflow:hidden;
text-overflow:ellipsis;white-space:nowrap}#v .img{flex:1;display:flex;align-items:center;justify-content:center;
padding:8px;min-height:0}#v img{max-width:100%;max-height:100%;border-radius:8px}
#v .st{text-align:center;color:var(--accent);font-weight:600;font-size:14px;min-height:20px;padding:0 14px}
#v .bar{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;padding:12px 14px;padding-bottom:max(14px,env(safe-area-inset-bottom))}
</style></head><body>
<header><h1>Weather Graphics</h1><div class="sub"><span>Updated {{STAMP}}</span>{{RUN}}<a class="run" id="tk" href="#" style="font-weight:400;font-size:12px"></a></div>
<div class="tabs">{{TABS}}</div></header>
<main>{{BODY}}<h2>Caption</h2><div class="cap" id="cap">{{CAPTION}}</div>
<p><button class="btn" id="copycap">Copy caption</button></p></main>
<div id="v"><div class="top"><span class="nm" id="vn"></span><button class="btn" id="vx">Close</button></div>
<div class="img"><img id="vi" alt=""></div>
<div class="st" id="vst"></div>
<div class="bar"><button class="btn pri" id="vr">Render now</button><button class="btn" id="vs">Share</button><a class="btn" id="vd" download>Download</a>
<a class="btn" id="vo" target="_blank" rel="noopener">Open</a></div></div>
<script>
const $=s=>document.querySelector(s);
document.querySelectorAll('.tb').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('.tb,.tab').forEach(x=>x.classList.remove('on'));
  b.classList.add('on');$('#t-'+b.dataset.t).classList.add('on');
  try{localStorage.setItem('tab',b.dataset.t)}catch(e){}});
try{const t=localStorage.getItem('tab');const b=t&&document.querySelector('.tb[data-t="'+t+'"]');if(b)b.click()}catch(e){}
let cur=null;
document.querySelectorAll('.card').forEach(c=>c.onclick=()=>{
  cur=c;const u=c.dataset.full+'?v='+Date.now();$('#vi').src=u;$('#vd').href=c.dataset.full;
  $('#vd').setAttribute('download',c.dataset.name);$('#vo').href=c.dataset.full;
  $('#vn').textContent=c.querySelector('span').textContent;$('#v').classList.add('on');});
$('#vx').onclick=()=>{$('#v').classList.remove('on');$('#vi').src='';};
$('#vs').onclick=async()=>{
  if(!cur)return;
  try{const r=await fetch(cur.dataset.full,{cache:'no-store'});const b=await r.blob();
    const f=new File([b],cur.dataset.name,{type:'image/png'});
    if(navigator.canShare&&navigator.canShare({files:[f]})){await navigator.share({files:[f]});return;}
  }catch(e){if(e.name==='AbortError')return;}
  window.open(cur.dataset.full,'_blank');};
$('#copycap').onclick=async()=>{try{await navigator.clipboard.writeText($('#cap').textContent);
  $('#copycap').textContent='Copied!';setTimeout(()=>$('#copycap').textContent='Copy caption',1500)}catch(e){}};

const REPO="{{REPO}}",WF="weather-graphics.yml";
const tok=()=>{try{return localStorage.getItem("gh_token")||""}catch(e){return ""}};
const say=m=>{$("#vst").textContent=m};
const tkLabel=()=>{$("#tk").textContent=REPO?(tok()?"Forget token":"Set up Render now"):""};
tkLabel();
$("#tk").onclick=e=>{e.preventDefault();if(tok()){try{localStorage.removeItem("gh_token")}catch(x){}}else askTok();tkLabel()};
function askTok(){
  const t=prompt("Render now needs a GitHub token (made once, kept only in this browser).\\n\\nGitHub > Settings > Developer settings > Fine-grained tokens > Generate:\\n- Repository access: only "+REPO+"\\n- Permissions: Actions = Read and write\\n\\nPaste it here:");
  if(t&&t.trim()){try{localStorage.setItem("gh_token",t.trim())}catch(e){}tkLabel();return t.trim()}return ""}
const gh=(path,opt={})=>fetch("https://api.github.com/repos/"+REPO+path,Object.assign({headers:{Authorization:"Bearer "+tok(),Accept:"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}},opt));
let busy=false;
$("#vr").onclick=async()=>{
  if(!cur||busy)return;const key=cur.dataset.key;
  if(!REPO){say("Render now only works on the live GitHub page.");return}
  if(!key){say("No run key for this graphic yet. Use Run now at the top.");return}
  if(!tok()&&!askTok())return;
  busy=true;$("#vr").disabled=true;say("Starting "+cur.querySelector("span").textContent+"...");
  const t0=Date.now()-15000;
  try{
    const r=await gh("/actions/workflows/"+WF+"/dispatches",{method:"POST",body:JSON.stringify({ref:"main",inputs:{only:key,sample:"false"}})});
    if(r.status!==204){
      if([401,403,404].includes(r.status)){try{localStorage.removeItem("gh_token")}catch(e){}tkLabel();say("GitHub refused the token ("+r.status+"). Tap Render now to enter a new one.")}
      else say("GitHub said "+r.status+". Try again.");
      busy=false;$("#vr").disabled=false;return}
    say("Queued. Rendering takes about 3 minutes.");
    for(let i=0;i<60;i++){
      await new Promise(f=>setTimeout(f,10000));
      const j=await (await gh("/actions/workflows/"+WF+"/runs?event=workflow_dispatch&per_page=5")).json();
      const run=(j.workflow_runs||[]).find(x=>new Date(x.created_at).getTime()>=t0);
      if(!run){say("Waiting for GitHub to start it...");continue}
      if(run.status!=="completed"){say(run.status==="queued"?"Queued behind another run...":"Rendering and publishing...");continue}
      if(run.conclusion!=="success"){say("The run ended with: "+run.conclusion+". Check the Actions page.");break}
      say("Done. Loading the new graphic...");
      await new Promise(f=>setTimeout(f,15000));
      const u=cur.dataset.full+"?v="+Date.now();$("#vi").src=u;
      const th=cur.querySelector("img");th.src=th.src.split("?")[0]+"?v="+Date.now();
      say("Updated "+new Date().toLocaleTimeString([],{hour:"numeric",minute:"2-digit"})+". If it looks the same, reload in a minute.");break}
  }catch(e){say("Couldn't reach GitHub. Check your connection.")}
  busy=false;$("#vr").disabled=false};
</script></body></html>
"""

if __name__ == "__main__":
    a = sys.argv[1:]
    build(a[0] if a else "output/latest_rickywx", a[1] if len(a) > 1 else "_site", os.environ.get("GITHUB_REPOSITORY"))
