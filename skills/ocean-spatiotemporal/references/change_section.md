# 空间变化和垂直断面

- 对比默认在同一 PNG 左、中、右依次展示 A、B、差值。A、B 标注实际日期、海域名或边界、层位或断面位置。地图和断面的 A、B 共用色标，差值用以零为中心的对称色标。曲线的 A、B 共用数值刻度，差值标零线。用户要求叠画双区曲线时可在内置工具设置 `comparison_layout="overlay"`。
- 不同层的水平地图用同一日期、变量和经纬范围。用户说表层时读最浅层，用户明确给出原始深度坐标时按该坐标查值并标实际层位。两条剖面或断面相减前，检查变量、单位和垂向坐标可比；断面还需方向相同、沿线坐标可对齐。不同海域的原始格点没有对应关系时，优先比较共同日期或层位上的区域统计。
- 读取历史上传时，把实际引用 ID 放进 `run_python.arguments.input_ref_ids`，代码用 `xr.open_dataset(input_refs[实际ID], engine="h5netcdf")` 打开 NetCDF-4 文件。沙箱已经注入 `input_refs` 与 `input_files`。保留这两个对象，直接按键取路径。单日两层比较从包含该日的同一份文件取值。
- 两层地图在一个脚本中完成，日期按 `ds.time.dt.strftime("%Y-%m-%d")` 匹配，确认目标时次后再取值。默认用 `plt.subplots(1, 3)` 和同一张画布保存 A、B、A−B。用 `xr.Dataset({"A": a_aligned, "B": b_aligned, "A_minus_B": difference}).to_dataframe().reset_index()` 生成 CSV，补记实际日期和两个层位。
- 自写 Python 可按下面的方式对齐。先选取固定日期、层位或断面，调用 `isel` 或 `sel(..., drop=True)` 去掉不参与对齐的固定维度。仅保留有相同物理含义的坐标轴。A、B 原图用各自数据，差值只在共同有效位置计算。无共同有效位置时保留前两栏，并在第三栏标注缺项。

```python
import numpy as np
import xarray as xr

def paired_difference(a, b):
    a, b = xr.align(a, b, join="inner")
    return (a - b).where(np.isfinite(a) & np.isfinite(b))
```

- 上面的默认差值为 A−B。时间变化交换操作数得到 B−A，用户明确指定方向时以其要求为准。CSV 保留日期、实际层位或断面位置、对应坐标、A、B 和带符号的差值列。缺测留空，色标与文本遵循文件实际单位。
- 两时次空间变化可用 `mode="change"`。对齐经纬网、层位和单位，按实际时间排序，用共同有效格点算后期减前期。工具图含两期同色标原图及对称色标的变化图。
- 分开解释各期区域均值之差（各期自身有效面积）和共同格点平均变化（共用掩膜）。`cooling_fraction`、`warming_fraction` 对温度表示降温和升温，对其他变量表示下降和上升，分母是共同有效面积。`paired_coverage` 分母是所选全部格点面积。极值的 `ties` 表示并列格点数，坐标列给出其中一个位置。只有最小差为负才可称为“降温”。
- 定纬或定经断面用 `mode="section"`，给 `section={"axis":"latitude" 或 "longitude","coordinate":度数}`，全部层位自动保留。输出横轴为沿线的实际经度或纬度，标明固定线实际坐标。尊重数据掩膜，深度单位缺失时使用原始坐标。需要公里轴时按所选纬线或经线换算并注明方法。
- 双区域温盐剖面可一次传 `variables`。需要沿已有矩形中线分南北时传此区域并设 `split_latitude=true`，A 为南，B 为北，中线格点归南区。需要比较两层时传 `profile_depths`，若层位单位未声明，只有确认按原始坐标选层才设置 `depth_coordinate_confirmed`。
- `profile_max_abs` 是逐时间、逐变量的摘要，含 CSV 行号、带符号的 A−B、层位和两区覆盖率。摘要最多展示十六组；更多时按时间、变量从完整表分别取绝对差最大的行。差值缺测的一组保留缺测说明。

## 同一天的表层与指定层地图

对于一维经纬度 NetCDF-4，可直接复制下列脚本，使用 `run_python.arguments.input_data` 提供实际的历史文件 `ref`、日期 `day`、变量名 `variable`、目标原始深度 `depth` 和 `west`、`east`、`south`、`north`。同时将 `ref` 列入 `input_ref_ids`。若实际坐标名不同，使用已检查到的名称。直接用下述有限值掩膜计算色标，输出写入沙箱提供的 `output_dir`，CSV 第一行是列名。

```python
import numpy as np
import xarray as xr
import matplotlib.pyplot as plt

p = input_data
with xr.open_dataset(input_refs[p["ref"]], engine="h5netcdf") as ds:
    dates = ds.time.dt.strftime("%Y-%m-%d").values
    match = np.flatnonzero(dates == p["day"])
    if len(match) != 1:
        raise ValueError(f"该日需恰有一个时次，可用时次：{ds.time.values}")
    field = ds[p["variable"]].isel(time=int(match[0]), drop=True)
    field = field.sortby(["latitude", "longitude"]).sel(
        latitude=slice(p["south"], p["north"]), longitude=slice(p["west"], p["east"])
    )
    depth = field.depth
    shallow = int(depth.argmax() if depth.attrs.get("positive") == "up" else depth.argmin())
    selected = int(abs(depth - p["depth"]).argmin())
    actual_a, actual_b = (float(depth.values[i]) for i in (shallow, selected))
    if shallow == selected or not float(depth.min()) <= p["depth"] <= float(depth.max()):
        raise ValueError("目标深度须在数据范围内，且选中另一个实际层位。")
    a, b = (field.isel(depth=i, drop=True).transpose("latitude", "longitude").load() for i in (shallow, selected))
    unit = field.attrs.get("units") or "文件未声明单位"
    depth_unit = depth.attrs.get("units") or "单位未声明"

valid = np.isfinite(a) & np.isfinite(b)
delta = (a - b).where(valid)
combined = np.concatenate([a.values.ravel(), b.values.ravel()])
combined = combined[np.isfinite(combined)]
low, high = (float(combined.min()), float(combined.max())) if combined.size else (0, 1)
absolute = np.abs(delta.values[valid.values])
limit = max(float(absolute.max()), 1e-12) if absolute.size else 1

fig, axes = plt.subplots(1, 3, figsize=(15, 4.5), layout="constrained")
titles = (f"A · 表层 {actual_a:g}", f"B · 层位 {actual_b:g}", "差值 A−B")
meshes = []
for axis, values, title in zip(axes, (a, b, delta), titles):
    difference = values is delta
    mesh = axis.pcolormesh(values.longitude, values.latitude, values, shading="auto",
                           cmap="RdBu_r" if difference else "viridis",
                           vmin=-limit if difference else low, vmax=limit if difference else high)
    meshes.append(mesh)
    axis.set(title=title, xlabel="经度 (°)", ylabel="纬度 (°)")
    draw_basemap(axis)
if not absolute.size:
    axes[2].text(.5, .5, "没有共同有效格点", transform=axes[2].transAxes, ha="center")
fig.colorbar(meshes[0], ax=list(axes[:2]), label=unit)
fig.colorbar(meshes[2], ax=axes[2], label=unit)
fig.suptitle(f"{p['day']} · {p['variable']} · 垂向坐标（{depth_unit}）")
fig.savefig(output_dir / "layer-comparison.png", dpi=140)
plt.close(fig)

table = xr.Dataset({"A": a, "B": b, "A_minus_B": delta}).to_dataframe().reset_index()
table = table.assign(time=p["day"], A_depth=actual_a, B_depth=actual_b, units=unit, depth_units=depth_unit)
table.to_csv(output_dir / "layer-comparison.csv", index=False)
print(f"日期 {p['day']}，A 层 {actual_a}，B 层 {actual_b}，共同有效格点 {absolute.size}，差值 A−B。")
```
