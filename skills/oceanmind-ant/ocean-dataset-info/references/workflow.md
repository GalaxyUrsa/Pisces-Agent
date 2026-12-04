# Ocean Dataset Info workflow

## Workflow

### Stage 1: Read active dataset config and metadata

```python
dataset_info = get_dataset_info(
    dataset='current',
)
```


## Notes

- Supported mask builders include: threshold, condition, combined.
- Skill files describe retrieval, defaults, composition, and workflow intent; concrete type and shape checks live in the harness contracts.

[OceanMind upstream source](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_dataset_info/SKILL.md)
