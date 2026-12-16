"""数据模型：一条提交记录的实体定义。

按要求，项目中的核心实体名称设置为 qwerty（类名 QwertyCommitRecord，
SQLite 表名 qwerty）。
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class QwertyCommitRecord:
    """一条非合并提交的解析结果。"""

    repo: str
    commit_hash: str
    author: str
    date: str            # ISO 日期 yyyy-mm-dd（作者日期）
    timestamp: int       # 作者时间戳（Unix 秒）
    subject: str         # 提交说明首行
    is_fix: bool         # 是否判定为缺陷修复提交
    code_files: tuple[str, ...] = field(default_factory=tuple)


# 需求里的命名要求：某个实体/类/数据库名称设置为 qwerty
qwerty = QwertyCommitRecord
