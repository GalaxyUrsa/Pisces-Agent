---
name: ocean-transport-analysis
description: 'Computes volume transport, streamfunction maps, transect transport, and layer transport diagnostics.
  Typical request or input: Velocity fields and optional temperature/salinity with transect, basin, layer,
  depth range, or transport/streamfunction intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_transport_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Transport Analysis

## Inputs and outputs

- Inputs — Velocity fields and optional temperature/salinity with transect, basin, layer, depth range, or transport/streamfunction intent.
- Outputs — Transport time series, transport maps, streamfunction maps, layer transport, or transport Hovmoller diagrams.

## When to choose another workflow

- Use dynamics diagnostics for non-transport velocity diagnostics such as vorticity or Rossby number.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
