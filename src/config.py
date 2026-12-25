"""项目路径与仓库配置。"""
from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPOS_DIR = PROJECT_ROOT / "repos"
DATA_DIR = PROJECT_ROOT / "data"
FIGURES_DIR = PROJECT_ROOT / "figures"

REPOS: dict[str, dict] = {
    "flask": {
        "path": REPOS_DIR / "flask",
        "display_name": "Flask",
        "code_roots": ("src/flask/", "flask/"),
    },
    "requests": {
        "path": REPOS_DIR / "requests",
        "display_name": "requests",
        "code_roots": ("requests/", "src/requests/"),
    },
}

DB_PATH = DATA_DIR / "commits.db"
LATENT_CSV = DATA_DIR / "latent_samples.csv"
