---
name: ocean-proxy-counterfactual-experiment
description: 'Runs data-space proxy counterfactual experiments by removing anomalies, climatology departures,
  or mesoscale components. Typical request or input: Counterfactual question about removing anomalies, climatological
  departures, mesoscale structure, or proxy drivers from available fields.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_proxy_counterfactual_experiment
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Proxy Counterfactual Experiment

## Inputs and outputs

- Inputs — Counterfactual question about removing anomalies, climatological departures, mesoscale structure, or proxy drivers from available fields.
- Outputs — Proxy counterfactual outcome and comparison evidence.

## When to choose another workflow

- Use preprocessing when only a transformed field is requested, and evidence_synthesis when the final ask is graded claim support.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
