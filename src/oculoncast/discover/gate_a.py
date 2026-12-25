from __future__ import annotations

import base64
import html
from dataclasses import dataclass
from pathlib import Path

from .. import config

Region = tuple[float, float, float, float]

SELECTOR_STRATEGIES = [
    "testid",
    "stable_id",
    "role_name",
    "text",
    "name_attr",
    "css_fallback",
    "none",
]


@dataclass
class GateARow:
    crop_source: str  # path relative to the run dir, e.g. "gate_a/crops/cand_0007.png"
    crop_abs_path: Path
    element_id: str
    screen: str
    role: str
    visible_text: str
    dynamic_content_guess: bool
    expected_region: Region
    region_tolerance: float = config.DEFAULT_REGION_TOLERANCE


def write_widgets_html(rows: list[GateARow], out_path: Path) -> None:
    """Standalone Gate A labeling page: crops embedded as base64, no server,
    no framework. Edits happen in the browser; 'Download labeled JSON'
    produces widgets.labeled.json to drop back into gate_a/."""
    table_rows = "\n".join(_render_row(i, row) for i, row in enumerate(rows))

    document = f"""<title>Gate A: label widgets</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 1.5rem; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #ccc; padding: 6px 8px; vertical-align: top; font-size: 13px; }}
th {{ background: #f0f0f0; text-align: left; }}
img {{ max-width: 140px; max-height: 100px; display: block; }}
input[type=text], select {{ width: 100%; box-sizing: border-box; }}
tr.deleted {{ display: none; }}
#toolbar {{ margin-bottom: 1rem; }}
#toolbar button {{ margin-right: 8px; }}
</style>
<h1>Gate A: label widgets</h1>
<p>{len(rows)} candidates. Edit element_id/screen/role, tick dynamic_content,
pick a selector_strategy, and fill in a locator if you have one. Delete rows
that are false positives. Then click "Download labeled JSON" and drop the
file into this run's <code>gate_a/</code> directory.</p>
<div id="toolbar">
  <button onclick="downloadJson()">Download labeled JSON</button>
  <button onclick="downloadCsv()">Download CSV</button>
  <label>Import CSV: <input type="file" accept=".csv" onchange="importCsv(event)"></label>
</div>
<table id="widgets">
<thead><tr>
  <th>crop</th><th>element_id</th><th>screen</th><th>role</th><th>visible_text</th>
  <th>dynamic_content</th><th>selector_strategy</th><th>locator.playwright</th>
  <th>locator.appium</th><th>region_tolerance</th><th></th>
</tr></thead>
<tbody>
{table_rows}
</tbody>
</table>
<script>
function fieldsFromRow(tr) {{
  return {{
    crop_source: tr.dataset.cropSource,
    element_id: tr.querySelector('.f-element_id').value.trim(),
    screen: tr.querySelector('.f-screen').value.trim(),
    role: tr.querySelector('.f-role').value.trim(),
    visible_text: tr.querySelector('.f-visible_text').value,
    dynamic_content: tr.querySelector('.f-dynamic_content').checked,
    selector_strategy: tr.querySelector('.f-selector_strategy').value,
    locator_playwright: tr.querySelector('.f-locator_playwright').value.trim() || null,
    locator_appium: tr.querySelector('.f-locator_appium').value.trim() || null,
    expected_region: tr.dataset.expectedRegion.split(',').map(Number),
    region_tolerance: parseFloat(tr.querySelector('.f-region_tolerance').value),
  }};
}}

function activeRows() {{
  return [...document.querySelectorAll('#widgets tbody tr:not(.deleted)')];
}}

function deleteRow(btn) {{
  btn.closest('tr').classList.add('deleted');
}}

function downloadJson() {{
  const rows = activeRows().map(fieldsFromRow);
  const blob = new Blob([JSON.stringify(rows, null, 2)], {{type: 'application/json'}});
  triggerDownload(blob, 'widgets.labeled.json');
}}

const CSV_COLUMNS = ['crop_source', 'element_id', 'screen', 'role', 'visible_text',
  'dynamic_content', 'selector_strategy', 'locator_playwright', 'locator_appium',
  'expected_region', 'region_tolerance'];

function csvEscape(value) {{
  const s = String(value);
  return /[",\\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}}

function downloadCsv() {{
  const rows = activeRows().map(fieldsFromRow);
  const lines = [CSV_COLUMNS.join(',')];
  for (const row of rows) {{
    lines.push(CSV_COLUMNS.map(c => csvEscape(
      Array.isArray(row[c]) ? row[c].join('|') : (row[c] === null ? '' : row[c])
    )).join(','));
  }}
  const blob = new Blob([lines.join('\\n')], {{type: 'text/csv'}});
  triggerDownload(blob, 'widgets.csv');
}}

function parseCsvLine(line) {{
  const out = [];
  let cur = '', inQuotes = false;
  for (let i = 0; i < line.length; i++) {{
    const c = line[i];
    if (inQuotes) {{
      if (c === '"' && line[i + 1] === '"') {{ cur += '"'; i++; }}
      else if (c === '"') {{ inQuotes = false; }}
      else {{ cur += c; }}
    }} else {{
      if (c === '"') inQuotes = true;
      else if (c === ',') {{ out.push(cur); cur = ''; }}
      else cur += c;
    }}
  }}
  out.push(cur);
  return out;
}}

function importCsv(event) {{
  const file = event.target.files[0];
  if (!file) return;
  file.text().then(text => {{
    const lines = text.split('\\n').filter(l => l.length > 0);
    const header = parseCsvLine(lines[0]);
    const byCrop = new Map();
    for (const line of lines.slice(1)) {{
      const cells = parseCsvLine(line);
      const record = Object.fromEntries(header.map((h, i) => [h, cells[i]]));
      byCrop.set(record.crop_source, record);
    }}
    for (const tr of activeRows()) {{
      const record = byCrop.get(tr.dataset.cropSource);
      if (!record) continue;
      tr.querySelector('.f-element_id').value = record.element_id;
      tr.querySelector('.f-screen').value = record.screen;
      tr.querySelector('.f-role').value = record.role;
      tr.querySelector('.f-visible_text').value = record.visible_text;
      tr.querySelector('.f-dynamic_content').checked = record.dynamic_content === 'true';
      tr.querySelector('.f-selector_strategy').value = record.selector_strategy;
      tr.querySelector('.f-locator_playwright').value = record.locator_playwright || '';
      tr.querySelector('.f-locator_appium').value = record.locator_appium || '';
      tr.querySelector('.f-region_tolerance').value = record.region_tolerance;
    }}
  }});
}}

function triggerDownload(blob, filename) {{
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}}
</script>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(document, encoding="utf-8")


def _render_row(index: int, row: GateARow) -> str:
    image_b64 = base64.standard_b64encode(row.crop_abs_path.read_bytes()).decode("ascii")
    region_csv = ",".join(str(v) for v in row.expected_region)
    options = "\n".join(
        f'<option value="{s}"{" selected" if s == "none" else ""}>{s}</option>' for s in SELECTOR_STRATEGIES
    )
    return f"""<tr data-crop-source="{html.escape(row.crop_source)}" data-expected-region="{region_csv}">
  <td><img src="data:image/png;base64,{image_b64}" alt="crop {index}"></td>
  <td><input class="f-element_id" type="text" value="{html.escape(row.element_id)}"></td>
  <td><input class="f-screen" type="text" value="{html.escape(row.screen)}"></td>
  <td><input class="f-role" type="text" value="{html.escape(row.role)}"></td>
  <td><input class="f-visible_text" type="text" value="{html.escape(row.visible_text)}"></td>
  <td><input class="f-dynamic_content" type="checkbox" {"checked" if row.dynamic_content_guess else ""}></td>
  <td><select class="f-selector_strategy">{options}</select></td>
  <td><input class="f-locator_playwright" type="text"></td>
  <td><input class="f-locator_appium" type="text"></td>
  <td><input class="f-region_tolerance" type="text" value="{row.region_tolerance}"></td>
  <td><button onclick="deleteRow(this)">Delete</button></td>
</tr>"""


__all__ = ["GateARow", "write_widgets_html", "SELECTOR_STRATEGIES"]
