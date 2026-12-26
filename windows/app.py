"""
Calibre Library Cleaner — web edition
Flask UI over core.Engine. Runs in Docker on the NAS.

Environment:
  SOURCE_DIR   default /source   (mount READ-ONLY)
  DEST_DIR     default /staged
  DATA_DIR     default /data     (decisions DB lives here)
  ONLINE_LOOKUP  "1" to enable Google Books lookups (default off)
  PORT         default 8720
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from flask import Flask, jsonify, render_template_string, request, send_from_directory

from core import Engine, __version__

SOURCE = Path(os.environ.get("SOURCE_DIR", "/source"))
DEST = Path(os.environ.get("DEST_DIR", "/staged"))
DATA = Path(os.environ.get("DATA_DIR", "/data"))
ONLINE = os.environ.get("ONLINE_LOOKUP", "0") == "1"
PORT = int(os.environ.get("PORT", "8720"))

app = Flask(__name__)
try:
    engine = Engine(SOURCE, DEST, DATA, online=ONLINE)
except OSError:
    # Defaults like /data do not exist off-Docker (e.g. the Windows
    # launcher or CI). configure() builds the real engine before serving.
    engine = None
_worker: threading.Thread | None = None


def configure(source, dest, data, online: bool = False) -> None:
    """Point the running app at different folders (used by the Windows
    launcher). Refuses while a scan/apply is running."""
    global SOURCE, DEST, DATA, ONLINE, engine
    if _busy():
        raise RuntimeError("A run is in progress; stop it first.")
    try:
        engine.db.conn.close()  # engine may be None
    except Exception:
        pass
    SOURCE, DEST, DATA = Path(source), Path(dest), Path(data)
    ONLINE = bool(online)
    engine = Engine(SOURCE, DEST, DATA, online=ONLINE)


def _busy() -> bool:
    return _worker is not None and _worker.is_alive()


# Frozen (PyInstaller) builds unpack bundled files under sys._MEIPASS.
ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets"


@app.get("/favicon.ico")
def favicon():
    return send_from_directory(ASSETS, "icon.ico", mimetype="image/x-icon")


@app.get("/assets/<path:name>")
def asset(name):
    return send_from_directory(ASSETS, name)


@app.get("/")
def index():
    return render_template_string(PAGE, version=__version__)


@app.get("/api/state")
def api_state():
    st = dict(engine.state)
    st["busy"] = _busy()
    st["source"] = str(SOURCE)
    st["dest"] = str(DEST)
    st["online"] = ONLINE
    return jsonify(st)


@app.post("/api/scan")
def api_scan():
    global _worker
    if _busy():
        return jsonify({"error": "A run is already in progress."}), 409
    _worker = threading.Thread(target=engine.scan, daemon=True)
    _worker.start()
    return jsonify({"ok": True})


@app.post("/api/apply")
def api_apply():
    global _worker
    if _busy():
        return jsonify({"error": "A run is already in progress."}), 409
    _worker = threading.Thread(target=engine.apply, daemon=True)
    _worker.start()
    return jsonify({"ok": True})


@app.post("/api/stop")
def api_stop():
    engine.request_stop()
    return jsonify({"ok": True})


@app.get("/api/items")
def api_items():
    return jsonify(engine.items(
        band=request.args.get("band", ""),
        query=request.args.get("q", ""),
        page=int(request.args.get("page", 1)),
        per_page=int(request.args.get("per_page", 100))))


@app.post("/api/item/<pid>")
def api_item(pid):
    out = engine.update_item(pid, request.get_json(force=True) or {})
    if out is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(out)


@app.post("/api/item/<pid>/approve")
def api_approve(pid):
    body = request.get_json(force=True) or {}
    out = engine.set_approved(pid, bool(body.get("approved", True)))
    if out is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(out)


@app.post("/api/item/<pid>/exclude")
def api_exclude(pid):
    out = engine.exclude(pid)
    if out is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(out)


@app.get("/api/authors/suggestions")
def api_author_suggestions():
    return jsonify({"groups": engine.author_suggestions()})


@app.post("/api/authors/merge")
def api_author_merge():
    body = request.get_json(force=True) or {}
    canonical = body.get("canonical", "").strip()
    variants = [v for v in body.get("variants", []) if v.strip()]
    if not canonical or not variants:
        return jsonify({"error": "canonical and variants required"}), 400
    engine.merge_authors(canonical, variants)
    return jsonify({"ok": True})


@app.post("/api/authors/reject")
def api_author_reject():
    body = request.get_json(force=True) or {}
    a, b = body.get("a", ""), body.get("b", "")
    if not a or not b:
        return jsonify({"error": "a and b required"}), 400
    engine.db.reject_pair(a, b)
    return jsonify({"ok": True})


@app.get("/api/journal")
def api_journal():
    return jsonify({"entries": engine.db.journal_tail(300)})


# --------------------------------------------------------------------------
# Single-file UI
# --------------------------------------------------------------------------

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Calibre Library Cleaner</title>
<link rel="icon" type="image/svg+xml" href="/assets/icon-small.svg">
<link rel="alternate icon" href="/favicon.ico">
<style>
:root{
  --ink:#22303c; --ink-soft:#5b6b78; --paper:#f2f4f6; --card:#ffffff;
  --line:#d5dce2; --accent:#2e6f6c; --accent-ink:#ffffff;
  --ok:#2e6f6c; --warn:#a8652c; --bad:#a2403c; --mute:#8b98a4;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);
  font:15px/1.5 system-ui,Segoe UI,Roboto,Helvetica,Arial,sans-serif}
header{display:flex;align-items:baseline;gap:16px;padding:18px 24px 10px}
.mark{height:34px;width:34px;vertical-align:-9px;margin-right:10px}
header h1{margin:0;font-size:20px;letter-spacing:.3px}
header .sub{color:var(--ink-soft);font-size:13px}
.toolbar{display:flex;gap:10px;align-items:center;padding:0 24px 14px;
  flex-wrap:wrap}
button{border:1px solid var(--line);background:var(--card);color:var(--ink);
  padding:8px 14px;border-radius:6px;cursor:pointer;font:inherit}
button.primary{background:var(--accent);border-color:var(--accent);
  color:var(--accent-ink)}
button:disabled{opacity:.45;cursor:not-allowed}
button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
#status{font-family:var(--mono);font-size:12.5px;color:var(--ink-soft)}
.progress{height:6px;background:var(--line);border-radius:3px;
  overflow:hidden;flex:1;min-width:160px;max-width:340px}
.progress i{display:block;height:100%;background:var(--accent);width:0%}
nav.tabs{display:flex;gap:2px;padding:0 24px;border-bottom:1px solid var(--line)}
nav.tabs button{border:1px solid var(--line);border-bottom:none;
  border-radius:8px 8px 0 0;background:#e7ebee;color:var(--ink-soft)}
nav.tabs button.active{background:var(--card);color:var(--ink);
  font-weight:600}
nav.tabs .n{font-family:var(--mono);font-size:12px;margin-left:6px;
  color:var(--mute)}
main{padding:16px 24px 60px}
.search{margin:0 0 12px;display:flex;gap:8px}
.search input{flex:1;max-width:420px;padding:8px 10px;border:1px solid
  var(--line);border-radius:6px;font:inherit;background:var(--card)}
table{width:100%;border-collapse:collapse;background:var(--card);
  border:1px solid var(--line);border-radius:8px;overflow:hidden}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;
  vertical-align:top}
th{font-size:12px;text-transform:uppercase;letter-spacing:.6px;
  color:var(--ink-soft);background:#eef1f3}
td .dest{font-family:var(--mono);font-size:12px;color:var(--ink-soft)}
td .note{font-size:12px;color:var(--warn)}
.stamp{display:inline-block;font-family:var(--mono);font-size:11px;
  padding:2px 7px;border-radius:3px;border:1.5px solid;transform:rotate(-1deg)}
.stamp.verified{color:var(--ok);border-color:var(--ok)}
.stamp.review{color:var(--warn);border-color:var(--warn)}
.stamp.quarantine,.stamp.duplicate{color:var(--bad);border-color:var(--bad)}
.stamp.done{color:var(--mute);border-color:var(--mute)}
td[contenteditable]{outline:none;border-bottom:1px dashed transparent}
td[contenteditable]:hover{border-bottom-color:var(--accent)}
td[contenteditable]:focus{background:#eef7f6;border-bottom-color:var(--accent)}
.rowbtns button{padding:3px 9px;font-size:12px}
.pager{display:flex;gap:10px;align-items:center;margin-top:12px;
  font-family:var(--mono);font-size:13px}
.group{background:var(--card);border:1px solid var(--line);border-radius:8px;
  padding:12px 14px;margin-bottom:12px}
.group .canon{font-weight:600}
.group input{font:inherit;padding:5px 8px;border:1px solid var(--line);
  border-radius:5px;min-width:260px}
.group ul{margin:8px 0;padding-left:20px;color:var(--ink-soft)}
.journal{font-family:var(--mono);font-size:12px;background:var(--card);
  border:1px solid var(--line);border-radius:8px;padding:10px 12px;
  max-height:480px;overflow:auto;white-space:pre-wrap}
.empty{color:var(--mute);padding:30px;text-align:center}
@media (max-width:720px){
  th:nth-child(5),td:nth-child(5){display:none}
  header,.toolbar,nav.tabs,main{padding-left:12px;padding-right:12px}
}
</style>
</head>
<body>
<header>
  <h1><img class="mark" src="/assets/icon.svg" alt="">Calibre Library <span style="color:var(--accent)">Cleaner</span>
    <span class="sub" style="font-size:0.5em;">v{{ version }}</span></h1>
  <span class="sub" id="paths"></span>
</header>

<div class="toolbar">
  <button class="primary" id="btnScan">Scan source</button>
  <button id="btnApply">Stage approved books</button>
  <button id="btnStop">Stop</button>
  <div class="progress" aria-hidden="true"><i id="bar"></i></div>
  <span id="status">idle</span>
</div>

<nav class="tabs" id="tabs"></nav>

<main>
  <div id="view"></div>
</main>

<script>
const BANDS=[
 ["verified","Verified"],["review","Needs review"],
 ["duplicate","Duplicates"],["quarantine","Quarantine"],
 ["authors","Author merges"],["journal","Journal"]];
let tab="verified", page=1, q="", counts={}, busy=false;

const $=s=>document.querySelector(s);
const esc=s=>(s??"").toString().replace(/[&<>"]/g,
  c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

function drawTabs(){
  $("#tabs").innerHTML=BANDS.map(([id,label])=>{
    const n=counts[id]!=null?`<span class="n">${counts[id]}</span>`:"";
    return `<button class="${tab===id?'active':''}"
      onclick="setTab('${id}')">${label}${n}</button>`;}).join("");
}
function setTab(t){tab=t;page=1;q="";loadView();}

async function poll(){
  const st=await (await fetch("/api/state")).json();
  busy=st.busy;
  $("#paths").textContent=`${st.source} → ${st.dest}`+
    (st.online?"  ·  online lookup on":"");
  $("#status").textContent=st.phase+(st.message?" — "+st.message:"");
  const pct=st.total?Math.round(100*st.progress/st.total):0;
  $("#bar").style.width=pct+"%";
  $("#btnScan").disabled=busy; $("#btnApply").disabled=busy;
  $("#btnStop").disabled=!busy;
  if(st.counts){counts=st.counts;drawTabs();}
  if(!busy && window._wasBusy){loadView();}
  window._wasBusy=busy;
}
setInterval(poll,1200); poll(); drawTabs();

$("#btnScan").onclick=async()=>{await fetch("/api/scan",{method:"POST"});};
$("#btnApply").onclick=async()=>{
  if(confirm("Copy all Verified + approved Review books into the staged "+
    "tree, write OPF sidecars, and quarantine flagged files?"))
    await fetch("/api/apply",{method:"POST"});};
$("#btnStop").onclick=async()=>{await fetch("/api/stop",{method:"POST"});};

async function loadView(){
  if(tab==="authors")return loadAuthors();
  if(tab==="journal")return loadJournal();
  const r=await (await fetch(`/api/items?band=${tab}&q=${encodeURIComponent(q)}&page=${page}`)).json();
  const rows=r.items.map(it=>{
    const btns = tab==="review"
      ? `<button onclick="approve('${it.id}',${!it.approved})">
           ${it.approved?"Unapprove":"Approve"}</button>
         <button onclick="excl('${it.id}')">Exclude</button>`
      : (tab==="verified"
      ? `<button onclick="excl('${it.id}')">Exclude</button>`:"");
    return `<tr data-id="${it.id}">
      <td><span class="stamp ${it.band}">${it.band}</span>
        ${it.approved?'<span class="stamp verified">approved</span>':''}</td>
      <td contenteditable data-f="authors"
          onblur="save(this)">${esc((it.authors||[]).join(" & "))}</td>
      <td contenteditable data-f="title"
          onblur="save(this)">${esc(it.title)}</td>
      <td contenteditable data-f="series" onblur="save(this)">
          ${esc(it.series)}${it.series_index?` #${esc(it.series_index)}`:""}</td>
      <td>${(it.files||[]).map(f=>f.ext).join(" ")}
          ${it.dupes&&it.dupes.length?`<span class="note">+${it.dupes.length} dup</span>`:""}</td>
      <td><div class="dest">${esc(it.dest)}</div>
          ${it.note?`<div class="note">${esc(it.note)}</div>`:""}</td>
      <td class="rowbtns">${btns}</td></tr>`;}).join("");
  $("#view").innerHTML=`
    <div class="search"><input id="q" placeholder="Filter author / title / series"
      value="${esc(q)}"><button onclick="doSearch()">Filter</button></div>
    ${r.total?`<table><thead><tr><th>Status</th><th>Author(s)</th>
      <th>Title</th><th>Series</th><th>Fmts</th><th>Destination</th><th></th>
      </tr></thead><tbody>${rows}</tbody></table>
      <div class="pager">
        <button ${page<=1?"disabled":""} onclick="page--;loadView()">‹ Prev</button>
        <span>page ${r.page} · ${r.total} books</span>
        <button ${page*r.per_page>=r.total?"disabled":""}
          onclick="page++;loadView()">Next ›</button></div>`
      :`<div class="empty">Nothing here. Run a scan, or enjoy the silence.</div>`}`;
  const qi=$("#q"); if(qi){qi.addEventListener("keydown",e=>{
    if(e.key==="Enter")doSearch();});}
}
function doSearch(){q=$("#q").value;page=1;loadView();}

async function save(td){
  const tr=td.closest("tr"), f=td.dataset.f;
  let v=td.textContent.trim();
  if(f==="series"){const m=v.match(/^(.*?)(?:\s*#\s*([\d.]+))?$/);
    await post(`/api/item/${tr.dataset.id}`,
      {series:m[1].trim(),series_index:m[2]||""});}
  else await post(`/api/item/${tr.dataset.id}`,{[f]:v});
  loadView();
}
async function approve(id,val){
  await post(`/api/item/${id}/approve`,{approved:val});loadView();}
async function excl(id){
  await post(`/api/item/${id}/exclude`,{});loadView();}
async function post(url,body){
  return fetch(url,{method:"POST",
    headers:{"Content-Type":"application/json"},
    body:JSON.stringify(body)});}

async function loadAuthors(){
  const r=await (await fetch("/api/authors/suggestions")).json();
  if(!r.groups.length){
    $("#view").innerHTML=`<div class="empty">No author-variant groups
      suggested. Scan first, or everything already matches.</div>`;return;}
  $("#view").innerHTML=r.groups.map((g,i)=>`
    <div class="group" data-i="${i}">
      <div>Merge into:
        <input value="${esc(g.canonical)}" id="canon${i}"></div>
      <ul>${g.variants.map(v=>
        `<li>${esc(v.name)} <span style="color:var(--mute)">
          (${v.count} book${v.count>1?"s":""})</span></li>`).join("")}</ul>
      <button class="primary" onclick="mergeGroup(${i})">Merge group</button>
      <button onclick="rejectGroup(${i})">Not the same author</button>
    </div>`).join("");
  window._groups=r.groups;
}
async function mergeGroup(i){
  const g=window._groups[i];
  await post("/api/authors/merge",{canonical:$("#canon"+i).value,
    variants:g.variants.map(v=>v.name)});
  loadAuthors();
}
async function rejectGroup(i){
  const g=window._groups[i];
  for(let j=1;j<g.variants.length;j++)
    await post("/api/authors/reject",
      {a:g.variants[0].name,b:g.variants[j].name});
  loadAuthors();
}

async function loadJournal(){
  const r=await (await fetch("/api/journal")).json();
  $("#view").innerHTML=`<div class="journal">${r.entries.map(e=>{
    const t=new Date(e.ts*1000).toLocaleString();
    return esc(`${t}  ${e.action.padEnd(14)} ${e.src}`+
      (e.dest?`  →  ${e.dest}`:"")+(e.detail?`   [${e.detail}]`:""));
  }).join("\n")||"Journal is empty."}</div>`;
}

loadView();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    print(f"Calibre Library Cleaner v{__version__} starting...  (data folder: {DATA})")
    print(f"Source mount {SOURCE}: {'OK' if SOURCE.exists() else 'MISSING'}")
    print(f"Destination mount {DEST}: {'OK' if DEST.exists() else 'MISSING'}")
    HOST = os.environ.get("HOST", "0.0.0.0")
    try:                                   # production server if installed
        from waitress import serve
        serve(app, host=HOST, port=PORT, threads=8)
    except ImportError:
        app.run(host=HOST, port=PORT)
