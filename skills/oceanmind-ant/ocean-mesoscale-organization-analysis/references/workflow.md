# Ocean Mesoscale Organization Analysis workflow

## Workflow

### Stage 1: Load tracer field

```python
# IMPORTANT: Planner fills shared analysis scope here before instantiating tool calls.
variables = [variable]  # <-- MODIFY: tracer or hotspot variable requested by the user.
lon_range = None  # <-- MODIFY: west/east bounds from the user query or selected workspace region.
lat_range = None  # <-- MODIFY: south/north bounds from the user query or selected workspace region.
time_range = None  # <-- MODIFY: analysis time window from the user query.
depth_range = None  # <-- MODIFY: depth interval from query; surface requests may use [0, 0].
depth_aggregation = 'mean'  # <-- MODIFY: how to reduce a depth range.
time_aggregation = 'mean'  # <-- MODIFY: map aggregation over the requested time window.
front_percentile = 90.0  # <-- MODIFY: percentile used to normalize front-proximity index.

tracer_field = load_dataset(
    variable=variables[0],
    lon_range=lon_range,
    lat_range=lat_range,
    time_range=time_range,
    depth_range=depth_range,
)
```

### Stage 2: Compute front-proximity proxy

```python
front_proximity = compute_front_proximity_index(
    data=tracer_field,
    percentile=front_percentile,
)
```

### Stage 3: Map the organization proxy

```python
front_proximity_map = compute_spatial_field(
    data=front_proximity,
    time_range=time_range,
    time_aggregation='mean',
    depth_range=depth_range,
    depth_aggregation=depth_aggregation,
)
```


## Notes

- Analysis masks are accepted as first-class artifacts; use `apply_mask` or mask-aware tools when a downstream tool does not consume masks directly.
- Supported mask builders include: threshold, condition, combined.
- For a front-proximity organization map, first compute `compute_front_proximity_index` from the loaded tracer field, then reduce that proxy with `compute_spatial_field`; do not call `load_dataset` on an already-derived proxy.
- Skill files describe retrieval, defaults, composition, and workflow intent; concrete type and shape checks live in the harness contracts.

[OceanMind upstream source](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_mesoscale_organization_analysis/SKILL.md)
