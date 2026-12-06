"""Render the static dashboard: one HTML file with the analysis tables embedded as JSON (spec §8)."""

import hashlib
import json
import math
import shutil
from importlib import resources
from pathlib import Path

import pandas as pd

PLACEHOLDER = "/*__DATA__*/null"
STALE_SUFFIXES = {".js", ".css", ".png", ".svg", ".webmanifest", ".txt", ".json", ".map"}  # static asset kinds
RESEARCH_TABLE = "Research_Journal"
RESEARCH_PIN = "2014"
LAZY_TABLE = "Pregame_Snapshots"
# The browser reads Picks only for the filtered pick/expert counts and the optional
# expert comments. The full records remain in the database and analysis tables.
PICK_COUNT_FIELDS = frozenset({"league", "market", "expert_id"})
PICK_COMMENT_FIELDS = frozenset({"game_id", "expert_note", "created_at", "start_time", "expert_name", "play_text"})


def _plain(v):
    if v is None:
        return None
    if hasattr(v, "item"):  # numpy scalar
        v = v.item()
    if isinstance(v, float) and math.isnan(v):
        return None
    if v is pd.NA or v is pd.NaT:
        return None
    return v


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: _plain(v) for k, v in row.items()} for row in df.astype(object).to_dict("records")]


def _site_records(name: str, df: pd.DataFrame) -> list[dict]:
    if name != "Picks":
        return _records(df)
    used = PICK_COUNT_FIELDS | PICK_COMMENT_FIELDS
    rows = _records(df[[column for column in df.columns if column in used]])
    # Empty notes cannot produce a comment. Avoid repeating game/comment fields
    # for those rows, while retaining each record for accurate counts and filters.
    return [row if row.get("expert_note") not in (None, "") else
            {key: value for key, value in row.items() if key in PICK_COUNT_FIELDS} for row in rows]


def site_version(template: str, static_files: list[tuple[str, bytes]]) -> str:
    """Cache-busting version of the published page: changes whenever the page template or a static file changes.
    An open dashboard compares it with the published page and reloads itself when a new design is out."""
    digest = hashlib.sha1(template.encode("utf-8"))
    for name, content in sorted(static_files):
        digest.update(name.encode() + content)
    return digest.hexdigest()[:10]


def _research_worker(records: list[dict], version: str, versioned_assets: list[str]) -> str:
    """Pages advanced-mode worker: private journal data never enters the public index payload.

    The four-digit owner PIN is intentionally a lightweight shared gate, not an account system. A small
    per-isolate failure limit slows casual guessing; Cloudflare Access would be the upgrade for strong auth.
    """
    data = json.dumps({"rows": records}, ensure_ascii=False, allow_nan=False, separators=(",", ":")) \
        .replace("</", "<\\/")
    pin = json.dumps(RESEARCH_PIN)
    asset_version = json.dumps(version)
    cacheable_assets = json.dumps(["/" + name for name in versioned_assets])
    return f'''const RESEARCH={data};
const PIN={pin};
const ASSET_VERSION={asset_version};
const VERSIONED_ASSETS=new Set({cacheable_assets});
const ATTEMPTS=new Map();
const JSON_HEADERS={{"content-type":"application/json; charset=utf-8","cache-control":"no-store, private", "x-robots-tag":"noindex, nofollow, noarchive"}};
function reply(body,status=200){{return new Response(JSON.stringify(body),{{status,headers:JSON_HEADERS}})}}
function same(a,b){{a=String(a||"");b=String(b||"");let diff=a.length^b.length;for(let i=0;i<Math.max(a.length,b.length);i++)diff|=(a.charCodeAt(i)||0)^(b.charCodeAt(i)||0);return diff===0}}
export default {{async fetch(request,env){{
  const url=new URL(request.url);
  if(url.pathname==="/api/research"){{
    if(request.method!=="POST")return reply({{error:"not_found"}},404);
    const ip=request.headers.get("CF-Connecting-IP")||"unknown", now=Date.now(), prior=ATTEMPTS.get(ip)||{{count:0,until:0}};
    if(prior.until>now)return reply({{error:"locked"}},429);
    let body;try{{body=await request.json()}}catch{{return reply({{error:"invalid"}},400)}}
    if(!same(body&&body.pin,PIN)){{const count=prior.count+1;ATTEMPTS.set(ip,count>=5?{{count:0,until:now+15*60*1000}}:{{count,until:0}});return reply({{error:"denied"}},401)}}
    ATTEMPTS.delete(ip);return reply(RESEARCH);
  }}
  const response=await env.ASSETS.fetch(request);
  // Only cache actual, correctly-versioned CSS/JS. The HTML, API, data and
  // unversioned/old assets must stay fresh after the phone publishes a build.
  if((request.method==="GET"||request.method==="HEAD") && url.searchParams.get("v")===ASSET_VERSION &&
     VERSIONED_ASSETS.has(url.pathname) && response.status===200){{
    const type=response.headers.get("content-type")||"";
    if((url.pathname.endsWith(".css")&&type.includes("text/css"))||
       (url.pathname.endsWith(".js")&&/(?:application|text)[/](?:x-)?javascript/i.test(type))){{
      const cached=new Response(response.body,response);
      cached.headers.set("cache-control","public, max-age=31536000, immutable");
      return cached;
    }}
  }}
  return response;
}}}};
'''


def build_site(tables: dict[str, pd.DataFrame], status: list[dict], out_dir: Path, xlsx: Path | None,
               generated_at: str, meta: dict | None = None) -> Path:
    research = _records(tables.get(RESEARCH_TABLE, pd.DataFrame()))
    payload = {
        "generated_at": generated_at,
        "meta": {k: _plain(v) for k, v in (meta or {}).items()},
        "league_status": [{k: _plain(v) for k, v in s.items()} for s in status],
        "tables": {name: _site_records(name, df) for name, df in tables.items() if name not in (RESEARCH_TABLE, LAZY_TABLE)},
    }
    chunk = None
    if LAZY_TABLE in tables:
        chunk = json.dumps(_records(tables[LAZY_TABLE]), ensure_ascii=False, allow_nan=False,
                           separators=(",", ":")).encode("utf-8")
        chunk_name = "pregame-snapshots-" + hashlib.sha256(chunk).hexdigest()[:20] + ".json"
        payload["table_files"] = {LAZY_TABLE: chunk_name}
    # The build timestamp alone does not represent a change in any dashboard data.
    content = {key: value for key, value in payload.items() if key != "generated_at"}
    content_json = json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)
    payload["data_version"] = hashlib.sha256(content_json.encode("utf-8")).hexdigest()
    data = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("</", "<\\/")
    template = resources.files("actions_tracker").joinpath("templates/index.html").read_text("utf-8")
    if template.count(PLACEHOLDER) != 1:
        raise RuntimeError("dashboard template must contain the data placeholder exactly once")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "index.html"
    static = resources.files("actions_tracker").joinpath("templates/static")
    files = [(f.name, f.read_bytes()) for f in static.iterdir() if f.is_file()] if static.is_dir() else []
    version = site_version(template, files)
    html = template.replace(PLACEHOLDER, data).replace("__STATIC_V__", version)
    out.write_text(html, encoding="utf-8")
    static = resources.files("actions_tracker").joinpath("templates/static")
    if static.is_dir():  # home-screen icons and the web app manifest (iPhone "Add to Home Screen")
        for f in static.iterdir():
            if f.is_file():
                (out_dir / f.name).write_bytes(f.read_bytes())
    # the same site/ folder is rebuilt and published again and again: drop asset files removed from the code
    current = {name for name, _ in files}
    if chunk is not None:
        current.add(chunk_name)
        (out_dir / chunk_name).write_bytes(chunk)
    for old in out_dir.iterdir():
        if old.is_file() and old.suffix.lower() in STALE_SUFFIXES and old.name not in current:
            old.unlink()
    # Write after cleanup; these are generated from the public payload only.
    (out_dir / "snapshot-data.json").write_text(data, encoding="utf-8")
    (out_dir / "data-version.json").write_text(json.dumps({"site_version": version,
        "data_version": payload["data_version"], "generated_at": generated_at}, separators=(",", ":")), encoding="utf-8")
    # Write after stale-asset cleanup: this generated Worker is not part of the packaged static directory.
    versioned_assets = [name for name, _ in files if name.endswith((".js", ".css"))]
    (out_dir / "_worker.js").write_text(_research_worker(research, version, versioned_assets), encoding="utf-8")
    if xlsx is not None and Path(xlsx).exists():
        shutil.copyfile(xlsx, out_dir / "actions_report.xlsx")
    return out
