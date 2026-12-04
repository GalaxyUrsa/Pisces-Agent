from datetime import date
from inspect import getsource
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .capabilities import ToolError
from .data_formats import netcdf_engine
from .local_inputs import resolve_local_path
from .skill_catalog import LOADABLE, ROOT
from .sandbox import MAX_INPUT, run_python

SKILL = Path(__file__).resolve().parents[2] / "skills" / "ocean-spatiotemporal"
THRESHOLD_SKILL = SKILL.with_name("ocean-threshold-events")
DateText = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
VariableName = Annotated[str, Field(min_length=1, max_length=80)]
FORMAT_SOURCE = Path(__file__).with_name("data_formats.py")


class InspectNumpy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[str] = Field(default_factory=list, max_length=10)
    input_ref_ids: list[str] = Field(default_factory=list, max_length=10)
    offset: int = Field(default=0, ge=0, le=511, description="NPZ 的数组键每页 8 个，使用 next_offset 查看后续键。")


def inspect_numpy(*, files, offset, uploads, local_files, references, file_limit, byte_limit):
    uploads = uploads or {}
    local_files = local_files or {}
    names = list(dict.fromkeys(files))
    if not (names or references) or any(name not in (uploads.keys() | local_files.keys()) for name in names):
        raise ToolError("请选择本轮或历史中已授权的 NPY、NPZ 文件。", "UNKNOWN_INPUT_REF")
    from .data_formats import NUMPY_SUFFIXES

    labels = [*names, *(name for name, _ in references.values())]
    if len(labels) > 10 or any(Path(name).suffix.lower() not in NUMPY_SUFFIXES for name in labels):
        raise ToolError("请选择最多 10 份 NPY 或 NPZ 文件。", "INVALID_ARGUMENTS")
    code = FORMAT_SOURCE.read_text(encoding="utf-8") + """
import json

offset = input_data["offset"]
for name, path in (*input_files.items(), *((input_data["refs"][ref], path) for ref, path in input_refs.items())):
    suffix = Path(name).suffix.lower()
    arrays = numpy_metadata(path, suffix)
    if suffix == ".npy":
        print(json.dumps({"file": name, **arrays}, ensure_ascii=False))
    else:
        page = dict(list(arrays.items())[offset:offset + 8])
        print(json.dumps({"file": name, "keys": list(page), "arrays": page, "array_count": len(arrays),
                          "next_offset": offset + 8 if offset + 8 < len(arrays) else None}, ensure_ascii=False))
"""
    return run_python(code, {"offset": offset, "refs": {ref: entry[0] for ref, entry in references.items()}},
                      uploads={name: uploads[name] for name in names if name in uploads},
                      local_files={name: local_files[name] for name in names if name in local_files},
                      references=references, file_limit=file_limit, byte_limit=byte_limit)


class LoadAnalysisSkill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Literal[tuple(sorted({name for name, _ in LOADABLE}))]
    topic: Literal[tuple(sorted({topic for _, topic in LOADABLE if topic}))] | None = None

    @model_validator(mode="after")
    def valid_topic(self):
        if (self.name, self.topic) not in LOADABLE:
            raise ValueError("专题与海洋分析技能不匹配")
        return self


class Region(BaseModel):
    model_config = ConfigDict(extra="forbid")
    west: float = Field(ge=-180, le=360)
    east: float = Field(ge=-180, le=360)
    south: float = Field(ge=-90, le=90)
    north: float = Field(ge=-90, le=90)
    name: str = Field(default="", max_length=80)

    @model_validator(mode="after")
    def valid_bounds(self):
        if self.south >= self.north or self.west == self.east or abs(self.east - self.west) > 360:
            raise ValueError("区域须有有效的经纬度范围")
        return self


class CurrentComponents(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eastward: str
    northward: str
    confirmed_units: Literal["m/s", "cm/s", "same_raw_scale"] | None = None
    directions_confirmed: bool = False


class SoundSpeedInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    temperature: str
    salinity: str
    pressure: str | None = Field(default=None, description="文件中的海压变量。省略时由垂向坐标取海压或按深度计算。")
    temperature_type: Literal["in_situ", "potential_at_zero", "conservative"] | None = None
    temperature_units: Literal["degC", "K"] | None = None
    salinity_type: Literal["practical", "absolute"] | None = None
    salinity_units: Literal["1", "g/kg", "kg/kg"] | None = None
    vertical_units: Literal["m", "dbar", "Pa"] | None = None
    depth_positive: Literal["up", "down"] | None = None


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")
    axis: Literal["latitude", "longitude"]
    coordinate: float = Field(ge=-180, le=360)


class AreaGate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: Literal["area_km2", "fraction"]
    operator: Literal[">", ">="]
    value: float = Field(ge=0, allow_inf_nan=False, description="面积用 km²，比例用 0–1。")

    @model_validator(mode="after")
    def valid_fraction(self):
        if self.metric == "fraction" and self.value > 1:
            raise ValueError("面积比例须在 0 到 1 之间")
        return self


class Threshold(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operator: Literal[">", ">=", "<", "<="]
    value: float | None = Field(default=None, allow_inf_nan=False)
    percentile: float | None = Field(default=None, gt=0, lt=100)
    units: str | None = Field(default=None, description="文件或用户已确认的阈值单位。比较原始数值时省略。")
    units_confirmed: bool = Field(default=False, description="文件无单位时，仅由用户明确确认数据采用该阈值单位。")
    point: tuple[float, float] | None = Field(default=None, description="事件位置 [经度, 纬度]。未指定格点或面积门槛时用区域均值。")
    area_gate: AreaGate | None = Field(default=None, description="按空间超限面积或比例判定事件。与 point 互斥。")
    min_region_coverage: float | None = Field(default=None, ge=0, le=1,
                                              description="区域事件的最低有效覆盖率，分母为选区全部格点面积。")
    min_samples: int = Field(default=1, ge=1, description="事件须满足的最少连续超限采样数。")
    min_duration_hours: float | None = Field(default=None, gt=0, allow_inf_nan=False,
                                              description="事件最短时长，须有连续的文件时间边界。")
    cadence_hours: float | None = Field(default=None, gt=0, allow_inf_nan=False,
                                       description="已知的预期采样间隔。省略时仅从规则时间轴推断。")

    @model_validator(mode="after")
    def valid_threshold(self):
        if (self.value is None) == (self.percentile is None):
            raise ValueError("请给一个固定阈值或样本内百分位")
        if self.point and not (-180 <= self.point[0] <= 360 and -90 <= self.point[1] <= 90):
            raise ValueError("事件点须提供有效的经纬度")
        if self.point is not None and (self.area_gate is not None or self.min_region_coverage is not None):
            raise ValueError("格点事件不使用区域面积或覆盖率门槛")
        return self


GridMode = Literal["inspect", "overview", "map", "time_series", "compare", "profile", "change", "section", "threshold"]


class AnalyzeOceanGrid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: GridMode
    files: list[str] = Field(default_factory=list, max_length=10)
    input_ref_ids: list[str] = Field(default_factory=list, max_length=10)
    variable: VariableName | None = None
    variables: list[VariableName] = Field(
        default_factory=list, max_length=8,
        description="时序或剖面可指定多个原始变量。时序全部省略时自动选共同海洋要素。",
    )
    current: CurrentComponents | None = None
    sound_speed: SoundSpeedInputs | None = None
    regions: list[Region] = Field(default_factory=list, max_length=2)
    split_latitude: bool = Field(default=False, description="将唯一矩形区域按中间纬度分南北。A 为南，B 为北。")
    comparison_layout: Literal["triptych", "overlay"] = Field(
        default="triptych", description="双区时序或剖面默认三栏。用户明确要叠画时用 overlay。")
    dates: list[DateText] = Field(default_factory=list, max_length=100)
    start: DateText | None = None
    end: DateText | None = None
    daily_mean_confirmed: bool = Field(default=False, description="仅在用户确认变量为逐日均值时设置。")
    min_valid_area_fraction: float | None = Field(default=None, ge=0, le=1,
                                                  description="双区比较的最低有效面积比例，两区须分别达到。")
    depth: float | None = Field(default=None, allow_inf_nan=False)
    depth_coordinate_confirmed: bool = False
    profile_depths: list[float] = Field(default_factory=list, max_length=2, description="指定两个层位时使用。")
    section: Section | None = None
    threshold: Threshold | None = None

    @model_validator(mode="after")
    def valid_request(self):
        if not (self.files or self.input_ref_ids):
            raise ValueError("请选定本轮或历史 NetCDF 文件")
        if self.mode == "inspect":
            return self
        selected = sum(value is not None for value in (self.variable, self.current, self.sound_speed))
        if self.variables and (self.mode not in {"time_series", "profile"} or selected or
                               len(set(self.variables)) != len(self.variables)):
            raise ValueError("variables 只用于时序或剖面，须为互不重复的变量名")
        if selected > 1 or (not selected and not self.variables and self.mode != "time_series"):
            raise ValueError("请指定一个文件变量，或选择 current / sound_speed 派生量")
        if self.split_latitude and (self.mode not in {"compare", "profile"} or len(self.regions) != 1):
            raise ValueError("按中间纬度分区需要一个区域和区域对比或剖面模式")
        if self.mode == "compare" and len(self.regions) != 2 and not self.split_latitude:
            raise ValueError("区域对比需要 A、B 两个区域")
        if self.min_valid_area_fraction is not None and not (len(self.regions) == 2 or self.split_latitude):
            raise ValueError("最低有效面积比例用于双区域对比")
        if self.mode not in {"compare", "profile"} and len(self.regions) > 1:
            raise ValueError("此分析模式最多指定一个区域")
        if self.mode in {"profile", "section"} and self.depth is not None:
            raise ValueError("垂向分析请省略 depth")
        if self.profile_depths and (self.mode != "profile" or len(set(self.profile_depths)) != 2):
            raise ValueError("指定两层时请在 profile 模式给两个不同的 profile_depths")
        if (self.mode == "section") != (self.section is not None):
            raise ValueError("section 模式须提供断面坐标")
        if (self.mode == "threshold") != (self.threshold is not None):
            raise ValueError("threshold 模式须提供阈值条件")
        for value in [*self.dates, self.start, self.end]:
            if value:
                date.fromisoformat(value)
        if (self.start and self.end and self.start > self.end) or (self.dates and (self.start or self.end)):
            raise ValueError("请选择日期列表，或使用起止日期")
        return self


def load_analysis_skill(name, topic=None):
    row = LOADABLE.get((name, topic))
    if row is None:
        raise ToolError("专题与海洋分析技能不匹配。", "INVALID_ARGUMENTS")
    try:
        path = ROOT / row["path"]
        instructions = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ToolError("海洋分析技能包无法读取。", "SKILL_UNAVAILABLE") from error
    return {"name": name, "instructions": instructions}


def analyze_ocean_grid(*, formats, references, local_files=None, uploads=None, file_limit, byte_limit, **options):
    uploads = uploads or {}
    local_files = local_files or {}
    files = []
    for selection in options["files"]:
        if selection in uploads or selection in local_files:
            files.append(selection)
            continue
        # The model may echo the user's path. It can only resolve to an existing authorization.
        path = Path(selection).expanduser()
        name = path.name
        authorized = local_files.get(name)
        try:
            matches = authorized is not None and resolve_local_path(path) == Path(authorized["path"])
        except (OSError, RuntimeError, ValueError):
            matches = False
        if not matches:
            raise ToolError("所选文件不在本轮已授权数据中，请使用 input_files 中的文件名。", "UNKNOWN_INPUT_REF")
        files.append(name)
    files = list(dict.fromkeys(files))
    options["reference_names"] = {key: value[0] for key, value in references.items()}
    options["files"] = files
    options["formats"] = formats
    try:
        scripts = SKILL / "scripts"
        mode = options["mode"]
        sources = [scripts / "diagnostics.py"]
        if mode == "threshold":
            sources.append(THRESHOLD_SKILL / "scripts" / "events.py")
        elif "png" in formats and mode not in {"change", "section", "inspect"}:
            sources.append(scripts / "grid_plots.py")
        if options.get("current") or options.get("sound_speed"):
            sources.insert(0, scripts / "derived.py")
        sources.append(scripts / "grid.py")
        code = "\n\n".join([getsource(netcdf_engine), *(source.read_text(encoding="utf-8") for source in sources)])
    except OSError as error:
        raise ToolError("海洋分析脚本无法读取。", "SKILL_UNAVAILABLE") from error
    # Full-depth TEOS-10 evaluation runs across all selected wet cells before reduction.
    budget = {"cpu_seconds": 45, "timeout": 55} if options["mode"] in {"profile", "section"} and options.get("sound_speed") else {}
    return run_python(code, options, uploads={name: uploads[name] for name in files if name in uploads},
                      local_files={name: local_files[name] for name in files if name in local_files},
                      references=references, file_limit=file_limit, byte_limit=byte_limit, code_limit=MAX_INPUT,
                      ocean_rules=True,
                      **budget)
