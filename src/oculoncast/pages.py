"""Gate pages: plain HTML files with their data inside. No server."""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path


def write_page(path: Path, template: str, data: dict) -> None:
    html = files("oculoncast").joinpath("templates", template).read_text(encoding="utf-8")
    # "<" is escaped so no text from a screenshot can close the script element.
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html.replace("__DATA__", payload), encoding="utf-8")
