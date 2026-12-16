"""用 subprocess 调 git 底层命令，把仓库历史读成结构化记录。"""
from __future__ import annotations

import subprocess
from pathlib import Path

from icontract import ensure, require

from src.classify import classify_commit, code_files_of
from src.model import QwertyCommitRecord


class GitCommandError(RuntimeError):
    """git 命令返回非零状态码时抛出。"""


@require(lambda repo_path: Path(repo_path).is_dir())
@require(lambda args: len(args) > 0)
def run_git(repo_path: str, args: list[str]) -> str:
    """在指定仓库执行一条 git 命令，返回标准输出文本。"""
    command = ["git", "-C", repo_path, "-c", "core.quotepath=false", *args]
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise GitCommandError(f"git 命令失败: {' '.join(command)}\n{proc.stderr.strip()}")
    return proc.stdout


@require(lambda repo_name: len(repo_name) > 0)
@require(lambda repo_path: Path(repo_path).is_dir())
@require(lambda code_roots: len(code_roots) > 0)
@ensure(lambda result: all(isinstance(item, QwertyCommitRecord) for item in result))
def read_commits(repo_name: str, repo_path: str, code_roots: tuple[str, ...]) -> list[QwertyCommitRecord]:
    """解析非合并提交：哈希、作者、日期、说明、是否修复类、所改源码文件。"""
    raw = run_git(
        repo_path,
        [
            "log",
            "--no-merges",
            "--date=short",
            "--numstat",
            "--pretty=format:%x1e%H%x09%an%x09%ad%x09%at%x09%s",
        ],
    )
    records: list[QwertyCommitRecord] = []
    for block in raw.split("\x1e"):
        block = block.strip("\n")
        if not block.strip():
            continue
        lines = block.split("\n")
        header = lines[0].split("\t", 4)
        if len(header) < 5:
            continue
        commit_hash, author, date, timestamp, subject = header
        changed_files = []
        for line in lines[1:]:
            parts = line.split("\t")
            if len(parts) >= 3:
                changed_files.append(parts[2])
        code_files = code_files_of(changed_files, code_roots)
        records.append(
            QwertyCommitRecord(
                repo=repo_name,
                commit_hash=commit_hash,
                author=author,
                date=date,
                timestamp=int(timestamp),
                subject=subject,
                is_fix=classify_commit(subject, changed_files, code_roots),
                code_files=code_files,
            )
        )
    return records


@require(lambda repo_path: Path(repo_path).is_dir())
def read_tags(repo_path: str) -> list[dict]:
    """读取全部标签及其创建时间（按时间升序）。"""
    text = run_git(
        repo_path,
        [
            "for-each-ref",
            "--sort=creatordate",
            "--format=%(refname:short)%09%(creatordate:unix)%09%(creatordate:short)",
            "refs/tags",
        ],
    )
    tags = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        try:
            timestamp = int(parts[1])
        except ValueError:
            continue
        tags.append({"tag": parts[0], "timestamp": timestamp, "date": parts[2]})
    return tags
