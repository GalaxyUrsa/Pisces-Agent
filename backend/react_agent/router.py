"""The structured routing contract for a fresh analysis task."""
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


@lru_cache
def prompt(name):
    return (Path(__file__).with_name("prompts") / f"{name}.md").read_text(encoding="utf-8")


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    mode: Literal["DIRECT", "PLAN"]
    task_type: str = Field(min_length=1, max_length=80)
    complexity: Literal["low", "medium", "high"]
    reason: str = Field(min_length=1, max_length=400)
    requires_tools: bool
    requires_skill: bool
    requires_clarification: bool
    missing_information: list[str] = Field(max_length=12)
    expected_deliverables: list[str] = Field(max_length=12)


def proposal_only(goal):
    if re.search(r"先.{0,18}(?:方案|计划).{0,14}(?:再|然后).{0,12}(?:执行|计算|分析)|(?:then|and) (?:execute|run|implement)", goal, re.I):
        return False
    return bool(re.search(
        r"(?:只|仅|先).{0,12}(?:方案|计划)|(?:暂不|无需|不要|不用|不必)(?:实际)?(?:执行|计算|运行)"
        r"|(?:制定|拟定|设计|给.{0,4})(?:一个|一份|个)?(?:研究|分析|实验)(?:方案|计划)[。！!\s]*$"
        r"|(?:only|just).{0,25}(?:plan|proposal)|(?:without|do not) (?:executing|running|execute|run)", goal, re.I,
    ))


def needs_analysis_before_report(goal):
    """Keep ordinary reporting on its endpoint, and send explicit compute-and-report requests to analysis."""
    operation = r"(?:计算|算|重算|重新分析|新分析|提取|绘制|对齐|构建|识别|检测|诊断|比较|对比|分析)"
    report = r"(?:报告|短摘要|完整分析)"
    return bool(re.search(
        rf"(?:{operation}[^。！？]{{0,160}}?(?:，|,)?(?:再|然后|之后).{{0,20}}?{report}|"
        rf"先(?:[，,\s])?(?:用[^。！？]{{0,240}}?)?{operation}.{{0,360}}?(?:再|然后|之后).{{0,25}}?{report}"
        rf"|(?:请)?{operation}.{{0,120}}?(?:并|后|并且|以及).{{0,12}}?(?:生成|出具|导出|提交|写|给).{{0,12}}?{report}"
        rf"|(?:再|然后|之后).{{0,14}}?{operation}.{{0,180}}?(?:再|并).{{0,20}}?{report})",
        goal, re.S,
    ))
