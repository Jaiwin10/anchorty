"""What a build has already finished, on disk, so a stopped or killed build continues instead of starting over.

`Checkpoints` holds one JSON value per stage. Each is stored with a fingerprint of the inputs it was made from and is
ignored once those inputs change. `CaseLedger` holds every graded answer, keyed by the exact agent definition and
question, so an interrupted test pass only asks the questions that are still missing.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from anchorty.schemas.evals import CaseResult, EvalCase
from anchorty.utils.jsonx import stable_hash


class Checkpoints:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        return self.root / f"{key}.json"

    def get(self, key: str, fingerprint: str = "") -> Any | None:
        try:
            saved = json.loads(self._path(key).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return saved["value"] if saved.get("fingerprint") == fingerprint else None

    def put(self, key: str, value: Any, fingerprint: str = "") -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self._path(key)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"fingerprint": fingerprint, "value": value}, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(tmp, path)  # a kill mid-write leaves the previous checkpoint, never half of one


class CaseLedger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._rows: dict[str, dict] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                    self._rows[row["key"]] = row["result"]
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue  # the process died while appending this line; the question is simply asked again

    @staticmethod
    def _key(def_hash: str, case: EvalCase) -> str:
        return stable_hash([def_hash, case.model_dump(exclude={"verification", "generated_by"})])

    def get(self, def_hash: str, case: EvalCase) -> CaseResult | None:
        row = self._rows.get(self._key(def_hash, case))
        return CaseResult.model_validate(row) if row else None

    def put(self, def_hash: str, case: EvalCase, result: CaseResult) -> None:
        key, value = self._key(def_hash, case), result.model_dump(mode="json")
        with self._lock:
            self._rows[key] = value
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write("\n" if self._needs_newline() else "")
                fh.write(json.dumps({"key": key, "result": value}, ensure_ascii=False) + "\n")

    def _needs_newline(self) -> bool:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return False
        with self.path.open("rb") as fh:
            fh.seek(-1, os.SEEK_END)
            return fh.read(1) != b"\n"
