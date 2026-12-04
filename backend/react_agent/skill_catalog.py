"""Local, read-only discovery of Pisces procedures and pinned OceanMind references."""
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2] / "skills"
CATALOG = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
ROWS = CATALOG["skills"]
CATEGORIES = CATALOG["categories"]


def analysis_entries():
    for row in ROWS:
        entry = row.get("entry", {})
        if row["source"] == "Pisces" and row["status"] in {"已接入", "已验证"} and entry.get("tool") == "load_analysis_skill":
            for key in [entry, *row.get("legacy_entries", [])]:
                yield (key["name"], key.get("topic")), row


LOADABLE = dict(analysis_entries())


class SearchSkills(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(max_length=250, description="技能 ID、名称、别名或关键词；按分类浏览时可传空串。")
    category: Literal[tuple(CATEGORIES)] | None = None
    include_reference: bool = False


class ListSkills(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include_reference: bool = False


def list_skills(include_reference=False):
    return {"skills": [
        {"id": row["id"], "name": row["name"], "description": f"{row['question']}，产出{row['output']}。",
         "status": row["status"]}
        for row in ROWS if include_reference or row["source"] == "Pisces"
    ]}


def normalize(text):
    return " ".join(re.sub(r"[-_]", " ", text.casefold()).split())


def search_skills(query, category=None, include_reference=False):
    query = normalize(query)
    candidates = []
    for row in ROWS:
        if category and row["category"] != category:
            continue
        terms = [row["id"], row["name"], *row["keywords"]]
        terms.extend(entry["topic"] for entry in row.get("legacy_entries", []) if entry.get("topic"))
        score = 1 if category and not query else 0
        for term in map(normalize, terms):
            if not query:
                break
            if term == query:
                score = max(score, 1000)
            elif term in query or query in term:
                score = max(score, min(len(term), len(query)))
        if score:
            candidates.append((-score, row["source"] != "Pisces", row["id"], row))
    ranked = [row for *_, row in sorted(candidates)]
    selected = ranked if include_reference else [row for row in ranked if row["source"] == "Pisces"]
    matches = []
    for row in selected[:5]:
        summary = {k: row[k] for k in ("id", "name", "category", "source", "status", "question", "data", "output")}
        for k in ("entry", "reference_path", "url", "verification", "adaptations"):
            if k in row:
                summary[k] = row[k]
        if row["source"] == "OceanMind":
            summary["local_adaptations"] = [
                {"id": local["id"], "scope": link["scope"]} for local in ROWS
                for link in local.get("adaptations", []) if link["id"] == row["id"]
            ]
        matches.append(summary)
    result = {"matches": matches}
    if ranked and not selected:
        result["notice"] = "匹配方法仅参考。可用 include_reference=true 查看上游方法与适配范围。"
    return result
