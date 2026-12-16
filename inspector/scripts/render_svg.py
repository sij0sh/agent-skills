"""SVG builders for the system map and risk matrix."""
from __future__ import annotations

from html import escape as _esc

LAYERS = ["entry", "core", "integration", "foundation"]
LAYER_LABELS = {
    "entry": "Triggers & Entry",
    "core": "Core Capabilities",
    "integration": "Integrations",
    "foundation": "Shared Foundation",
}
CAT_COLORS = {
    "core": "#2563eb",
    "safety": "#d97706",
    "integration": "#7c3aed",
    "foundation": "#0f766e",
}


def esc(value):
    return _esc(str(value if value is not None else ""), quote=True)


def build_map_svg(capabilities, flows):
    cols = [layer for layer in LAYERS if any(c["layer"] == layer for c in capabilities)]
    box_w, box_h, col_gap, row_gap, pad_x, pad_y = 210, 82, 76, 28, 24, 44
    pos = {}
    max_rows = 1
    for ci, layer in enumerate(cols):
        items = [c for c in capabilities if c["layer"] == layer]
        max_rows = max(max_rows, len(items))
        for ri, cap in enumerate(items):
            pos[cap["id"]] = {
                "x": pad_x + ci * (box_w + col_gap),
                "y": pad_y + ri * (box_h + row_gap),
            }
    width = pad_x * 2 + len(cols) * box_w + max(0, len(cols) - 1) * col_gap
    height = pad_y + max_rows * box_h + max(0, max_rows - 1) * row_gap + 24

    col_headers = "".join(
        f'<text x="{pad_x + ci * (box_w + col_gap) + box_w / 2}" y="22" class="col-hdr">'
        f'{esc(LAYER_LABELS[layer])}</text>'
        for ci, layer in enumerate(cols)
    )

    edge_parts = []
    for flow in flows:
        a, b = pos.get(flow.get("from")), pos.get(flow.get("to"))
        if not a or not b:
            continue
        same_col = a["x"] == b["x"]
        x1 = a["x"] + box_w / 2 if same_col else (a["x"] + box_w if a["x"] < b["x"] else a["x"])
        y1 = (a["y"] + box_h if a["y"] < b["y"] else a["y"]) if same_col else a["y"] + box_h / 2
        x2 = b["x"] + box_w / 2 if same_col else (b["x"] if a["x"] < b["x"] else b["x"] + box_w)
        y2 = (b["y"] if a["y"] < b["y"] else b["y"] + box_h) if same_col else b["y"] + box_h / 2
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        if same_col:
            d = f"M{x1},{y1} L{x2},{y2}"
        else:
            d = f"M{x1},{y1} C{mx},{y1} {mx},{y2} {x2},{y2}"
        edge_parts.append(
            f'<g class="edge" data-from="{esc(flow.get("from"))}" data-to="{esc(flow.get("to"))}">'
            f'<path d="{d}" marker-end="url(#arrow)"/>'
            f'<text x="{mx}" y="{my - 4}" class="edge-lbl">{esc(flow.get("label"))}</text></g>'
        )

    node_parts = []
    for cap in capabilities:
        point = pos.get(cap["id"])
        if not point:
            continue
        x, y = point["x"], point["y"]
        color = CAT_COLORS.get(cap.get("category"), "#334155")
        node_parts.append(
            f'<g class="node" data-id="{esc(cap["id"])}" tabindex="0" role="button" '
            f'transform="translate({x},{y})">'
            f'<rect width="{box_w}" height="{box_h}" rx="10" fill="#ffffff" stroke="{color}" stroke-width="2"/>'
            f'<rect width="6" height="{box_h}" rx="3" fill="{color}"/>'
            f'<text x="16" y="27" class="node-title">{esc(cap["name"])}</text>'
            f'<text x="16" y="47" class="node-sub">{cap["sharePct"]}% of code · {cap["fileCount"]} files</text>'
            f'<text x="16" y="66" class="node-sub">Blast radius: {cap["blastPct"]}% · {cap["churn90d"]} edits</text>'
            f'</g>'
        )

    return (
        f'<svg viewBox="0 0 {width} {height}" class="map-svg" aria-label="System Capability Map">'
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" '
        'markerHeight="6" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#94a3b8"/>'
        f'</marker></defs>{col_headers}{"".join(edge_parts)}{"".join(node_parts)}</svg>'
    )


def build_risk_svg(capabilities):
    width, height, pad = 540, 260, 42
    max_churn = max([5] + [c["churn90d"] for c in capabilities])
    dots = []
    for cap in capabilities:
        cx = pad + (cap["churn90d"] / max_churn) * (width - pad * 2)
        cy = height - pad - (cap["blastPct"] / 100) * (height - pad * 2)
        r = max(7, min(20, 6 + cap["sharePct"] * 0.35))
        fill = CAT_COLORS.get(cap.get("category"), "#334155")
        dots.append(
            f'<g class="risk-dot" data-id="{esc(cap["id"])}">'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}" fill-opacity="0.78" '
            f'stroke="#0f172a" stroke-width="1"/>'
            f'<text x="{cx + r + 4:.1f}" y="{cy + 4:.1f}" class="risk-lbl">{esc(cap["name"])}</text></g>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" class="risk-svg" aria-label="Risk and Blast Radius Matrix">'
        f'<rect x="{width / 2}" y="{pad}" width="{width / 2 - pad}" height="{(height - pad * 2) / 2}" fill="#fef2f2"/>'
        f'<line x1="{pad}" y1="{height - pad}" x2="{width - pad}" y2="{height - pad}" stroke="#cbd5e1"/>'
        f'<line x1="{pad}" y1="{pad}" x2="{pad}" y2="{height - pad}" stroke="#cbd5e1"/>'
        f'<line x1="{width / 2}" y1="{pad}" x2="{width / 2}" y2="{height - pad}" stroke="#e2e8f0" stroke-dasharray="4 4"/>'
        f'<line x1="{pad}" y1="{height / 2}" x2="{width - pad}" y2="{height / 2}" stroke="#e2e8f0" stroke-dasharray="4 4"/>'
        f'<text x="{width - pad - 4}" y="{pad + 14}" text-anchor="end" class="quad-lbl">High Impact + Changing Often</text>'
        f'<text x="{width / 2}" y="{height - 10}" text-anchor="middle" class="axis-lbl">Recent Activity (edits in last 90 days) -></text>'
        f'<text x="14" y="{height / 2}" text-anchor="middle" transform="rotate(-90 14 {height / 2})" class="axis-lbl">Blast Radius (%) -></text>'
        f'{"".join(dots)}</svg>'
    )
