"""Render README.md from results/ with a fixed template (no hand-edited numbers)."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, PackageLoader, StrictUndefined

from flood_mobility.report import load
from flood_mobility.site import data_counts


def render(results: Path, data_dir: Path) -> str:
    env = Environment(
        loader=PackageLoader("flood_mobility", "templates"),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,  # Markdown output, not HTML
    )
    r = load(results)
    text = env.get_template("README.md.j2").render(
        report=r, ex=r.exposure, fl=r.flights, counts=data_counts(data_dir)
    )
    return text.rstrip("\n") + "\n"


def write(results: Path, data_dir: Path, path: Path) -> bool:
    """Write README; return True if it changed."""
    text = render(results, data_dir)
    old = path.read_text() if path.exists() else ""
    path.write_text(text)
    return old != text
