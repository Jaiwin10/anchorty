"""Agent library import/export: bundles are <dir>/documents + <dir>/artifacts (as committed under demos/)."""

from __future__ import annotations

import shutil
import zipfile
from io import BytesIO
from pathlib import Path

from anchorty.config import Settings
from anchorty.persistence.store import Store
from anchorty.schemas.agent import AgentDefinition
from anchorty.schemas.evals import EvalRun
from anchorty.utils.jsonx import read_json


class BundleError(RuntimeError):
    pass


def import_bundle(bundle_dir: Path, settings: Settings, store: Store, origin: str = "imported") -> str:
    bundle_dir = Path(bundle_dir)
    def_path = bundle_dir / "artifacts" / "agent_definition.json"
    if not def_path.exists():
        raise BundleError(f"{bundle_dir} has no artifacts/agent_definition.json")
    if not (bundle_dir / "documents").is_dir():
        raise BundleError(f"{bundle_dir} has no documents/ folder")
    definition = AgentDefinition.model_validate(read_json(def_path))
    agent_id = definition.agent_id
    root = settings.agents_dir / agent_id
    if root.exists():
        shutil.rmtree(root / "artifacts", ignore_errors=True)
        shutil.rmtree(root / "documents", ignore_errors=True)
    shutil.copytree(bundle_dir / "documents", root / "documents")
    shutil.copytree(bundle_dir / "artifacts", root / "artifacts")
    (root / "index").mkdir(exist_ok=True)
    brief = ""
    req_path = root / "artifacts" / "requirements.json"
    if req_path.exists():
        brief = read_json(req_path).get("brief", "")
    store.upsert_agent(agent_id, definition.name, str(root), status="ready", brief=brief, origin=origin)
    sc_path = root / "artifacts" / "scorecard.json"
    score, readiness = None, None
    if sc_path.exists():
        sc = read_json(sc_path)
        score, readiness = sc.get("final_score"), sc.get("readiness", {}).get("status")
    store.update_agent(agent_id, current_version=definition.version, final_score=score, readiness=readiness)
    for p in sorted((root / "artifacts" / "definitions").glob("agent_definition.v*.json")):
        stem = p.stem.split(".v", 1)[1]
        if not stem.isdigit():
            continue
        v = int(stem)
        vscore = None
        for rp in (root / "artifacts" / "eval_results").glob("iteration_*.json"):
            run = EvalRun.model_validate(read_json(rp))
            if run.agent_version == v:
                vscore = run.score
        store.add_version(agent_id, v, str(p), read_json(p).get("meta", {}).get("change_summary", ""), vscore)
    return agent_id


def seed_demos(demos_dir: Path, settings: Settings, store: Store) -> list[str]:
    """Import committed demo agents into an empty library (used on first start, e.g. on Streamlit Cloud)."""
    existing = {a["id"] for a in store.list_agents()}
    imported = []
    for d in sorted(Path(demos_dir).iterdir()) if Path(demos_dir).is_dir() else []:
        def_path = d / "artifacts" / "agent_definition.json"
        if not def_path.exists():
            continue
        agent_id = read_json(def_path).get("agent_id")
        if agent_id in existing:
            continue
        imported.append(import_bundle(d, settings, store, origin="demo"))
    return imported


def import_bundle_zip(data: bytes, settings: Settings, store: Store, origin: str = "imported", max_bytes: int = 200_000_000) -> str:
    """Import a bundle produced by export_bundle_zip. Members must stay inside the bundle (no absolute paths, no '..')
    and the archive may not expand beyond max_bytes, so an uploaded zip cannot write outside its temporary folder."""
    import tempfile

    try:
        zf = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise BundleError("Not a zip archive") from exc
    with zf, tempfile.TemporaryDirectory(prefix="anchorty_import_") as tmp:
        total = 0
        for m in zf.infolist():
            p = Path(m.filename)
            if p.is_absolute() or ".." in p.parts or m.filename.startswith(("/", "\\")):
                raise BundleError(f"Unsafe path in archive: {m.filename}")
            total += m.file_size
            if total > max_bytes:
                raise BundleError("Archive expands beyond the size limit")
        zf.extractall(tmp)
        root = Path(tmp)
        if not (root / "artifacts").is_dir():  # tolerate a single wrapping folder
            subs = [d for d in root.iterdir() if d.is_dir()]
            if len(subs) == 1 and (subs[0] / "artifacts").is_dir():
                root = subs[0]
        return import_bundle(root, settings, store, origin=origin)


def export_bundle_zip(agent_root: Path) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for sub in ("documents", "artifacts"):
            for p in sorted((agent_root / sub).rglob("*")):
                if p.is_file():
                    zf.write(p, p.relative_to(agent_root))
    return buf.getvalue()
