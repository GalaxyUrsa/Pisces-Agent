# Ocean Section Analysis workflow

## Workflow

### Stage 1: `speed` or `vorticity`

```python
# IMPORTANT: Planner fills shared analysis scope here before instantiating tool calls.
variables = [variable]  # <-- MODIFY: requested variable list in load order.
lon_range = None  # <-- MODIFY: west/east bounds from the user query or selected workspace region.
lat_range = None  # <-- MODIFY: south/north bounds from the user query or selected workspace region.
time_range = None  # <-- MODIFY: analysis time window from the user query.
depth_range = None  # <-- MODIFY: depth interval from query; surface requests may use [0, 0].
transect_points = [[113.0, 18.0], [114.0, 19.0]]  # <-- MODIFY: ordered lon/lat transect points.
n_samples = 100  # <-- MODIFY: number of samples along the transect.
method = 'linear'  # <-- MODIFY: interpolation method.

section_source = load_dataset(
    variable=variables[0],
    lon_range=lon_range,
    lat_range=lat_range,
    time_range=time_range,
    depth_range=depth_range,
)
```

### Stage 2: Build a derived field

```text
masked_section_source = apply_mask(
    data=section_source,
    mask=region_mask,
)
```

### Stage 3: Optional field temporal analysis

```python
section_result = extract_transect_section(
    data=section_source,
    transect_points=transect_points,
    n_samples=n_samples,
    method=method,
)
```

### Stage 4: Optional section Hovmoller

```text
section_hovmoller = compute_section_hovmoller(
    section=section_result,
    diagram_type=diagram_type,
    fixed_depth=fixed_depth,
    depth_range=depth_range,
    fixed_distance_km=fixed_distance_km,
    distance_range_km=distance_range_km,
    aggregate_method=aggregate_method,
)
```


## Notes

- Analysis masks are accepted as first-class artifacts; use `apply_mask` or mask-aware tools when a downstream tool does not consume masks directly.
- Supported mask builders include: threshold, condition, combined.
- For ordinary section requests, pass `section_source` directly. For masked section requests, pass `masked_section_source`.
- Skill files describe retrieval, defaults, composition, and workflow intent; concrete type and shape checks live in the harness contracts.

[OceanMind upstream source](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_section_analysis/SKILL.md)
