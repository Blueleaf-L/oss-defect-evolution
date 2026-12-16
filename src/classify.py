"""提交分类规则：把“缺陷修复提交”从全部提交里挑出来。

判定需要同时满足三条：
1. 提交说明首行含修复类关键词（fix / bug / crash / regression / hotfix）；
2. 提交说明不含“非缺陷”噪声词（typo / docs / lint / typing / build / CI / test 等）；
3. 改动里至少有一个位于源码根目录下的 .py 文件（排除只改文档或测试的提交）。
"""
from __future__ import annotations

import re

FIX_PATTERN = re.compile(
    r"(\bfix(es|ed|ing)?\b|\bbug(s|fix)?\b|\bcrash(es|ed)?\b|\bregression\b|\bhotfix\b)",
    re.IGNORECASE,
)

NOISE_PATTERN = re.compile(
    r"(\btypo(s|graphical)?\b|\bdocs?\b|\bdocumentation\b|\blint\b|\blinting\b|\bpep8?\b"
    r"|\bstyle\b|\bformat(ting)?\b|\btyping\b|\btype[- ]hints?\b|\bmypy\b|\bci\b"
    r"|\bbuild\b|\bcodespell\b|\blinks?\b|\btests?\b|\bpytest\b|\btest suite\b|\bcoverage\b)",
    re.IGNORECASE,
)


def is_fix_subject(subject: str) -> bool:
    """提交说明是否含修复类关键词。"""
    return bool(FIX_PATTERN.search(subject))


def is_noise_subject(subject: str) -> bool:
    """提交说明是否更像文档/格式/构建类改动而非缺陷修复。"""
    return bool(NOISE_PATTERN.search(subject))


def code_files_of(files: list[str] | tuple[str, ...], code_roots: tuple[str, ...]) -> tuple[str, ...]:
    """挑出位于源码根目录下的 Python 源文件。"""
    result = []
    for path in files:
        if path.endswith(".py") and any(path.startswith(root) for root in code_roots):
            result.append(path)
    return tuple(result)


def classify_commit(subject: str, files: list[str] | tuple[str, ...], code_roots: tuple[str, ...]) -> bool:
    """综合三条规则判断是否为缺陷修复提交。"""
    if not is_fix_subject(subject):
        return False
    if is_noise_subject(subject):
        return False
    return len(code_files_of(files, code_roots)) > 0
