"""The weekly refresh (ADR-0007): every decision lives here, in tested Python.

The workflow only reads `data/reports/outcome.json` and acts on `status`:
  ok      commit manifest, results, README and figure; publish new snapshots; deploy
  failed  commit nothing (the site keeps the last good build); open or update an issue
"""

from __future__ import annotations

import json
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from flood_mobility.snapshots import iso_z, utc_now


@dataclass
class Outcome:
    status: str = "ok"
    title: str = "Weekly refresh succeeded"
    stage: str = ""
    new_snapshots: list[str] = field(default_factory=list)
    revisions: list[str] = field(default_factory=list)
    detail: str = ""
    started_at: str = ""

    def issue_body(self) -> str:
        lines = [
            f"The weekly refresh started {self.started_at} failed at stage **{self.stage}**.",
            "",
            "Nothing was committed or deployed; the site still shows the last good build.",
            "",
            "```",
            self.detail.strip()[-6000:],
            "```",
        ]
        return "\n".join(lines) + "\n"


Stage = Callable[[], Any]


def refresh(
    reports: Path,
    stages: list[tuple[str, Stage]],
    now: datetime | None = None,
    simulate_failure: bool = False,
) -> Outcome:
    """Run stages in order; the first exception fails the refresh with its traceback."""
    out = Outcome(started_at=iso_z(now or utc_now()))
    if simulate_failure:
        stages = [("simulated", _fail), *stages]
    for name, stage in stages:
        try:
            result = stage()
        except Exception:
            out.status = "failed"
            out.stage = name
            out.title = f"Weekly refresh failed: {name}"
            out.detail = traceback.format_exc()
            break
        if name == "fetch":
            out.new_snapshots = [r.path for r in result.added]
            out.revisions = [f"{old.path} -> {new.path}" for old, new in result.revisions]
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "outcome.json").write_text(json.dumps(out.__dict__, indent=2) + "\n")
    (reports / "issue.md").write_text(out.issue_body() if out.status == "failed" else "")
    return out


def _fail() -> None:
    raise RuntimeError("simulated failure (workflow_dispatch input), no data touched")
