"""指标计算：修复占比、热点文件、作者集中度、发版窗口修复强度。"""
from __future__ import annotations

from collections import Counter, defaultdict

from src.model import QwertyCommitRecord

SECONDS_PER_DAY = 86400


def fix_ratio_by_year(records: list[QwertyCommitRecord]) -> list[dict]:
    """逐年的提交总数、修复提交数与修复占比。"""
    totals: Counter[str] = Counter()
    fixes: Counter[str] = Counter()
    for record in records:
        year = record.date[:4]
        totals[year] += 1
        if record.is_fix:
            fixes[year] += 1
    rows = []
    for year in sorted(totals):
        total = totals[year]
        rows.append(
            {
                "year": int(year),
                "total": total,
                "fixes": fixes[year],
                "fix_ratio": fixes[year] / total if total else 0.0,
            }
        )
    return rows


def hotspot_files(records: list[QwertyCommitRecord], top_n: int = 10, normalize=None) -> list[dict]:
    """被修复提交改动次数最多的源文件排行。

    normalize：可选的路径归一化函数（如把 src/flask/app.py 与 flask/app.py 合并）。
    """
    fix_records = [r for r in records if r.is_fix]
    counts: Counter[str] = Counter()
    for record in fix_records:
        for path in set(record.code_files):
            counts[normalize(path) if normalize else path] += 1
    total_fix_commits = len(fix_records) or 1
    return [
        {"file": path, "fix_commits": count, "share": count / total_fix_commits}
        for path, count in counts.most_common(top_n)
    ]


def author_cumulative(records: list[QwertyCommitRecord]) -> list[float]:
    """修复提交按作者计数从多到少排列后的累计占比曲线（用于画集中度曲线）。"""
    counts = Counter(r.author for r in records if r.is_fix)
    total = sum(counts.values()) or 1
    curve = []
    running = 0.0
    for _, count in counts.most_common():
        running += count
        curve.append(running / total)
    return curve


def author_concentration(records: list[QwertyCommitRecord]) -> dict:
    """修复提交的作者集中度：Top1/Top5 占比、覆盖一半修复提交所需人数（总线因子）。"""
    fix_records = [r for r in records if r.is_fix]
    counts = Counter(r.author for r in fix_records)
    total = sum(counts.values()) or 1
    ordered = counts.most_common()
    top1 = ordered[0][1] / total if ordered else 0.0
    top5 = sum(c for _, c in ordered[:5]) / total if ordered else 0.0
    cumulative = 0
    bus_factor = 0
    for _, count in ordered:
        cumulative += count
        bus_factor += 1
        if cumulative >= total / 2:
            break
    return {
        "fix_commits": len(fix_records),
        "authors": len(ordered),
        "top1_share": top1,
        "top5_share": top5,
        "bus_factor": bus_factor,
        "top_authors": [{"author": a, "fix_commits": c} for a, c in ordered[:8]],
    }


def release_window_stats(
    records: list[QwertyCommitRecord],
    tags: list[dict],
    window_days: int = 30,
) -> dict:
    """比较“发版后 window_days 天”与“全期平均”的修复提交强度。

    对每个标签 t，统计 [t, t+window_days) 内的修复提交数；
    修复强度倍数 = (窗口内日均修复数) / (全期日均修复数)。
    """
    fix_times = sorted(r.timestamp for r in records if r.is_fix)
    if not fix_times or not tags:
        return {"windows": 0, "mean_multiple": 0.0, "median_multiple": 0.0, "days": window_days}
    span_days = max(1.0, (fix_times[-1] - fix_times[0]) / SECONDS_PER_DAY)
    overall_daily = len(fix_times) / span_days
    multiples = []
    counts = []
    for tag in tags:
        start = tag["timestamp"]
        end = start + window_days * SECONDS_PER_DAY
        inside = sum(1 for t in fix_times if start <= t < end)
        counts.append(inside)
        multiples.append((inside / window_days) / overall_daily)
    multiples_sorted = sorted(multiples)
    mid = len(multiples_sorted) // 2
    median = (
        multiples_sorted[mid]
        if len(multiples_sorted) % 2
        else (multiples_sorted[mid - 1] + multiples_sorted[mid]) / 2
    )
    return {
        "windows": len(multiples),
        "mean_multiple": sum(multiples) / len(multiples),
        "median_multiple": median,
        "days": window_days,
        "total_fix_in_windows": sum(counts),
        "windows_with_zero": sum(1 for c in counts if c == 0),
    }


def summarize_latent(samples: list[dict]) -> dict:
    """由缺陷行样本得到每条修复提交的中位潜伏时长，并给出整体中位数与样本数。"""
    by_commit: dict[str, list[float]] = defaultdict(list)
    for sample in samples:
        by_commit[sample["fix_hash"]].append(float(sample["latent_days"]))
    per_commit_medians = []
    for values in by_commit.values():
        values.sort()
        n = len(values)
        per_commit_medians.append(values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2)
    per_commit_medians.sort()
    n = len(per_commit_medians)
    if n == 0:
        return {"fix_commits": 0, "line_samples": 0, "median_days": 0.0, "q1": 0.0, "q3": 0.0}
    median = per_commit_medians[n // 2] if n % 2 else (per_commit_medians[n // 2 - 1] + per_commit_medians[n // 2]) / 2
    q1 = per_commit_medians[n // 4]
    q3 = per_commit_medians[(3 * n) // 4]
    return {
        "fix_commits": n,
        "line_samples": len(samples),
        "median_days": median,
        "q1": q1,
        "q3": q3,
        "per_commit_medians": per_commit_medians,
    }
