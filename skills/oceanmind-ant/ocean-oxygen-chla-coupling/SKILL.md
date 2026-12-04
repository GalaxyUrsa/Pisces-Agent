---
name: ocean-oxygen-chla-coupling
description: 'Diagnoses whether oxygen and chlorophyll vary synchronously, with lags, or independently. Typical
  request or input: Oxygen and chlorophyll fields over matching region, time range, and depth/vertical selections.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_oxygen_chla_coupling
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Oxygen Chla Coupling

## Inputs and outputs

- Inputs — Oxygen and chlorophyll fields over matching region, time range, and depth/vertical selections.
- Outputs — Oxygen-chlorophyll coupling metrics and lag/synchrony summary.

## When to choose another workflow

- Use lag_correlation for generic two-variable lag correlations and mechanism_linkage for event precursor analysis.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
