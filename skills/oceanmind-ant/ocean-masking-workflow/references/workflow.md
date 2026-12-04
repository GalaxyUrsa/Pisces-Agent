# Ocean Masking Workflow workflow

## Workflow

### Stage 1: Load the variable

```python
# IMPORTANT: Planner fills shared analysis scope here before instantiating tool calls.
variables = [variable]  # <-- MODIFY: requested variable list in load order.
lon_range = None  # <-- MODIFY: west/east bounds from the user query or selected workspace region.
lat_range = None  # <-- MODIFY: south/north bounds from the user query or selected workspace region.
time_range = None  # <-- MODIFY: analysis time window from the user query.
depth_range = None  # <-- MODIFY: depth interval from query; surface requests may use [0, 0].
depth_aggregation = 'mean'  # <-- MODIFY: how to reduce a depth range.
threshold = None  # <-- MODIFY: threshold value from the query when requested.
mask_polygon = [[113.0, 18.0], [114.0, 18.0], [114.0, 19.0], [113.0, 19.0]]
mask_isobath_depth = 50.0
mask_isobath_comparison = 'deeper_or_equal'
mask_combination_operation = 'and'
mask_invert = False
time_aggregation = 'mean'

raw_data = load_dataset(
    variable=variables[0],
    lon_range=lon_range,
    lat_range=lat_range,
    time_range=time_range,
    depth_range=depth_range,
)
```

### Stage 2: Build polygon mask (when `mask_polygon` is provided)

```python
polygon_mask = build_polygon_mask(
    data=raw_data,
    polygon_points=mask_polygon,
)
```

### Stage 3: Build isobath mask (when `mask_isobath_depth` is provided)

```python
isobath_mask = build_isobath_mask(
    data=raw_data,
    isobath_depth=mask_isobath_depth,
    comparison=mask_isobath_comparison,
)
```

### Stage 4: Optional condition mask (when `mask_condition_expression` is provided)

```text
condition_mask = build_condition_mask(
    fields={'field': raw_data},
    expression=mask_condition_expression,
    mask_name='condition_mask',
)
```

### Stage 5: Combine masks

```python
final_mask = combine_masks(
    masks=[polygon_mask, isobath_mask],
    operation=mask_combination_operation,
    invert=mask_invert,
)
```

### Stage 6: Apply mask

```python
masked_data = apply_mask(
    data=raw_data,
    mask=final_mask,
)
```

### Stage 7: Output — spatial map (`output_mode == "spatial"` or default)

```python
spatial_field_result = compute_spatial_field(
    data=masked_data,
    time_range=time_range,
    time_aggregation=time_aggregation,
    depth_range=depth_range,
    depth_aggregation=depth_aggregation,
)
```

### Stage 8: Output — time series (`output_mode == "timeseries"`)

```python
timeseries = extract_regional_mean(
    data=masked_data,
    lon_range=lon_range,
    lat_range=lat_range,
    depth_range=depth_range,
    depth_aggregation=depth_aggregation,
)
```


## Notes

- Analysis masks are accepted as first-class artifacts; use `apply_mask` or mask-aware tools when a downstream tool does not consume masks directly.
- Supported mask builders include: polygon, isobath, threshold, condition, combined.
- Skill files describe retrieval, defaults, composition, and workflow intent; concrete type and shape checks live in the harness contracts.

[OceanMind upstream source](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_masking_workflow/SKILL.md)
