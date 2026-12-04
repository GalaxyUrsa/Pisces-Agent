---
name: ocean-inventory-analysis
description: 'Computes regional inventory or total amount of a tracer-like field. Typical request or input:
  Tracer variable with region, time range, depth range, and optional area or volume integration intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_inventory_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Inventory Analysis

## Inputs and outputs

- Inputs — Tracer variable with region, time range, depth range, and optional area or volume integration intent.
- Outputs — Inventory, integrated amount, or regional total time series/map.

## When to choose another workflow

- Use vertical_integral for simple vertical integrals and budget_analysis for tendency budgets.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
