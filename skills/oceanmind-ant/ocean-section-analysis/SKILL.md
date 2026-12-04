---
name: ocean-section-analysis
description: 'Extracts along-transect sections for raw variables or derived diagnostics and can build section
  Hovmoller diagrams. Typical request or input: Transect points or section path, raw or derived variable intent,
  time range, and depth selection.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_section_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Section Analysis

## Inputs and outputs

- Inputs — Transect points or section path, raw or derived variable intent, time range, and depth selection.
- Outputs — Section field, transect profile, or section-based Hovmoller diagram.

## When to choose another workflow

- Use profile_analysis for single-point vertical profiles and hovmoller_analysis for box-based Hovmoller diagrams.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
