from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from hosted import new_agent, service, worker  # noqa: E402, F401 - fixtures

from anchorty.config import Settings  # noqa: E402
from anchorty.llm.client import LLMClient  # noqa: E402
from anchorty.persistence.store import Store  # noqa: E402

LEAVE = """ANNUAL LEAVE POLICY

1. Entitlement
All shore staff receive 24 days of paid annual leave per calendar year. Leave accrues at 2 days per completed month of service.

2. Carry forward
Employees may carry forward up to 5 unused days into the next year. Carried days expire on 31 March.

3. Sick leave
Shore staff are entitled to 10 days of paid sick leave per year. A medical certificate is required for absences longer than 2 consecutive days.
"""

HANDBOOK = """EMPLOYEE HANDBOOK - BENEFITS AND PAY

Payroll
Salaries are paid on the 25th day of each month by bank transfer. If the 25th falls on a weekend, payment is made on the preceding Friday.

Annual leave summary
The handbook states that shore staff receive 22 days of annual leave per year, subject to the leave policy.

Parental leave
Primary caregivers receive 16 weeks of paid parental leave after 12 months of continuous service.
"""

ALLOWANCES = "allowance,amount_usd,frequency\nMeal allowance,12,daily\nTravel allowance,350,monthly\nRemote work stipend,60,monthly\n"


@pytest.fixture
def hr_docs(tmp_path: Path) -> Path:
    d = tmp_path / "docs"
    d.mkdir()
    (d / "leave_policy.txt").write_text(LEAVE)
    (d / "employee_handbook.md").write_text(HANDBOOK)
    (d / "allowances.csv").write_text(ALLOWANCES)
    return d


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data", embedder="hashing", vector_backend="numpy", min_eval_cases=20,
        run_token_budget=5_000_000, llm_cache=False, default_chunk_size=400, default_chunk_overlap=60,
    )


@pytest.fixture
def store(settings: Settings) -> Store:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return Store(settings.db_path)


@pytest.fixture
def sim_client(settings: Settings, store: Store) -> LLMClient:
    from simulator import build_simulator

    fp = build_simulator()
    routes = {r: [("fake", f"sim-{r}")] for r in ("generator", "agent", "judge")}
    return LLMClient(settings=settings, store=store, providers={"fake": fp}, role_models=routes)
