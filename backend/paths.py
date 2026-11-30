"""Default locations for project data."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
DATASETS_DIR = DATA_DIR / "datasets"
BASEMAP_PATH = DATA_DIR / "maps" / "ne_10m_land.geojson"
RAG_DATA_DIR = DATA_DIR / "rag"
WORKBENCH_DATA_DIR = DATA_DIR / "workbench"
