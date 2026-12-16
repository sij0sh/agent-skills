"""Build Log receipt rendering helpers."""
from __future__ import annotations

from render_svg import esc
from validate import FLAG_ORDER


COVERAGE_LABELS = {
    "remember_full": "session checked",
    "remember_partial": "partial history",
    "fallback_regex": "fallback scan",
}
COVERAGE_RANK = {"fallback_regex": 2, "remember_partial": 1, "remember_full": 0}
SEVERITY_LABELS = {"high": "High", "med": "Medium", "low": "Low"}
REVERSIBILITY_LABELS = {
    "easy": "Easy to undo",
    "moderate": "Moderate",
    "hard": "Hard to unwind",
}


def short_rev(rev):
    return (rev or "")[:7]



def _coverage_worst(entries):
    worst = "remember_full"
    for entry in entries:
        cov = entry.get("metrics", {}).get("coverage", "fallback_regex")
        if COVERAGE_RANK.get(cov, 2) > COVERAGE_RANK.get(worst, 0):
            worst = cov
    return worst


def _is_trivial(entry):
    metrics = entry.get("metrics", {})
    return (
        entry.get("kind") == "chore"
        and not metrics.get("flags")
        and abs(int(metrics.get("locDelta", 0))) < 20
    )


def _entry_is_squashed(entry, reachable):
    revs = list(entry.get("includedRevs") or [entry.get("rev")])
    return any(not reachable.get(rev, True) for rev in revs if rev)


def _entry_card(entry, reachable, cap_names):
    narrative = entry.get("narrative", {})
    metrics = entry.get("metrics", {})
    evidence = entry.get("evidence", {})
    rev = entry.get("rev", "")
    coverage = metrics.get("coverage", "fallback_regex")
    badges = [
        f'<span class="badge kind-badge kind-{esc(entry.get("kind"))}">{esc(entry.get("kind"))}</span>',
        f'<span class="badge rev-{esc(metrics.get("reversibility"))}">'
        f'{esc(REVERSIBILITY_LABELS.get(metrics.get("reversibility"), metrics.get("reversibility")))}</span>',
        f'<span class="badge cov-{esc(coverage)}">{esc(COVERAGE_LABELS.get(coverage, coverage))}</span>',
    ]
    if _entry_is_squashed(entry, reachable):
        badges.append('<span class="badge squashed">squashed</span>')
    caps = "".join(
        f'<button class="cap-pill cap-jump" data-cap="{esc(cid)}" title="Show on System Map">'
        f'{esc(cap_names.get(cid, cid))}</button>'
        for cid in narrative.get("capabilities", [])
    )
    what = "".join(f"<li>{esc(item)}</li>" for item in narrative.get("what_changed", []))
    strengths = narrative.get("strengths", [])
    strengths_html = (
        f'<div class="receipt-sec"><h4>Strengths</h4><ul class="strengths">'
        f'{"".join(f"<li>{esc(s)}</li>" for s in strengths)}</ul></div>'
        if strengths else ""
    )
    watchouts = narrative.get("watchouts", [])
    watchout_parts = []
    for w in watchouts:
        flag = w.get("flag", "ADVISORY")
        severity = w.get("severity", "low")
        watchout_parts.append(
            f'<div class="watchout sev-{esc(severity)}">'
            f'<div class="wo-head"><span class="flag-pill">{esc(flag)}</span>'
            f'<span class="sev-label">{esc(SEVERITY_LABELS.get(severity, severity))}</span></div>'
            f'<p class="wo-plain">{esc(w.get("plain"))}</p>'
            f'<div class="pushback"><code>{esc(w.get("pushback"))}</code>'
            f'<button class="copy-btn" data-copy="{esc(w.get("pushback"))}">Copy prompt</button></div></div>'
        )
    if watchout_parts:
        watchouts_html = f'<div class="receipt-sec"><h4>Watch-Outs</h4>{"".join(watchout_parts)}</div>'
    else:
        watchouts_html = '<div class="receipt-sec"><h4>Watch-Outs</h4><p class="muted">No deterministic warning flags fired.</p></div>'
    coverage_note = ""
    if coverage == "fallback_regex":
        coverage_note = ('<p class="coverage-note">Session history was not checked; '
                         'only code and diff signals ran.</p>')
    elif coverage == "remember_partial":
        coverage_note = ('<p class="coverage-note">Session history was partial; '
                         'some session-level checks were unavailable.</p>')
    included = entry.get("includedRevs", [])
    included_html = "".join(
        f'<code class="sha" title="{esc(r)}">{esc(short_rev(r))}</code>' for r in included
    )
    files_html = "".join(f"<li><code>{esc(f)}</code></li>" for f in evidence.get("files", []))
    refs_html = "".join(f"<li><code>{esc(r)}</code></li>" for r in evidence.get("sessionRefs", []))
    date_text = esc((entry.get("date") or "").replace("T", " ")[:16])
    return (
        f'<article class="receipt" data-rev="{esc(rev)}">'
        f'<div class="receipt-head"><h3>{esc(narrative.get("headline"))}</h3>'
        f'<div class="badges">{"".join(badges)}</div></div>'
        f'<div class="receipt-meta"><span>{date_text}</span>'
        f'<span>Rev <code>{esc(short_rev(rev))}</code></span>'
        f'<span>Branch {esc(entry.get("branch") or "detached")}</span>'
        f'<span>{int(metrics.get("filesChanged", 0))} files touched</span></div>'
        f'<div class="cap-row">{caps}</div>'
        f'<p class="receipt-summary">{esc(narrative.get("summary"))}</p>'
        f'<div class="receipt-sec"><h4>What Changed</h4><ul>{what}</ul></div>'
        f'{strengths_html}{watchouts_html}{coverage_note}'
        f'<details class="evidence"><summary>Evidence: commit SHAs, files, session cites</summary>'
        f'<p><strong>Commits:</strong> {included_html}</p>'
        f'<p><strong>Files:</strong></p><ul class="file-list">{files_html or "<li>none recorded</li>"}</ul>'
        f'<p><strong>Session cites:</strong></p><ul class="file-list">{refs_html or "<li>none recorded</li>"}</ul>'
        f'</details></article>'
    )


def _trivial_line(entry):
    metrics = entry.get("metrics", {})
    rev = short_rev(entry.get("rev"))
    loc = int(metrics.get("locDelta", 0))
    sign = f"{loc:+d}" if loc else "0"
    return (
        f'<div class="trivial-line"><span class="badge kind-badge">chore</span> '
        f'<strong>{esc(entry.get("narrative", {}).get("headline"))}</strong> '
        f'<span class="muted">rev {esc(rev)} · {sign} lines</span></div>'
    )


def _build_log_html(entries, reachable, cap_names):
    if not entries:
        empty = (
            '<div class="panel empty-log">No build receipts yet. Run prep-commit after a '
            'commit, append a simple terms receipt, and re-render.</div>'
        )
        return empty, empty, 0
    rollups = [e for e in entries if e.get("entryType") == "rollup"]
    included = set()
    for rollup in rollups:
        included.update(rollup.get("includedRevs", []))
    visible = sorted(
        [e for e in entries if e.get("entryType") == "rollup" or e.get("rev") not in included],
        key=lambda e: (e.get("date", ""), e.get("rev", "")), reverse=True,
    )
    groups = {}
    order = []
    for entry in visible:
        if entry.get("entryType") == "rollup":
            key = f"rollup:{entry.get('rev')}"
        else:
            session = entry.get("sessionId")
            key = f"session:{session}" if session else (
                f"day:{(entry.get('date') or '')[:10]}:{entry.get('branch') or 'detached'}"
            )
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(entry)

    def group_sort_key(key):
        dates = [e.get("date", "") for e in groups[key]]
        return max(dates) if dates else ""

    milestone_parts = []
    for key in sorted(order, key=group_sort_key, reverse=True):
        items = sorted(groups[key], key=lambda e: e.get("date", ""), reverse=True)
        nontrivial = [e for e in items if not _is_trivial(e)]
        trivial = [e for e in items if _is_trivial(e)]
        total_loc = sum(int(e.get("metrics", {}).get("locDelta", 0)) for e in items)
        total_blast = sum(int(e.get("metrics", {}).get("blastDeltaPct", 0)) for e in items)
        flags = set()
        for entry in items:
            flags.update(entry.get("metrics", {}).get("flags", []))
        flag_chips = "".join(
            f'<span class="flag-pill">{esc(flag)}</span>'
            for flag in FLAG_ORDER if flag in flags
        )
        cov = _coverage_worst(items)
        first = items[0]
        if key.startswith("rollup:"):
            title = f'Milestone {short_rev(first.get("rev"))}'
        elif first.get("sessionId"):
            title = f'Session {str(first.get("sessionId"))[:8]}'
        else:
            title = f'Changes on {(first.get("date") or "")[:10]}'
        branch = first.get("branch") or "detached"
        latest = (first.get("date") or "").replace("T", " ")[:16]
        count = len(nontrivial)
        header = (
            f'<summary class="milestone-summary">'
            f'<span class="ms-title">{esc(title)}</span>'
            f'<span class="ms-meta">{esc(latest)} · {esc(branch)} · {count} receipt(s)'
            f'{(" · " + str(len(trivial)) + " chore(s)") if trivial else ""}</span>'
            f'<span class="ms-stats">{total_loc:+d} lines · blast {total_blast:+d}%</span>'
            f'<span class="badge cov-{esc(cov)}">{esc(COVERAGE_LABELS.get(cov, cov))}</span>'
            f'{flag_chips}'
            f'</summary>'
        )
        body = []
        for entry in nontrivial:
            body.append(_entry_card(entry, reachable, cap_names))
        if trivial:
            body.append('<div class="trivial-list"><span class="muted">Maintenance:</span>'
                        + "".join(_trivial_line(e) for e in trivial) + '</div>')
        milestone_parts.append(
            f'<details class="milestone" open>{header}<div class="milestone-body">'
            f'{"".join(body)}</div></details>'
        )

    flat_parts = []
    for entry in visible:
        if _is_trivial(entry):
            flat_parts.append(_trivial_line(entry))
        else:
            flat_parts.append(_entry_card(entry, reachable, cap_names))
    return "".join(milestone_parts), "".join(flat_parts), len(visible)




def _drawer_html(path: str, blurb: dict, cap_id: str | None, cap_name: str | None,
                 deps: list[str], used_by: list[str], tests: list[str],
                 last_rev: str | None, is_script: bool) -> str:
    careless = (
        f'<div class="watch"><b>Watch out:</b> {esc(blurb["ifChangedCarelessly"])}</div>'
        if blurb.get("ifChangedCarelessly") else ""
    )
    heading = "Inside this file" if is_script else "Key rules and sections"
    pieces = "".join(
        f'<div class="piece"><div><b>{esc(p["label"])}</b>'
        + (f' <code class="fpill">{esc(p["symbol"])}</code>' if p.get("symbol") else "")
        + f'</div><div style="margin-top:4px"><b>Does:</b> {esc(p["does"])}</div>'
        f'<div><b>Why:</b> {esc(p["why"])}</div></div>'
        for p in blurb.get("pieces", ())
    )
    pieces_block = f'<div style="margin-top:8px"><b>{heading}:</b><div class="pieces-grid">{pieces}</div></div>' if pieces else ""
    if is_script:
        wiring = (
            f'<div class="meta"><b>Needs:</b> '
            + ("".join(f'<button class="fpill" data-jump-file="{esc(d)}">{esc(d)}</button>' for d in deps) or "None")
            + " | <b>Used by:</b> "
            + ("".join(f'<button class="fpill" data-jump-file="{esc(u)}">{esc(u)}</button>' for u in used_by) or "None")
            + f" | <b>Safety net:</b> {esc(', '.join(tests) if tests else 'None')}</div>"
        )
    else:
        wiring = (
            f'<div class="meta"><b>Referenced by:</b> '
            + ("".join(f'<button class="fpill" data-jump-file="{esc(u)}">{esc(u)}</button>' for u in used_by) or "None")
            + "</div>"
        )
    links = []
    if cap_id and cap_name:
        links.append(f'<button class="btn-sm" data-jump-cap="{esc(cap_id)}">Highlight {esc(cap_name)} on Map</button>')
    if last_rev:
        links.append(f'<button class="btn-sm" data-jump-rev="{esc(last_rev)}">Last changed in {esc(last_rev[:8])}</button>')
    link_bar = f'<div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">{"".join(links)}</div>' if links else ""
    return (
        f'<p style="margin:0 0 4px"><b>{esc(blurb.get("blurb", ""))}</b></p>'
        f'<p style="margin:0;color:var(--muted);font-size:13.5px"><b>Why it exists:</b> {esc(blurb.get("whyItExists", ""))}</p>'
        f"{careless}{pieces_block}{wiring}{link_bar}"
    )

