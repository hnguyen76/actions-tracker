"""Render the static dashboard: one HTML file with the analysis tables embedded as JSON (spec §8)."""

import base64
import gzip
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
SPLIT_TIMELINE = "Split_Timeline"
LIVE_ANALYSIS = "Live_Analysis"
# The page reads Picks only to count picks/experts for the league and market filters (KPI tiles) and to list expert
# comments (expertCommentsCell). The full records stay in the database and the Excel report; sending only these
# fields drops ~1,9 MB that every visit had to parse.
PICK_COUNT_FIELDS = ("league", "market", "expert_id")
PICK_COMMENT_FIELDS = ("game_id", "market", "expert_note", "created_at", "start_time", "expert_name", "play_text")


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
    keep = list(dict.fromkeys(c for c in PICK_COUNT_FIELDS + PICK_COMMENT_FIELDS if c in df.columns))
    rows = _records(df[keep])
    # a pick without a comment only counts: keep its count fields, not its game and comment fields
    return [row if str(row.get("expert_note") or "").strip() else {k: row[k] for k in PICK_COUNT_FIELDS if k in row}
            for row in rows]


def site_version(template: str, static_files: list[tuple[str, bytes]]) -> str:
    """Cache-busting version of the published page: changes whenever the page template or a static file changes.
    An open dashboard compares it with the published page and reloads itself when a new design is out."""
    digest = hashlib.sha1(template.encode("utf-8"))
    for name, content in sorted(static_files):
        digest.update(name.encode() + content)
    return digest.hexdigest()[:10]


def _research_worker(records: list[dict]) -> str:
    """Pages advanced-mode worker: private journal data never enters the public index payload.

    The four-digit owner PIN is intentionally a lightweight shared gate, not an account system. A small
    per-isolate failure limit slows casual guessing; Cloudflare Access would be the upgrade for strong auth.
    """
    split_kinds = {"draftkings", "fliff", "yahoo", "public_split", "prediction", "split_result"}
    has_splits = any(row.get("kind") in split_kinds for row in records)
    if has_splits:
        # The union with ordinary journal entries adds unrelated fields to each snapshot.
        # Missing optional fields have the same meaning as null for the Research renderer.
        records = [
            {k: v for k, v in row.items() if v is not None} if row.get("kind") in split_kinds else row
            for row in records
        ]
    data = json.dumps({"rows": records}, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if has_splits:
        # Keep the history inside the Worker. Only an authorized read expands it, via a
        # stream of already-serialized JSON rather than creating one JS object per row.
        packed = base64.b64encode(gzip.compress(data.encode("utf-8"), compresslevel=3, mtime=0)).decode("ascii")
        research_response = f'''const RESEARCH_GZIP="{packed}";
function researchReply(){{
  const binary=atob(RESEARCH_GZIP), bytes=new Uint8Array(binary.length);
  for(let i=0;i<bytes.length;i++)bytes[i]=binary.charCodeAt(i);
  const body=new Response(bytes).body.pipeThrough(new DecompressionStream("gzip"));
  return new Response(body,{{headers:JSON_HEADERS}});
}}'''
    else:
        data = data.replace("</", "<\\/")
        research_response = f'const RESEARCH={data};\nfunction researchReply(){{return reply(RESEARCH)}}'
    pin = json.dumps(RESEARCH_PIN)
    return f'''{research_response}
const PIN={pin};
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
    ATTEMPTS.delete(ip);return researchReply();
  }}
  return env.ASSETS.fetch(request);
}}}};
'''


def build_site(tables: dict[str, pd.DataFrame], status: list[dict], out_dir: Path, xlsx: Path | None,
               generated_at: str, meta: dict | None = None) -> Path:
    research = _records(tables.get(RESEARCH_TABLE, pd.DataFrame()))
    payload = {
        "generated_at": generated_at,
        "meta": {k: _plain(v) for k, v in (meta or {}).items()},
        "league_status": [{k: _plain(v) for k, v in s.items()} for s in status],
        "tables": {name: _site_records(name, df) for name, df in tables.items()
                   if name not in (RESEARCH_TABLE, LAZY_TABLE, SPLIT_TIMELINE, LIVE_ANALYSIS)},
    }
    chunks = {}
    def add_chunk(prefix, records):
        chunk = json.dumps(records, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        filename = f"{prefix}-{hashlib.sha256(chunk).hexdigest()[:20]}.json"
        chunks[filename] = chunk
        return filename

    if LAZY_TABLE in tables:
        payload["table_files"] = {LAZY_TABLE: add_chunk("pregame-snapshots", _records(tables[LAZY_TABLE]))}
    timeline = _records(tables.get(SPLIT_TIMELINE, pd.DataFrame()))
    if timeline:
        payload.setdefault("table_files", {})[SPLIT_TIMELINE] = {
            str(row["game_id"]): add_chunk("split-timeline", row["markets"]) for row in timeline
        }
    if LIVE_ANALYSIS in tables:
        rows = _records(tables[LIVE_ANALYSIS])
        stamp = pd.to_datetime(generated_at, utc=True, errors="coerce")
        cutoff = (stamp - pd.Timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S") if pd.notna(stamp) else ""
        payload["tables"][LIVE_ANALYSIS] = [row for row in rows if row["entries"][-1]["at"] >= cutoff]
        old = [row for row in rows if row["entries"][-1]["at"] < cutoff]
        if old:
            payload.setdefault("table_files", {})[LIVE_ANALYSIS] = {
                str(row["game_id"]): add_chunk("live-analysis", row["entries"]) for row in old
            }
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
    for chunk_name, chunk in chunks.items():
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
    (out_dir / "_worker.js").write_text(_research_worker(research), encoding="utf-8")
    if xlsx is not None and Path(xlsx).exists():
        shutil.copyfile(xlsx, out_dir / "actions_report.xlsx")
    return out
