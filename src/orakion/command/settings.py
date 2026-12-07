"""Preferências da interface (arquivo local ORAKION_HOME/ui.json). Sem dados de uso, sem coordenadas."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class UiSettings:
    orak_enabled: bool = True
    orak_height: int = 88  # 64–112 px (modo compacto)
    orak_collapsed: bool = False
    orak_reduced_motion: bool = False
    orak_suggestions_muted: bool = False

    @classmethod
    def load(cls, path: Path) -> UiSettings:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name: f.type for f in fields(cls)}
        s = cls(**{k: v for k, v in data.items() if k in known})
        s.orak_height = max(64, min(int(s.orak_height), 112))
        return s

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)

    def update(self, **kw) -> None:
        for k, v in kw.items():
            if hasattr(self, k):
                setattr(self, k, v)
