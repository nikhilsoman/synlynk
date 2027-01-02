"""T29.2 Scorecard HTML (read-only, GA pilot).

Renders the :func:`synlynk.viz.data.scorecard_view` payload against the
``03-scorecard`` mock shape. Read-only: no forms, no inputs, no write
controls. Only reconciled harness keys and aggregate stats are rendered —
never raw agent keys, paths, or audit material.
"""

import html


def _cell(value) -> str:
    if value is None:
        return "unmeasured"
    if isinstance(value, float):
        return f"{value:.2f}"
    return html.escape(str(value))


def generate_scorecard_html(view: dict) -> str:
    """Render the Scorecard page HTML from a :func:`scorecard_view` payload."""
    view = view or {}
    rows = view.get("rows") or []
    min_samples = view.get("min_samples", 5)
    parts = [
        '<section data-viz-view="scorecard">',
        "<h1>Scorecard</h1>",
        f"<p>Harness capability ratings. Measured once a harness "
        f"has {min_samples}+ samples.</p>",
    ]
    if view.get("empty") or not rows:
        message = view.get("empty_message") or "No capability samples yet."
        parts.append(f'<p class="empty">{html.escape(message)}</p>')
        parts.append("</section>")
        return "\n".join(parts)
    parts.append(
        "<table><thead><tr>"
        "<th>Harness</th><th>Samples</th><th>Status</th>"
        "<th>Quality median</th><th>Review-cycle median</th>"
        "<th>Dispatch rework</th><th>Micro rework</th>"
        "<th>Test-pass avg</th><th>Last sample</th>"
        "</tr></thead><tbody>"
    )
    for row in rows:
        parts.append(
            "<tr>"
            f"<td>{html.escape(str(row.get('harness', '')))}</td>"
            f"<td>{int(row.get('samples') or 0)}</td>"
            f"<td>{html.escape(str(row.get('status', '')))}</td>"
            f"<td>{_cell(row.get('quality_median'))}</td>"
            f"<td>{_cell(row.get('review_cycle_median'))}</td>"
            f"<td>{_cell(row.get('dispatch_rework'))}</td>"
            f"<td>{_cell(row.get('micro_rework'))}</td>"
            f"<td>{_cell(row.get('test_pass_avg'))}</td>"
            f"<td>{_cell(row.get('last_sample'))}</td>"
            "</tr>"
        )
    parts.append("</tbody></table>")
    parts.append("</section>")
    return "\n".join(parts)
