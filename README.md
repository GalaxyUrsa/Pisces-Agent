# Pisces-Agent v1.0

Pisces-Agent is a local workbench for ocean data analysis. It combines scientific computing and document retrieval to turn natural-language questions into traceable analyses.

## What v1.0 supports

- Analyze gridded NetCDF data with regional time series, two-region comparisons, vertical profiles, two-period changes, and threshold diagnostics.
- Retrieve evidence from ocean product manuals and return references to the original documents.
- Download analysis plots and tables, and generate offline HTML reports with key findings linked to their source data.

## Getting started

The workbench uses React and FastAPI. Follow the [startup and API guide](backend/README.md) to install dependencies, configure a model, and run the workbench. On macOS, `start-workbench.command` launches the workbench after setup.

Use the [knowledge base guide](backend/rag/README.md) to build or manage the local document index.
