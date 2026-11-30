TEMPERATURE_TYPES = {
    "sea_water_temperature": "in_situ",
    "sea_water_potential_temperature": "potential_at_zero",
    "sea_water_conservative_temperature": "conservative",
}
SALINITY_TYPES = {
    "sea_water_practical_salinity": "practical",
    "sea_water_absolute_salinity": "absolute",
}
SPEED_UNITS = {"m/s": "m/s", "ms-1": "m/s", "cms-1": "cm/s", "cm/s": "cm/s"}
TEMP_UNITS = dict.fromkeys(
    ("degc", "degree_c", "degrees_c", "degree_celsius", "degrees_celsius", "celsius", "°c"), "degC"
) | {"k": "K", "kelvin": "K"}
SALT_UNITS = {"1": "1", "psu": "1", "pss-78": "1", "g/kg": "g/kg", "gkg-1": "g/kg", "kg/kg": "kg/kg", "kgkg-1": "kg/kg"}
VERTICAL_UNITS = {"m": "m", "meter": "m", "metre": "m", "meters": "m", "metres": "m",
                  "dbar": "dbar", "decibar": "dbar", "pa": "Pa"}


def unit_key(units):
    return str(units or "").strip().lower().replace(" ", "").replace("^", "")


def declared_unit(array, accepted):
    value = unit_key(array.attrs.get("units")) if array is not None else ""
    if value and value not in accepted:
        raise ValueError(f"变量 {array.name} 的文件单位 {array.attrs['units']} 暂无法转换")
    return accepted.get(value)


def choose(declared, confirmed, label, missing):
    if declared and confirmed and declared != confirmed:
        raise ValueError(f"{label}的确认值与文件声明冲突")
    value = declared or confirmed
    if not value:
        missing.append(label)
    return value


def read_variable(data, name):
    if name not in data.data_vars:
        raise ValueError(f"文件中没有变量 {name}，可用变量：{list(data.data_vars)}")
    return data[name]


def aligned(array, other, *, broadcast=False):
    if (not broadcast and set(array.dims) != set(other.dims)) or not set(other.dims) <= set(array.dims):
        raise ValueError("派生量输入的时间、层位或网格维度不一致")
    try:
        xr.align(array, other, join="exact", copy=False)
    except ValueError as error:
        raise ValueError("派生量输入的时间、层位或网格坐标不一致") from error


def prepare_current(data, options):
    east, north = options["eastward"], options["northward"]
    u, v = read_variable(data, east), read_variable(data, north)
    if east == north:
        raise ValueError("东西、南北流速须为不同分量")
    aligned(u, v)
    missing = []
    units = []
    for array, direction, alias in ((u, "eastward", "uo"), (v, "northward", "vo")):
        standard = array.attrs.get("standard_name")
        if (standard and standard != f"{direction}_sea_water_velocity") or (
            not standard and array.name != alias and not options.get("directions_confirmed")
        ):
            raise ValueError(f"请确认并选择文件中地理{direction}流速分量，变量 {array.name} 的方向未得到验证")
        declared = declared_unit(array, SPEED_UNITS)
        units.append(choose(declared, options.get("confirmed_units") if not declared else None,
                            f"{array.name} 流速单位或共同原始尺度", missing))
    if missing:
        raise ValueError("请确认：" + "、".join(missing))
    if "same_raw_scale" in units and units[0] != units[1]:
        raise ValueError("流速分量中已有物理单位，请确认另一分量的物理单位")
    scales = tuple(.01 if unit == "cm/s" else 1 for unit in units)
    return (u, v), {
        "method": "逐格流速大小 hypot(u,v)；区域平均矢量按两分量分别加权",
        "variables": [east, north], "input_units": units,
        "confirmed_units": options.get("confirmed_units"),
        "directions_confirmed": options.get("directions_confirmed", False),
        "units": None if units[0] == "same_raw_scale" else "m/s",
    }, scales


def prepare_sound(data, options):
    temp = read_variable(data, options["temperature"])
    salt = read_variable(data, options["salinity"])
    aligned(temp, salt)
    vertical = data.get(options["pressure"]) if options.get("pressure") else temp.coords.get("depth")
    if options.get("pressure") and vertical is None:
        raise ValueError("文件中没有所选海压变量")
    if vertical is not None:
        aligned(temp, vertical, broadcast=True)
    missing = []
    temp_type = choose(TEMPERATURE_TYPES.get(temp.attrs.get("standard_name")), options.get("temperature_type"),
                       "温度类型（原位温、零海压参考位温或保守温度）", missing)
    temp_unit = choose(declared_unit(temp, TEMP_UNITS), options.get("temperature_units"),
                       "温度单位（摄氏度或 K）", missing)
    salt_type = choose(SALINITY_TYPES.get(salt.attrs.get("standard_name")), options.get("salinity_type"),
                       "盐度类型（实用盐度或绝对盐度）", missing)
    salt_unit = choose(declared_unit(salt, SALT_UNITS), options.get("salinity_units"),
                       "盐度单位（无量纲、g/kg 或 kg/kg）", missing)
    vertical_attrs = vertical.attrs if vertical is not None else {}
    vertical_unit = choose(declared_unit(vertical, VERTICAL_UNITS),
                           options.get("vertical_units"), "垂向单位（m、dbar 或 Pa）", missing)
    positive = None
    if not options.get("pressure") and vertical_unit not in {"dbar", "Pa"}:
        declared = vertical_attrs.get("positive")
        if declared is None and vertical_attrs.get("standard_name") == "depth":
            declared = "down"
        positive = choose(declared, options.get("depth_positive"), "深度正方向（up 或 down）", missing)
    if vertical is None:
        missing.append("有海面基准的深度坐标或海压变量")
    if missing:
        raise ValueError("声速推算缺少以下条件，请一次确认：" + "、".join(missing))
    if ((salt_type == "practical") != (salt_unit == "1")):
        raise ValueError("实用盐度须为无量纲；绝对盐度须为质量分数")
    ref = temp.attrs.get("reference_pressure", 0)
    if temp_type == "potential_at_zero" and str(ref) not in {"0", "0.0"}:
        raise ValueError("该位温的参考海压非零或不明确，无法按零海压参考位温转换")
    if options.get("pressure") and vertical_unit == "m":
        raise ValueError("海压变量须使用 dbar 或 Pa")
    if vertical_unit == "m" and (positive not in {"up", "down"} or
                                 vertical_attrs.get("standard_name") not in {None, "depth", "height"}):
        raise ValueError("声速需要以海面为基准、正方向明确的米制垂向坐标")
    if vertical_unit in {"dbar", "Pa"} and vertical_attrs.get("standard_name") not in {None, "sea_water_pressure"}:
        raise ValueError("声速需要海压（相对海面），请核对所选压力的基准")
    return (temp, salt, vertical), {
        "method": "TEOS-10 推算（GSW 75 项表达式，适用范围外格点留空）",
        "variables": [temp.name, salt.name, vertical.name], "units": "m/s",
        "temperature_type": temp_type, "temperature_units": temp_unit,
        "salinity_type": salt_type, "salinity_units": salt_unit,
        "vertical_units": vertical_unit, "depth_positive": positive,
        "pressure_source": "由深度和纬度计算" if vertical_unit == "m" else "文件海压",
        "confirmed_metadata": {key: value for key, value in options.items()
                               if key not in {"temperature", "salinity", "pressure"} and value is not None},
    }, ()


def sound_field(temperature, salinity, vertical, lat, lon, recipe):
    import gsw

    t = temperature - 273.15 if recipe["temperature_units"] == "K" else temperature
    salt = np.where(salinity >= 0, salinity, np.nan)
    p = vertical
    if recipe["vertical_units"] == "m":
        height = -vertical if recipe["depth_positive"] == "down" else vertical
        p = gsw.p_from_z(height, lat)
    elif recipe["vertical_units"] == "Pa":
        p = vertical / 10_000
    p = np.where(p >= 0, p, np.nan)
    if recipe["salinity_type"] == "practical":
        sa = gsw.SA_from_SP(salt, p, lon % 360, lat)
    else:
        sa = salt * (1000 if recipe["salinity_units"] == "kg/kg" else 1)
    ct = t
    if recipe["temperature_type"] == "potential_at_zero":
        ct = gsw.CT_from_pt(sa, t)
    elif recipe["temperature_type"] == "in_situ":
        ct = gsw.CT_from_t(sa, t, p)
    valid = (gsw.infunnel(sa, ct, p) == 1) & np.isfinite(sa) & np.isfinite(ct) & np.isfinite(p)
    return np.where(valid, gsw.sound_speed(sa, ct, p), np.nan)
