"""缺陷潜伏时长：对修复提交删掉/改掉的每一行，用 git blame 回查它上一次被改的时间。"""
from __future__ import annotations

import re
from pathlib import Path

from icontract import ensure, require

from src.git_reader import GitCommandError, run_git
from src.model import QwertyCommitRecord

HUNK_PATTERN = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
BLAME_HEADER = re.compile(r"^([0-9a-f]{40}) \d+ \d+(?: \d+)?$")
SECONDS_PER_DAY = 86400


def parse_removed_hunks(diff_text: str) -> list[tuple[str, int, int]]:
    """从 unified=0 的 diff 中解析 (旧文件路径, 起始行, 结束行) 列表。"""
    hunks: list[tuple[str, int, int]] = []
    old_path = None
    for line in diff_text.split("\n"):
        if line.startswith("diff --git "):
            old_path = None
        elif line.startswith("--- a/"):
            old_path = line[6:].strip()
        elif line.startswith("--- /dev/null"):
            old_path = None
        elif line.startswith("@@ ") and old_path is not None:
            match = HUNK_PATTERN.match(line)
            if not match:
                continue
            old_start = int(match.group(1))
            old_count = int(match.group(2)) if match.group(2) is not None else 1
            if old_count > 0:
                hunks.append((old_path, old_start, old_start + old_count - 1))
    return hunks


@require(lambda start: start >= 1)
@require(lambda end: end >= 1)
def blame_origins(repo_path: str, revision: str, path: str, start: int, end: int) -> list[tuple[str, int, str]]:
    """对 revision 里 path 的第 start..end 行做 blame，返回每行的 (提交哈希, 作者时间戳, 作者)。"""
    output = run_git(
        repo_path,
        ["blame", "--line-porcelain", f"-L{start},{end}", revision, "--", path],
    )
    results: list[tuple[str, int, str]] = []
    current_hash = ""
    current_time: int | None = None
    current_author = ""
    for line in output.split("\n"):
        header = BLAME_HEADER.match(line)
        if header:
            current_hash = header.group(1)
            current_time = None
            current_author = ""
        elif line.startswith("author "):
            current_author = line[len("author "):]
        elif line.startswith("author-time "):
            current_time = int(line[len("author-time "):])
        elif line.startswith("\t"):
            if current_hash and current_time is not None:
                results.append((current_hash, current_time, current_author))
    return results


@require(lambda repo_path: Path(repo_path).is_dir())
@require(lambda code_roots: len(code_roots) > 0)
@ensure(lambda result: "samples" in result and "blame_calls" in result)
def collect_latent_samples(
    repo_name: str,
    repo_path: str,
    records: list[QwertyCommitRecord],
    code_roots: tuple[str, ...],
) -> dict:
    """为每个修复提交回溯被改动代码行的来源提交，计算潜伏天数（fix 时间 - 来源时间）。"""
    samples: list[dict] = []
    blame_calls = 0
    failed_blames = 0
    fix_commits_scanned = 0

    for record in records:
        if not record.is_fix:
            continue
        parents_text = run_git(repo_path, ["rev-list", "--parents", "-n", "1", record.commit_hash]).strip()
        parts = parents_text.split()
        if len(parts) < 2:
            continue
        parent = parts[1]
        fix_commits_scanned += 1
        diff_text = run_git(
            repo_path,
            ["diff", "-U0", "--no-renames", "--no-color", "--no-ext-diff", parent, record.commit_hash, "--", *code_roots],
        )
        for old_path, start, end in parse_removed_hunks(diff_text):
            if not old_path.endswith(".py"):
                continue
            blame_calls += 1
            try:
                origins = blame_origins(repo_path, parent, old_path, start, end)
            except GitCommandError:
                failed_blames += 1
                continue
            for origin_hash, origin_time, origin_author in origins:
                if origin_hash == record.commit_hash:
                    continue
                latent_days = (record.timestamp - origin_time) / SECONDS_PER_DAY
                if latent_days < 0:
                    continue
                samples.append(
                    {
                        "repo": repo_name,
                        "fix_hash": record.commit_hash,
                        "fix_date": record.date,
                        "origin_hash": origin_hash,
                        "origin_author": origin_author,
                        "file": old_path,
                        "latent_days": round(latent_days, 3),
                    }
                )

    return {
        "samples": samples,
        "fix_commits_scanned": fix_commits_scanned,
        "blame_calls": blame_calls,
        "failed_blames": failed_blames,
    }
