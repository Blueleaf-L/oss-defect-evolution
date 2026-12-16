"""命令行入口：collect → blame → analyze 三步跑完整条流水线。

用法：
    python -m src.pipeline all
    python -m src.pipeline collect
    python -m src.pipeline blame
    python -m src.pipeline analyze
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict

from src.blame_analysis import collect_latent_samples
from src.config import DATA_DIR, DB_PATH, FIGURES_DIR, LATENT_CSV, REPOS
from src.git_reader import read_commits, read_tags
from src.metrics import (
    author_concentration,
    author_cumulative,
    fix_ratio_by_year,
    hotspot_files,
    release_window_stats,
    summarize_latent,
)
from src.plotting import (
    plot_author_curves,
    plot_fix_ratio,
    plot_hotspots,
    plot_latent_box,
    plot_release_window,
)
from src.storage import save_commits


def step_collect() -> dict[str, list]:
    all_records = {}
    db_records = []
    for name, config in REPOS.items():
        records = read_commits(name, str(config["path"]), config["code_roots"])
        all_records[name] = records
        db_records.extend(records)
        fix_count = sum(1 for r in records if r.is_fix)
        print(f"[collect] {name}: 非合并提交 {len(records)} 条，其中修复类 {fix_count} 条")
    written = save_commits(str(DB_PATH), db_records)
    print(f"[collect] 写入 SQLite 表 qwerty：{written} 行 -> {DB_PATH}")
    return all_records


def load_records_from_db() -> dict[str, list]:
    """从 SQLite 读回记录，便于单独重跑 analyze。"""
    import json as _json
    import sqlite3

    from src.model import QwertyCommitRecord

    connection = sqlite3.connect(str(DB_PATH))
    rows = connection.execute(
        "SELECT repo, commit_hash, author, date, timestamp, subject, is_fix, code_files FROM qwerty"
    ).fetchall()
    connection.close()
    grouped: dict[str, list] = defaultdict(list)
    for repo, commit_hash, author, date, timestamp, subject, is_fix, code_files in rows:
        grouped[repo].append(
            QwertyCommitRecord(
                repo=repo,
                commit_hash=commit_hash,
                author=author,
                date=date,
                timestamp=int(timestamp),
                subject=subject,
                is_fix=bool(is_fix),
                code_files=tuple(_json.loads(code_files)),
            )
        )
    return dict(grouped)


def step_blame() -> None:
    records_by_repo = load_records_from_db()
    rows = []
    stats_by_repo = {}
    for name, config in REPOS.items():
        result = collect_latent_samples(name, str(config["path"]), records_by_repo.get(name, []), config["code_roots"])
        stats_by_repo[name] = {k: v for k, v in result.items() if k != "samples"}
        rows.extend(result["samples"])
        print(
            f"[blame] {name}: 扫描修复提交 {result['fix_commits_scanned']} 条，"
            f"blame 次数 {result['blame_calls']}，失败 {result['failed_blames']}，"
            f"缺陷行样本 {len(result['samples'])} 个"
        )
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(LATENT_CSV, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["repo", "fix_hash", "fix_date", "origin_hash", "origin_author", "file", "latent_days"],
        )
        writer.writeheader()
        writer.writerows(rows)
    with open(DATA_DIR / "blame_stats.json", "w", encoding="utf-8") as handle:
        json.dump(stats_by_repo, handle, ensure_ascii=False, indent=2)
    print(f"[blame] 样本写出 -> {LATENT_CSV}")


def step_analyze() -> None:
    records_by_repo = load_records_from_db()
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    by_year = {name: fix_ratio_by_year(records) for name, records in records_by_repo.items()}
    with open(DATA_DIR / "fix_ratio_by_year.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["repo", "year", "total", "fixes", "fix_ratio"])
        writer.writeheader()
        for name, rows in by_year.items():
            for row in rows:
                writer.writerow({"repo": name, **row})

    def normalize_path(path: str) -> str:
        # Flask / requests 都曾在历史上从包根目录迁到 src/ 布局，按去掉 src/ 前缀合并同名文件
        return path[4:] if path.startswith("src/") else path

    hotspots = {
        name: hotspot_files(records, top_n=10, normalize=normalize_path)
        for name, records in records_by_repo.items()
    }
    with open(DATA_DIR / "hotspots.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["repo", "rank", "file", "fix_commits", "share"])
        writer.writeheader()
        for name, rows in hotspots.items():
            for idx, row in enumerate(rows, start=1):
                writer.writerow({"repo": name, "rank": idx, **row})

    concentration = {name: author_concentration(records) for name, records in records_by_repo.items()}
    curves = {name: author_cumulative(records) for name, records in records_by_repo.items()}

    release = {}
    for name, records in records_by_repo.items():
        tags = read_tags(str(REPOS[name]["path"]))
        release[name] = release_window_stats(records, tags, window_days=30)

    latent_by_repo = {name: [] for name in REPOS}
    with open(LATENT_CSV, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            latent_by_repo[row["repo"]].append(
                {
                    "fix_hash": row["fix_hash"],
                    "file": row["file"],
                    "latent_days": float(row["latent_days"]),
                }
            )
    latent_summary = {name: summarize_latent(samples) for name, samples in latent_by_repo.items()}

    plot_fix_ratio(by_year, FIGURES_DIR / "fig1_fix_ratio_by_year.png")
    plot_release_window(release, FIGURES_DIR / "fig2_release_window.png")
    plot_latent_box(latent_summary, FIGURES_DIR / "fig3_latent_days_box.png")
    plot_hotspots(hotspots, FIGURES_DIR / "fig4_hotspots.png")
    plot_author_curves(curves, {name: c["bus_factor"] for name, c in concentration.items()},
                       FIGURES_DIR / "fig5_author_concentration.png")

    summary = {
        "repos": {
            name: {
                "total_non_merge_commits": len(records),
                "fix_commits": sum(1 for r in records if r.is_fix),
                "first_date": min(r.date for r in records),
                "last_date": max(r.date for r in records),
            }
            for name, records in records_by_repo.items()
        },
        "release_window_30d": release,
        "author_concentration": concentration,
        "latent": {name: {k: v for k, v in s.items() if k != "per_commit_medians"} for name, s in latent_summary.items()},
        "hotspots_top5": {name: rows[:5] for name, rows in hotspots.items()},
    }
    with open(DATA_DIR / "summary.json", "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
    print("[analyze] 图表与汇总写出完成 ->", FIGURES_DIR)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Git 缺陷修复演化分析流水线")
    parser.add_argument(
        "step",
        choices=["all", "collect", "blame", "analyze"],
        nargs="?",
        default="all",
    )
    args = parser.parse_args()
    if args.step in ("all", "collect"):
        step_collect()
    if args.step in ("all", "blame"):
        step_blame()
    if args.step in ("all", "analyze"):
        step_analyze()


if __name__ == "__main__":
    main()
