"""Structured user intent and backend-owned decisions for data workflows."""

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from backend.rag.ocean_rag import exact_claim

from .ocean_analysis import AnalyzeOceanGrid, GridMode

StandardField = Literal["min_valid_area_fraction", "threshold.operator", "threshold.value",
                        "threshold.min_samples", "threshold.min_duration_hours", "threshold.min_region_coverage"]


class StrictWorkflow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class StandardRequest(StrictWorkflow):
    document: str = Field(min_length=1, max_length=240)
    quote: str = Field(min_length=1, max_length=500)
    fields: list[StandardField] = Field(default_factory=list, max_length=6)

    def requested_by(self, messages):
        # Bind only an affirmative instruction copied from the user, never document prose.
        return (self.document in self.quote
                and re.match(r"^(?:请)?(?:按照|按|依据|依照|采用|遵循|使用|用|follow |apply |use |according to )",
                             self.quote, re.I)
                and not re.search(r"不要|不按|不用|不采用|仅供参考|只参考|吗[？?]?$|\bnot\b", self.quote, re.I)
                and any(re.search(r"(?:^|[。；;，,\n])\s*(?:请)?" + re.escape(self.quote), message)
                        for message in messages))


class Intent(StrictWorkflow):
    operation: Literal["general", "knowledge", "document_data", "grid", "compose", "report", "clarify"]
    grid_mode: GridMode | None = None
    arguments: dict[str, JsonValue] = Field(default_factory=dict)
    proposal: bool = False
    html_report: bool = False
    formats: list[Literal["png", "csv", "json"]] = Field(default_factory=list, max_length=3)
    knowledge_query: str | None = Field(default=None, min_length=1, max_length=2000)
    product: str | None = Field(default=None, max_length=120)
    standard: StandardRequest | None = None
    question: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_operation(self):
        if (self.operation == "grid") != (self.grid_mode is not None):
            raise ValueError("网格任务须指定 grid_mode。")
        if self.operation == "clarify" and not self.question:
            raise ValueError("请提出一个明确的补问。")
        if self.standard and self.operation != "grid":
            raise ValueError("可自动绑定的标准参数须对应内置网格任务。")
        if self.standard and self.grid_mode == "threshold" and not self.standard.fields:
            self.standard.fields = ["threshold.value", "threshold.operator"]
        if self.standard and len(set(self.standard.fields)) != len(self.standard.fields):
            raise ValueError("标准参数字段不能重复。")
        if self.proposal:
            self.operation = "compose"
            self.grid_mode = None
            self.arguments = {}
            self.standard = None
        return self


class GridResolution(StrictWorkflow):
    arguments: dict[str, JsonValue] | None = None
    question: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def one_result(self):
        if (self.arguments is None) == (self.question is None):
            raise ValueError("请提交补全的参数或一个补问。")
        return self


def grid_selection(arguments, filenames, refs):
    files = arguments.get("files", [])
    ids = arguments.get("input_ref_ids", [])
    if not isinstance(files, list) or not isinstance(ids, list):
        return {}, "请指定要分析的 NetCDF 文件。"
    if any(not isinstance(name, str) or name not in filenames for name in files) or any(
            not isinstance(ref, str) or ref not in refs for ref in ids):
        return {}, "指定的文件或历史引用不可用，请确认要分析的 NetCDF 文件。"
    if not (files or ids):
        available = [name for name in filenames if name.lower().endswith((".nc", ".nc4"))]
        if len(available) == 1:
            files = available
        elif available:
            return {}, "请选择要分析的 NetCDF 文件：" + "、".join(available)
        else:
            return {}, "请上传 NetCDF 文件，或指定同一会话内要复用的文件。"
    return {"files": list(dict.fromkeys(files)), "input_ref_ids": list(dict.fromkeys(ids))}, None


def inspect_rows(observation):
    rows = []
    for line in observation["result"].get("stdout", "").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("variables"), dict):
            rows.append(row)
    return rows


def grid_arguments(mode, arguments, selection, bindings):
    argument_fields = AnalyzeOceanGrid.model_fields.keys() - {"mode", "files", "input_ref_ids"}
    params = {key: value for key, value in arguments.items() if key in argument_fields}
    for binding in bindings:
        parent, _, key = binding["field"].rpartition(".")
        if parent:
            nested = params.get(parent)
            params[parent] = {**(nested if isinstance(nested, dict) else {}), key: binding["value"]}
        else:
            params[key] = binding["value"]
    return {"mode": mode, **params, **selection}


def next_plan_step(plan):
    entries = {entry["spec"]["id"]: entry for entry in plan["steps"]}
    if any(entry["status"] == "failed" for entry in entries.values()):
        return None
    return next((entry["spec"] for entry in entries.values()
                 if entry["status"] == "pending"
                 and all(entries[dep]["status"] == "succeeded" for dep in entry["spec"]["depends_on"])), None)


class StandardLookup(StrictWorkflow):
    document: str
    fields: list[StandardField]
    variable: str | None = None
    units: str | None = None


def standard_for_grid(standard, arguments, inspected):
    # Dataset attributes are the authority on actual variables and units.
    variable = arguments.get("variable")
    variable = variable if isinstance(variable, str) else None
    units = {row["variables"].get(variable) for row in inspect_rows(inspected)} if variable else set()
    return {"document": standard.document, "fields": standard.fields,
            "variable": variable, "units": next(iter(units)) if len(units) == 1 else None}


def standard_bindings(records, fields, variable, units):
    bindings, sources = [], []
    for field in fields:
        matching = []
        for record, source in records:
            if record["field"] != field:
                continue
            if record.get("variable") and record["variable"] != variable:
                continue
            if field.startswith("threshold.") and (not variable or record.get("variable") != variable):
                continue
            if field == "threshold.value" and (not units or record.get("units") != units):
                continue
            try:
                value = record["value"]
                if field == "threshold.operator":
                    if value not in (">", ">=", "<", "<="):
                        continue
                else:
                    if type(value) not in (str, int, float):
                        continue
                    value = float(value)
                    if field == "threshold.min_samples":
                        if not value.is_integer():
                            continue
                        value = int(value)
                    if not -float("inf") < value < float("inf"):
                        continue
                matching.append((value, source))
            except (ValueError, TypeError, OverflowError):
                continue
        if len(matching) != 1:
            return {"status": "no_match", "sources": [], "bindings": []}
        value, source = matching[0]
        bindings.append({"field": field, "value": value, "chunk_id": source["chunk_id"],
                         "document_version": source["document_version"], "location": source["location"]})
        if source not in sources:
            sources.append(source)
    return {"status": "matched", "sources": sources, "bindings": bindings}


def exact_knowledge_answer(observations):
    lookup = next((item for item in reversed(observations)
                   if item["tool"] == "search_ocean_knowledge" and item["status"] == "succeeded"), None)
    if not lookup:
        return None
    result = lookup["result"]
    requests = result.get("requests", [])
    if not requests or not all(group.get("exact") and group.get("evidence_ids") for group in requests):
        return None
    chunk_ids = set().union(*(set(group["evidence_ids"]) for group in requests))
    sources = [source for source in result["sources"] if source["chunk_id"] in chunk_ids
               and source.get("fields")]
    if {source["chunk_id"] for source in sources} != chunk_ids:
        return None
    return ("\n\n".join(exact_claim(source["source_id"], source)["text"] for source in sources),
            [source["source_id"] for source in sources])
