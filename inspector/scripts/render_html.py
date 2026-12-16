"""Compiles validated facts, map, file blurbs, and Build Log into one offline HTML."""
from __future__ import annotations

import json

from render_log import _drawer_html
from render_svg import CAT_COLORS, build_map_svg, build_risk_svg, esc

CSS = """
:root{--bg:#f8fafc;--ink:#0f172a;--muted:#475569;--line:#e2e8f0;--card:#fff;--inset:#f1f5f9;--red:#dc2626;--blue:#2563eb;--amber:#b45309;--green:#15803d}
*{box-sizing:border-box} body{margin:0;font:15px/1.55 system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:1180px;margin:0 auto;padding:26px 20px 64px}
h1{margin:0 0 6px;font-size:27px} h2{margin:28px 0 12px;font-size:19px;border-bottom:1px solid var(--line);padding-bottom:6px}
.lead{font-size:15.5px;color:var(--muted);max-width:78ch;margin:0 0 14px}
.head-row{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.badge{display:inline-block;font-size:11.5px;font-weight:700;padding:2px 9px;border-radius:999px;border:1px solid var(--line);background:#fff;color:var(--muted)}
.b-ok{background:#ecfdf5;color:var(--green);border-color:#bbf7d0} .b-warn{background:#fffbeb;color:var(--amber);border-color:#fde68a}
.b-high{background:#fef2f2;color:var(--red);border-color:#fecaca} .b-med{background:#fffbeb;color:var(--amber);border-color:#fde68a}
.b-low{background:#eff6ff;color:var(--blue);border-color:#bfdbfe}
.tabs{display:flex;gap:8px;margin:16px 0 20px;border-bottom:2px solid var(--line);padding-bottom:8px}
.tab-btn{border:1px solid var(--line);background:#fff;border-radius:8px;padding:7px 14px;font-weight:700;cursor:pointer;color:var(--muted)}
.tab-btn.active{background:var(--ink);color:#fff;border-color:var(--ink)} .tab-pane[hidden]{display:none}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin-bottom:18px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:13px 15px}
.kpi .v{font-size:21px;font-weight:700} .kpi .k{font-size:11.5px;text-transform:uppercase;color:var(--muted);letter-spacing:.04em}
.stack{display:flex;height:28px;border-radius:8px;overflow:hidden;border:1px solid var(--line);margin:8px 0 18px}
.seg{color:#fff;font-size:12px;font-weight:600;display:flex;align-items:center;justify-content:center;white-space:nowrap;overflow:hidden}
.map-wrap{display:grid;grid-template-columns:1fr 310px;gap:16px;align-items:start}
@media(max-width:920px){.map-wrap,.risk-wrap{grid-template-columns:1fr}}
.panel,.card{background:var(--card);border:1px solid var(--line);border-radius:11px;padding:14px 16px}
.panel{overflow:auto} .map-svg,.risk-svg{width:100%;height:auto;display:block}
.col-hdr{font-size:11px;font-weight:700;fill:#64748b;text-anchor:middle;text-transform:uppercase}
.node{cursor:pointer;transition:opacity .15s} .node-title{font-size:13px;font-weight:700;fill:#0f172a} .node-sub{font-size:11px;fill:#475569}
.edge path{fill:none;stroke:#94a3b8;stroke-width:1.6} .edge-lbl{font-size:10px;fill:#475569;text-anchor:middle}
.dim{opacity:.2} .sel rect:first-child{stroke-width:3.2} .hit-red rect:first-child{stroke:var(--red);fill:#fef2f2}
.hit-blue rect:first-child{stroke:var(--blue);fill:#eff6ff} .edge.hit-edge path{stroke:#0f172a;stroke-width:2.4}
.legend{display:flex;gap:14px;font-size:12px;color:var(--muted);margin-bottom:8px;flex-wrap:wrap;align-items:center}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:middle}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:14px}
.card-top{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;flex-wrap:wrap}
.card h3{margin:0;font-size:15px} .card p{margin:5px 0;font-size:13.5px}
.pill{color:#fff;font-size:11px;font-weight:600;padding:2px 8px;border-radius:999px;white-space:nowrap;border:none;cursor:pointer}
.meta{margin-top:8px;padding-top:8px;border-top:1px solid var(--line);font-size:12px;color:var(--muted)}
.risk-wrap{display:grid;grid-template-columns:1.3fr 1fr;gap:16px;align-items:start}
.axis-lbl,.quad-lbl,.risk-lbl{font-size:11px;fill:#475569} .quad-lbl{fill:#b91c1c;font-weight:600}
.gloss-grid,.pieces-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;margin-top:8px}
.gloss,.piece{background:var(--inset);border:1px solid var(--line);border-radius:8px;padding:9px 11px;font-size:13px}
.watch{background:#fffbeb;border:1px solid #fde68a;border-left:4px solid var(--amber);border-radius:8px;padding:9px 12px;margin:8px 0;font-size:13.5px}
.watch.sev-high{background:#fef2f2;border-color:#fecaca;border-left-color:var(--red)}
.pushback{display:flex;justify-content:space-between;align-items:center;gap:8px;background:#fff;border:1px dashed var(--line);border-radius:6px;padding:6px 9px;margin-top:6px;font-size:12.5px}
.btn-sm{border:1px solid var(--line);background:#fff;border-radius:6px;padding:3px 9px;font-size:12px;cursor:pointer}
.btn-sm:hover{background:var(--inset)}
details.app-box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin-top:12px}
details.app-box>summary{cursor:pointer;font-weight:700;display:flex;justify-content:space-between;align-items:center}
.filter-bar{display:flex;gap:10px;align-items:center;margin:24px 0 6px}
.filter-bar input{flex:1;max-width:420px;padding:7px 11px;border:1px solid var(--line);border-radius:8px;font-size:14px}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px} th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
tr.file-row{cursor:pointer} tr.file-row:hover{background:#f8fafc}
tr.file-drawer td{background:#f8fafc;padding:12px 14px}
.fpill{display:inline-block;font:12px ui-monospace,monospace;background:#fff;border:1px solid var(--line);border-radius:6px;padding:1px 6px;margin:2px 4px 2px 0;cursor:pointer}
.fpill:hover{border-color:var(--blue);color:var(--blue)}
.chore-row{background:#fff;border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin:6px 0;font-size:13px;display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
.receipt{margin-bottom:14px} .receipt.flash{outline:3px solid var(--blue)}
"""

JS = """
const CAPS = __CAPS__;
const nodes = [...document.querySelectorAll(".node")];
const edges = [...document.querySelectorAll(".edge")];
const inspector = document.getElementById("inspector");

function switchTab(name){
  document.querySelectorAll(".tab-btn").forEach(b=>b.classList.toggle("active", b.dataset.tab===name));
  document.querySelectorAll(".tab-pane").forEach(p=>p.hidden = p.id !== "tab-" + name);
}
document.querySelectorAll(".tab-btn").forEach(b=>b.addEventListener("click",()=>switchTab(b.dataset.tab)));

function resetMap(){
  nodes.forEach(n=>n.classList.remove("dim","sel","hit-red","hit-blue"));
  edges.forEach(e=>e.classList.remove("dim","hit-edge"));
}
function selectCap(id){
  const c = CAPS[id]; if(!c) return;
  switchTab("map");
  const reds = new Set(c.impactedCaps), blues = new Set(c.deps);
  nodes.forEach(n=>{
    const nid = n.dataset.id;
    n.classList.remove("dim","sel","hit-red","hit-blue");
    if(nid===id) n.classList.add("sel");
    else if(reds.has(nid)) n.classList.add("hit-red");
    else if(blues.has(nid)) n.classList.add("hit-blue");
    else n.classList.add("dim");
  });
  edges.forEach(e=>{
    const hit = e.dataset.from===id || e.dataset.to===id;
    e.classList.toggle("hit-edge", hit); e.classList.toggle("dim", !hit);
  });
  const files = c.fileDetails.map(f=>`<li><button class="fpill" data-jump-file="${f.path}">${f.path}</button> (${f.lines} LoC, ${f.blastPct}% blast)</li>`).join("");
  inspector.innerHTML = `<h3 style="margin:0 0 6px">${c.name}</h3>
    <p><b>Job:</b> ${c.job}</p><p><b>If it fails:</b> ${c.if_it_fails}</p>
    <p class="meta"><b>${c.lines}</b> lines (${c.sharePct}%) - Blast: <b>${c.blastPct}%</b> - Safety: <b>${c.safetyNet}</b></p>
    <p style="font-size:12.5px"><b style="color:#dc2626">Impacts:</b> ${c.impactedCaps.map(k=>CAPS[k].name).join(", ") || "Isolated"}</p>
    <p style="font-size:12.5px"><b style="color:#2563eb">Needs:</b> ${c.deps.map(k=>CAPS[k].name).join(", ") || "Standalone"}</p>
    <details style="margin-top:8px"><summary>Source files (${c.fileCount})</summary><ul style="padding-left:18px;font-size:12px">${files}</ul></details>`;
}
nodes.forEach(n=>{
  n.addEventListener("click",()=>selectCap(n.dataset.id));
  n.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" ")selectCap(n.dataset.id);});
});
document.getElementById("clearSel").addEventListener("click", resetMap);

function openFileRow(path){
  const row = document.querySelector(`tr.file-row[data-path="${CSS.escape(path)}"]`);
  if(!row) return;
  const box = row.closest("details.app-box");
  if(box) box.open = true;
  row.hidden = false;
  const drawer = row.nextElementSibling;
  if(drawer && drawer.classList.contains("file-drawer")) drawer.hidden = false;
  row.scrollIntoView({behavior:"smooth", block:"center"});
}
function jumpCommit(rev){
  switchTab("log");
  const el = document.querySelector(`[data-rev="${CSS.escape(rev)}"]`);
  if(!el) return;
  const parentDet = el.closest("details");
  if(parentDet) parentDet.open = true;
  el.scrollIntoView({behavior:"smooth", block:"center"});
  el.classList.add("flash"); setTimeout(()=>el.classList.remove("flash"), 1600);
}

document.addEventListener("click", e=>{
  const row = e.target.closest("tr.file-row");
  if(row){
    const dr = row.nextElementSibling;
    if(dr && dr.classList.contains("file-drawer")){
      dr.hidden = !dr.hidden;
      const caret = row.querySelector(".caret");
      if(caret) caret.textContent = dr.hidden ? "+" : "-";
    }
    return;
  }
  const jf = e.target.closest("[data-jump-file]");
  if(jf){ openFileRow(jf.dataset.jumpFile); return; }
  const jc = e.target.closest("[data-jump-cap]");
  if(jc){ selectCap(jc.dataset.jumpCap); return; }
  const jr = e.target.closest("[data-jump-rev]");
  if(jr){ jumpCommit(jr.dataset.jumpRev); return; }
  const cp = e.target.closest("[data-copy]");
  if(cp){
    navigator.clipboard?.writeText(cp.dataset.copy).catch(()=>{});
    cp.textContent = "Copied"; setTimeout(()=>cp.textContent = "Copy prompt", 1200);
  }
});

const filterInput = document.getElementById("appFilter");
if(filterInput){
  filterInput.addEventListener("input", ()=>{
    const q = filterInput.value.trim().toLowerCase();
    document.querySelectorAll("details.app-box").forEach(box=>{
      const rows = [...box.querySelectorAll("tr.file-row")];
      let shown = 0;
      rows.forEach(r=>{
        const hit = !q || (r.dataset.search || "").includes(q);
        r.hidden = !hit;
        const dr = r.nextElementSibling;
        if(dr && dr.classList.contains("file-drawer") && !hit) dr.hidden = true;
        if(hit) shown++;
      });
      const badge = box.querySelector(".match-cnt");
      if(badge) badge.textContent = q ? `${shown} of ${rows.length} matching` : `${rows.length} files`;
      if(q && shown > 0) box.open = true;
    });
  });
}

document.querySelectorAll("[data-log-mode]").forEach(btn=>{
  btn.addEventListener("click", ()=>{
    const mode = btn.dataset.logMode;
    document.querySelectorAll("[data-log-mode]").forEach(b=>b.classList.toggle("active", b===btn));
    document.getElementById("log-grouped").hidden = mode !== "grouped";
    document.getElementById("log-flat").hidden = mode !== "flat";
  });
});
"""


def _receipt_card(row: dict, cap_names: dict[str, str], squashed: set[str]) -> str:
    rev = row["rev"]
    m = row["metrics"]
    nar = row["narrative"]
    if row["kind"] == "chore" and not m["flags"]:
        return (
            f'<div class="chore-row" data-rev="{esc(rev)}">'
            f'<span><span class="badge">chore</span> <b>{esc(nar["headline"])}</b></span>'
            f'<span style="color:var(--muted)">{esc(row["date"][:10])} - {m["locDelta"]:+d} lines</span></div>'
        )
    badges = [f'<span class="badge">{esc(row["kind"])}</span>']
    rev_cls = "b-high" if m["reversibility"] == "hard" else "b-med" if m["reversibility"] == "moderate" else "b-ok"
    badges.append(f'<span class="badge {rev_cls}">Reversibility: {esc(m["reversibility"])}</span>')
    if m["coverage"] != "remember_full":
        badges.append(f'<span class="badge b-warn">{esc(m["coverage"].replace("_", " "))}</span>')
    if rev in squashed:
        badges.append('<span class="badge b-warn">squashed</span>')
    cap_pills = "".join(
        f'<button class="pill" style="background:#334155" data-jump-cap="{esc(cid)}">{esc(cap_names.get(cid, cid))}</button> '
        for cid in nar["capabilities"]
    )
    wc_html = "".join(f"<li>{esc(x)}</li>" for x in nar["what_changed"])
    str_html = "".join(f"<li>{esc(x)}</li>" for x in nar.get("strengths", ()))
    watch_html = "".join(
        f'<div class="watch sev-{esc(w["severity"])}">'
        f'<span class="badge b-{esc(w["severity"])}">{esc(w["flag"])}</span> {esc(w["plain"])}'
        f'<div class="pushback"><span><b>Push-back:</b> {esc(w["pushback"])}</span>'
        f'<button class="btn-sm" data-copy="{esc(w["pushback"])}">Copy prompt</button></div></div>'
        for w in nar.get("watchouts", ())
    )
    ev = row["evidence"]
    ev_files = "".join(f'<button class="fpill" data-jump-file="{esc(f)}">{esc(f)}</button>' for f in ev.get("files", ()))
    revs = ", ".join(r[:8] for r in row.get("includedRevs", [rev]))
    return (
        f'<article class="card receipt" data-rev="{esc(rev)}">'
        f'<div class="card-top"><h3>{esc(nar["headline"])}</h3><div>{" ".join(badges)}</div></div>'
        f'<p style="color:var(--muted)">{esc(nar["summary"])}</p>'
        f'<div style="margin:6px 0">{cap_pills}</div>'
        f'<p><b>What changed:</b></p><ul style="margin:4px 0 8px">{wc_html}</ul>'
        + (f'<p><b>Strengths:</b></p><ul style="margin:4px 0 8px">{str_html}</ul>' if str_html else "")
        + watch_html
        + f'<details style="margin-top:8px"><summary style="cursor:pointer;font-size:12.5px;color:var(--muted)">'
        f'Evidence ({esc(row["date"][:10])} - {m["locDelta"]:+d} lines - {m["filesChanged"]} files - {esc(revs)})</summary>'
        f'<div style="margin-top:6px">{ev_files or "No files listed"}</div></details></article>'
    )


def render_report_html(
    facts: dict, map_data: dict, files_data: dict, ledger_rows: list[dict],
    capabilities: list[dict], squashed: set[str],
) -> str:
    cap_names = {c["id"]: c["name"] for c in capabilities}
    file_to_cap = {p: c["id"] for c in capabilities for p in c["files"]}
    entries = files_data.get("entries") or {}
    fwd: dict[str, list[str]] = {}
    rev_adj: dict[str, list[str]] = {}
    for e in facts.get("edges", ()):
        fwd.setdefault(e["from"], []).append(e["to"])
        rev_adj.setdefault(e["to"], []).append(e["from"])

    # Latest ledger entry touching each file
    ordered_log = sorted(ledger_rows, key=lambda r: r.get("date", ""), reverse=True)
    last_rev_by_file: dict[str, str] = {}
    for row in ordered_log:
        for p in row.get("evidence", {}).get("files", ()):
            last_rev_by_file.setdefault(p, row["rev"])

    stale_paths = set()
    for item in [*facts.get("files", ()), *facts.get("referenceFiles", ())]:
        rec = entries.get(item["path"])
        if not rec or rec.get("blobSha") != item.get("blobSha"):
            stale_paths.add(item["path"])

    total_prod = max(1, sum(f["lines"] for f in facts["files"]))
    test_lines = facts["totals"]["layers"].get("tests", {}).get("lines", 0)
    doc_lines = facts["totals"]["layers"].get("docs", {}).get("lines", 0) + facts["totals"]["layers"].get("schemas", {}).get("lines", 0)
    tool_lines = facts["totals"]["layers"].get("tooling", {}).get("lines", 0) + facts["totals"]["layers"].get("config", {}).get("lines", 0)
    total_all = max(1, facts["totals"]["lines"])
    top_risk = sorted(capabilities, key=lambda c: -(c["blastPct"] * (1 + c["churn90d"])))[0]

    stack_bar = "".join(
        f'<div class="seg" style="width:{round(n / total_all * 100)}%;background:{col}" '
        f'title="{lbl}: {n:,} lines">{f"{lbl} {round(n / total_all * 100)}%" if round(n / total_all * 100) >= 9 else ""}</div>'
        for lbl, n, col in (
            ("Product Code", total_prod, "#2563eb"),
            ("Automated Tests", test_lines, "#16a34a"),
            ("Docs & Schemas", doc_lines, "#0891b2"),
            ("Tooling & Config", tool_lines, "#64748b"),
        )
    )

    cards_html = "".join(
        f'<article class="card" data-id="{esc(c["id"])}"><div class="card-top"><h3>{esc(c["name"])}</h3>'
        f'<span class="pill" style="background:{CAT_COLORS.get(c["category"], "#334155")}">{c["sharePct"]}% of product</span></div>'
        f'<p><b>Job:</b> {esc(c["job"])}</p><p><b>Starts on:</b> {esc(c["trigger"])}</p>'
        f'<p><b>Hands off:</b> {esc(c["handoff"])}</p><p><b>If it fails:</b> {esc(c["if_it_fails"])}</p>'
        f'<div class="meta">Blast: <b>{c["blastPct"]}%</b> - Safety net: <b>{esc(c["safetyNet"])}</b> ({len(c["testFiles"])} tests) - 90d edits: <b>{c["churn90d"]}</b></div></article>'
        for c in capabilities
    )

    # Stacked appendix 1: Product Code
    prod_rows = []
    for f in sorted(facts["files"], key=lambda x: (-x["fragility"], -x["lines"], x["path"])):
        p = f["path"]
        bl = entries.get(p, {})
        cid = file_to_cap.get(p)
        cname = cap_names.get(cid, "") if cid else ""
        piece_text = []
        for pc in bl.get("pieces", ()):
            piece_text.extend([pc.get("label", ""), pc.get("does", ""), pc.get("why", "")])
        search_txt = " ".join([p, bl.get("role", ""), bl.get("blurb", ""), cname] + piece_text).lower()
        stale_badge = ' <span class="badge b-warn">outdated blurb</span>' if p in stale_paths else ""
        prod_rows.append(
            f'<tr class="file-row" data-path="{esc(p)}" data-search="{esc(search_txt)}">'
            f'<td><span class="caret">+</span> <code>{esc(p)}</code>{stale_badge}</td>'
            f'<td>{esc(bl.get("role", ""))}</td><td>{esc(cname)}</td>'
            f'<td>{f["lines"]}</td><td>{f["blastPct"]}%</td><td>{f["churn90d"]}</td><td>{f["fragility"]}</td></tr>'
            f'<tr class="file-drawer" hidden><td colspan="7">'
            f'{_drawer_html(p, bl, cid, cname, sorted(set(fwd.get(p, ()))), sorted(set(rev_adj.get(p, ()))), f["testFiles"], last_rev_by_file.get(p), True)}'
            f"</td></tr>"
        )

    # Stacked appendix 2: Reference Files (omitted if empty)
    ref_section = ""
    if facts.get("referenceFiles"):
        ref_rows = []
        for r in sorted(facts["referenceFiles"], key=lambda x: (x["kind"], x["path"])):
            p = r["path"]
            bl = entries.get(p, {})
            piece_text = []
            for pc in bl.get("pieces", ()):
                piece_text.extend([pc.get("label", ""), pc.get("does", ""), pc.get("why", "")])
            search_txt = " ".join([p, r["kind"], bl.get("role", ""), bl.get("blurb", "")] + piece_text).lower()
            stale_badge = ' <span class="badge b-warn">outdated blurb</span>' if p in stale_paths else ""
            ref_rows.append(
                f'<tr class="file-row" data-path="{esc(p)}" data-search="{esc(search_txt)}">'
                f'<td><span class="caret">+</span> <code>{esc(p)}</code>{stale_badge}</td>'
                f'<td>{esc(bl.get("role", ""))}</td><td><span class="badge">{esc(r["kind"])}</span></td>'
                f'<td>{r["lines"]}</td><td>{r["churn90d"]}</td></tr>'
                f'<tr class="file-drawer" hidden><td colspan="5">'
                f'{_drawer_html(p, bl, None, None, [], r.get("referencedBy", []), [], last_rev_by_file.get(p), False)}'
                f"</td></tr>"
            )
        ref_section = (
            f'<details class="app-box"><summary><span>Supporting Blueprint: Schemas, Config &amp; Guardrails ({len(facts["referenceFiles"])} files)</span>'
            f'<span class="badge match-cnt">{len(facts["referenceFiles"])} files</span></summary>'
            '<table><thead><tr><th>File</th><th>Role</th><th>Kind</th><th>Lines</th><th>90d Edits</th></tr></thead>'
            f'<tbody>{"".join(ref_rows)}</tbody></table></details>'
        )

    # Build Log tab (Session/Milestone grouped + Every Commit flat)
    groups: dict[str, list[dict]] = {}
    for row in ordered_log:
        key = row.get("sessionId") or f"{row['date'][:10]} ({row.get('branch') or 'detached'})"
        groups.setdefault(key, []).append(row)
    grouped_html = "".join(
        f'<details class="app-box" open><summary><span>Session {esc(gk[:18])} - {esc(items[0]["narrative"]["headline"])}</span>'
        f'<span class="badge">{len(items)} commit(s) - {sum(len(i["metrics"]["flags"]) for i in items)} watch-out(s)</span></summary>'
        f'<div style="margin-top:10px">{"".join(_receipt_card(i, cap_names, squashed) for i in items)}</div></details>'
        for gk, items in groups.items()
    ) or '<p style="color:var(--muted)">No commit receipts recorded yet. Run <code>reportflow.py prep-commit</code> after a commit to populate the Build Log.</p>'
    flat_html = "".join(_receipt_card(i, cap_names, squashed) for i in ordered_log) or grouped_html

    prov = facts["provenance"]
    prov_cls = "b-ok" if prov["provider"] == "remember" and prov["status"] == "ok" else "b-warn"
    prov_lbl = f'{prov["provider"]} ({prov["status"]})'
    client_caps = json.dumps({c["id"]: c for c in capabilities}).replace("<", "\\u003c")

    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{esc(map_data["title"])} - Inspector</title><style>{CSS}</style></head><body><main>'
        f'<div class="head-row"><h1>{esc(map_data["title"])}</h1><span class="badge {prov_cls}">Scan: {esc(prov_lbl)}</span></div>'
        f'<p class="lead">{esc(map_data["summary"])}</p>'
        '<div class="tabs">'
        '<button class="tab-btn active" data-tab="map">System Map</button>'
        f'<button class="tab-btn" data-tab="log">Build Log ({len(ordered_log)})</button></div>'
        '<section id="tab-map" class="tab-pane">'
        '<div class="kpis">'
        f'<div class="kpi"><div class="k">Total Codebase</div><div class="v">{facts["totals"]["lines"]:,} lines</div><div>{total_prod:,} product - {test_lines:,} tests</div></div>'
        f'<div class="kpi"><div class="k">Capabilities</div><div class="v">{len(capabilities)}</div><div>Across {len(facts["files"])} product files</div></div>'
        f'<div class="kpi"><div class="k">External Packages</div><div class="v">{len(facts["externalDeps"])}</div><div>{esc(", ".join(facts["externalDeps"][:3]) or "None")}</div></div>'
        f'<div class="kpi"><div class="k">Widest Blast Radius</div><div class="v">{esc(top_risk["name"])}</div><div>{top_risk["blastPct"]}% of other code depends on it</div></div></div>'
        f'<h2>Where the Effort Goes</h2><div class="stack">{stack_bar}</div>'
        '<h2>How the Pieces Work Together (Click Any Box)</h2>'
        '<div class="legend"><span><i class="dot" style="background:#dc2626"></i>Red = breaks if selected fails</span>'
        '<span><i class="dot" style="background:#2563eb"></i>Blue = selected relies on</span>'
        '<button id="clearSel" class="btn-sm" style="margin-left:auto">Reset Selection</button></div>'
        f'<div class="map-wrap"><div class="panel">{build_map_svg(capabilities, map_data["flows"])}</div>'
        '<aside class="panel" id="inspector"><b>Select a capability</b><p style="color:var(--muted);font-size:13.5px">Click any box to inspect blast radius, dependencies, and underlying files.</p></aside></div>'
        f'<h2>Features &amp; Functions</h2><div class="grid">{cards_html}</div>'
        f'<h2>Risk &amp; Blast-Radius Matrix</h2><div class="risk-wrap"><div class="panel">{build_risk_svg(capabilities)}</div>'
        f'<div class="panel"><h3 style="margin:0 0 8px;font-size:15px">Key Architectural Takeaways</h3><ul>'
        + "".join(f"<li>{esc(t)}</li>" for t in map_data["takeaways"]) + "</ul></div></div>"
        '<h2>Simple terms Glossary</h2><div class="gloss-grid">'
        + "".join(f'<div class="gloss"><b>{esc(g["term"])}</b><p style="margin:4px 0 0;color:var(--muted)">{esc(g["plain"])}</p></div>' for g in map_data["glossary"])
        + "</div></section>"
        '<section id="tab-log" class="tab-pane" hidden>'
        '<div class="head-row"><h2 style="margin:0;border:none">Build Log (Decision Receipts)</h2>'
        '<div><button class="tab-btn active" data-log-mode="grouped">Session / Milestone</button> '
        '<button class="tab-btn" data-log-mode="flat">Every Commit</button></div></div>'
        f'<div id="log-grouped">{grouped_html}</div><div id="log-flat" hidden>{flat_html}</div></section>'
        '<div class="filter-bar"><input id="appFilter" type="search" placeholder="Filter appendix files by path, role, or simple terms blurb..."></div>'
        f'<details class="app-box"><summary><span>Technical Appendix: Product Code &amp; Fragility Ledger ({len(facts["files"])} files)</span>'
        f'<span class="badge match-cnt">{len(facts["files"])} files</span></summary>'
        '<table><thead><tr><th>File</th><th>Role</th><th>Capability</th><th>Lines</th><th>Blast Radius</th><th>90d Edits</th><th>Fragility</th></tr></thead>'
        f'<tbody>{"".join(prod_rows)}</tbody></table></details>{ref_section}'
        f'</main><script>{JS.replace("__CAPS__", client_caps)}</script></body></html>'
    )

