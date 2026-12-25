"""用 matplotlib 把指标画成论文插图。"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

COLORS = {"flask": "#2a6fdb", "requests": "#d9534f"}


def _style(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.3)


def plot_fix_ratio(by_year: dict[str, list[dict]], out_path: str | Path) -> None:
    """图1：各仓库逐年修复提交占比。"""
    fig, ax = plt.subplots(figsize=(9, 5), dpi=150)
    for name, rows in by_year.items():
        years = [r["year"] for r in rows]
        ratios = [r["fix_ratio"] * 100 for r in rows]
        ax.plot(years, ratios, marker="o", markersize=4, linewidth=1.8,
                color=COLORS.get(name), label=name)
    ax.set_xlabel("年份")
    ax.set_ylabel("修复提交占比（%）")
    ax.set_title("图1  逐年修复提交占非合并提交的比例")
    _style(ax)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def plot_release_window(stats: dict[str, dict], out_path: str | Path) -> None:
    """图2：发版后 30 天日均修复强度 / 全期日均修复强度。"""
    names = list(stats.keys())
    means = [stats[n]["mean_multiple"] for n in names]
    medians = [stats[n]["median_multiple"] for n in names]
    positions = list(range(len(names)))
    width = 0.32
    fig, ax = plt.subplots(figsize=(7.5, 5), dpi=150)
    bars1 = ax.bar([p - width / 2 for p in positions], means, width,
                   color=[COLORS.get(n) for n in names], label="均值")
    bars2 = ax.bar([p + width / 2 for p in positions], medians, width,
                   color=[COLORS.get(n) for n in names], alpha=0.45, hatch="//", label="中位数")
    ax.axhline(1.0, color="#555555", linestyle="--", linewidth=1)
    ax.text(-0.45, 1.03, "全期平均 = 1", ha="left", va="bottom", fontsize=9, color="#555555")
    for bars in (bars1, bars2):
        for bar in bars:
            height = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, height + 0.03, f"{height:.2f}",
                    ha="center", va="bottom", fontsize=9)
    ax.set_ylim(0, max(means + medians) * 1.42)
    ax.set_xticks(positions)
    ax.set_xticklabels([f"{n}\n(标签 {stats[n]['windows']} 个)" for n in names])
    ax.set_ylabel("相对全期日均的倍数")
    ax.set_title("图2  发版后 30 天内的修复提交强度")
    _style(ax)
    ax.legend(frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 0.99))
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def plot_latent_box(latent_summary: dict[str, dict], out_path: str | Path) -> None:
    """图3：修复提交中位缺陷潜伏时长箱线图（对数纵轴）。"""
    names = list(latent_summary.keys())
    data = []
    for name in names:
        values = [max(v, 0.01) for v in latent_summary[name]["per_commit_medians"]]
        data.append(values)
    fig, ax = plt.subplots(figsize=(7.5, 5), dpi=150)
    box = ax.boxplot(data, patch_artist=True, widths=0.45, showfliers=True,
                     flierprops={"marker": "o", "markersize": 3, "alpha": 0.5})
    for patch, name in zip(box["boxes"], names):
        patch.set_facecolor(COLORS.get(name, "#888888"))
        patch.set_alpha(0.55)
    ax.set_xlim(0.55, 2.85)
    for idx, name in enumerate(names, start=1):
        summary = latent_summary[name]
        median = max(summary["median_days"], 0.01)
        ax.annotate(
            f"中位 {summary['median_days']:.0f} 天\n修复提交 {summary['fix_commits']} 条",
            xy=(idx, median),
            xytext=(idx + 0.28, median),
            fontsize=9,
            va="center",
            arrowprops={"arrowstyle": "->", "color": "#666666", "lw": 0.8},
        )
    ax.set_yscale("log")
    ax.set_xticks(range(1, len(names) + 1))
    ax.set_xticklabels(names)
    ax.set_ylabel("每条修复提交的缺陷潜伏时长中位数（天，对数刻度）")
    ax.set_title("图3  被改代码行从“上次修改”到“被修复”的时间")
    _style(ax)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def plot_hotspots(hotspots: dict[str, list[dict]], out_path: str | Path) -> None:
    """图4：两仓库修复提交最常改动的源文件。"""
    fig, axes = plt.subplots(1, len(hotspots), figsize=(12, 5.2), dpi=150)
    if len(hotspots) == 1:
        axes = [axes]
    for ax, (name, rows) in zip(axes, hotspots.items()):
        rows = list(reversed(rows[:8]))
        labels = [r["file"] for r in rows]
        values = [r["fix_commits"] for r in rows]
        ax.barh(labels, values, color=COLORS.get(name, "#888888"))
        for idx, value in enumerate(values):
            ax.text(value + max(values) * 0.01, idx, str(value), va="center", fontsize=8)
        ax.set_title(f"{name}（Top 8 文件）")
        ax.set_xlabel("被修复提交改动的次数")
        ax.tick_params(axis="y", labelsize=8)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(axis="x", linestyle="--", alpha=0.3)
    fig.suptitle("图4  缺陷修复热点文件排行")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def plot_author_curves(curves: dict[str, list[float]], bus_factors: dict[str, int], out_path: str | Path) -> None:
    """图5：修复提交作者集中度曲线（累计占比）。"""
    fig, ax = plt.subplots(figsize=(8, 5), dpi=150)
    for name, curve in curves.items():
        xs = list(range(1, len(curve) + 1))
        ax.plot(xs, [v * 100 for v in curve], marker="o", markersize=2.5,
                linewidth=1.6, color=COLORS.get(name),
                label=f"{name}（作者 {len(curve)} 人，覆盖 50% 需 {bus_factors[name]} 人）")
        ax.axvline(bus_factors[name], color=COLORS.get(name), linestyle=":", linewidth=1.2)
    ax.axhline(50, color="#555555", linestyle="--", linewidth=1)
    ax.set_xlabel("作者人数（按修复提交数从多到少）")
    ax.set_ylabel("累计修复提交占比（%）")
    ax.set_title("图5  修复提交的作者集中度")
    _style(ax)
    ax.legend(frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
