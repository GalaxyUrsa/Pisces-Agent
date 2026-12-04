---
name: ocean-stratification-diagnostics
description: 'Diagnoses stratification, density structure, and vertical stability from temperature and salinity,
  using mean N2 by default and peak N2 only for explicit strongest-layer or pycnocline-strength requests. Typical
  request or input: Temperature and salinity fields with region, time range, depth range, and stratification,
  density, MLD, thermocline, pycnocline, or stability intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_stratification_diagnostics
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Stratification Diagnostics

## Inputs and outputs

- Inputs — Temperature and salinity fields with region, time range, depth range, and stratification, density, MLD, thermocline, pycnocline, or stability intent.
- Outputs — Explicitly defined mean-N2 or peak-N2 stratification metrics, density-derived fields, stability time series, or vertical-structure context.

## When to choose another workflow

- Use vertical_structure for a compact MLD/thermocline/pycnocline overview.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
