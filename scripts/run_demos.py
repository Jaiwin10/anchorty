"""Runs both demonstrations end to end, unattended, and exports their complete artifacts into demos/*/artifacts.

    python scripts/run_demos.py                 # both demos
    python scripts/run_demos.py hr_assistant    # one demo
    python scripts/run_demos.py --ablation      # also measure Undertow hardening (one extra eval pass each)

Exactly the path a reviewer exercises with an unseen brief: no answers are supplied, so every clarifying question is
resolved by its recorded default assumption, and requirements are auto-approved (unattended mode).
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from anchorty.pipeline import BuildOptions, Factory  # noqa: E402

DEMOS = ["hr_assistant", "procurement_assistant"]


def run(name: str, ablation: bool) -> bool:
    demo = ROOT / "demos" / name
    brief = (demo / "brief.txt").read_text(encoding="utf-8").strip()
    out = demo / "artifacts"
    if out.exists():
        shutil.rmtree(out)
    t0 = time.time()
    print(f"\n=== {name} ===\n{brief}\n")
    res = Factory().forge(brief, demo / "documents", BuildOptions(tournament=True, redteam=True, ablation=ablation, export_dir=out))
    took = f"{time.time() - t0:.0f}s"
    if res.final_score is None:
        print(f"{name}: {res.status} - {res.message} ({took}); see {out / 'quality_report.md'}")
        return False
    print(f"{name}: status={res.status} score={res.final_score:.3f} readiness={res.readiness} agent={res.agent_id} ({took})")
    return True


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    results = [run(n, ablation="--ablation" in sys.argv) for n in args or DEMOS]
    sys.exit(0 if all(results) else 1)
