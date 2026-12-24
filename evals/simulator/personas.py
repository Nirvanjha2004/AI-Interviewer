from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Optional

import yaml

from evals.models import Persona

PERSONA_DIR = Path(__file__).resolve().parent.parent / "personas"


def load_personas(
    persona_dir: Path = PERSONA_DIR,
    ids: Optional[Iterable[str]] = None,
    categories: Optional[Iterable[str]] = None,
) -> List[Persona]:
    raw = yaml.safe_load((persona_dir / "catalog.yaml").read_text(encoding="utf-8"))
    wanted_ids = set(ids or [])
    wanted_cats = set(categories or [])
    personas: List[Persona] = []
    for item in raw["personas"]:
        if wanted_ids and item["id"] not in wanted_ids:
            continue
        if wanted_cats and item["category"] not in wanted_cats:
            continue
        personas.append(
            Persona(
                id=item["id"],
                category=item["category"],
                resume_text=(persona_dir / "resumes" / item["resume"]).read_text(encoding="utf-8"),
                jd_text=(persona_dir / "jds" / item["jd"]).read_text(encoding="utf-8"),
                style=item["style"],
                variant=int(item.get("variant", 0)),
                injections={int(k): v for k, v in (item.get("injections") or {}).items()},
                barge_in_on_turn=item.get("barge_in_on_turn"),
                noise=item.get("noise", "clean"),
            )
        )
    return personas


def smoke_subset(personas: List[Persona], per_category: int = 2) -> List[Persona]:
    """A small, category-balanced slice for fast local checks."""
    seen: dict[str, int] = {}
    chosen: List[Persona] = []
    for p in personas:
        if seen.get(p.category, 0) < per_category:
            seen[p.category] = seen.get(p.category, 0) + 1
            chosen.append(p)
    return chosen
