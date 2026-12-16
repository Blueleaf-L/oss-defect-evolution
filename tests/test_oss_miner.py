"""分析器单元测试：分类规则、读取、指标、blame 潜伏时长、存储与契约。"""
from __future__ import annotations

import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.blame_analysis import collect_latent_samples, parse_removed_hunks
from src.classify import classify_commit, code_files_of, is_fix_subject, is_noise_subject
from src.git_reader import read_commits, read_tags, run_git
from src.metrics import (
    author_concentration,
    author_cumulative,
    fix_ratio_by_year,
    hotspot_files,
    release_window_stats,
    summarize_latent,
)
from src.model import QwertyCommitRecord, qwerty
from src.storage import save_commits


def git(repo: Path, args: list[str], date: str | None = None) -> None:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    if date:
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.autocrlf=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def build_fixture_repo(repo: Path) -> None:
    """造一个提交时间确定的小仓库，模拟真实的修复历史。"""
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, ["init", "-q"])
    git(repo, ["symbolic-ref", "HEAD", "refs/heads/main"])
    git(repo, ["config", "user.name", "Toy Dev"])
    git(repo, ["config", "user.email", "toy@example.com"])
    git(repo, ["config", "commit.gpgsign", "false"])

    write(repo / "pkg" / "app.py", "def value():\n    return 1\n")
    write(repo / "README.md", "# toy\n")
    git(repo, ["add", "-A"])
    git(repo, ["commit", "-q", "-m", "chore: init"], "2024-01-01T00:00:00+0000")

    write(repo / "pkg" / "app.py", "def value():\n    return 2\n")
    git(repo, ["add", "-A"])
    git(repo, ["commit", "-q", "-m", "feat: change value"], "2024-01-11T00:00:00+0000")
    git(repo, ["tag", "-a", "v0.1", "-m", "v0.1"], "2024-01-12T00:00:00+0000")

    write(repo / "pkg" / "app.py", "def value():\n    return 3\n")
    git(repo, ["add", "-A"])
    git(repo, ["commit", "-q", "-m", "Fix crash when value missing"], "2024-02-10T00:00:00+0000")

    write(repo / "README.md", "# toy\nfixed typo\n")
    git(repo, ["add", "-A"])
    git(repo, ["commit", "-q", "-m", "Fix typo in docs"], "2024-03-01T00:00:00+0000")

    write(repo / "tests" / "test_app.py", "def test_value():\n    assert True\n")
    git(repo, ["add", "-A"])
    git(repo, ["commit", "-q", "-m", "Fix test failure"], "2024-03-05T00:00:00+0000")

    write(repo / "pkg" / "app.py", "def value():\n    return 4\n")
    write(repo / "tests" / "test_app.py", "def test_value():\n    assert True\n")
    git(repo, ["add", "-A"])
    git(repo, ["commit", "-q", "-m", "Fix wrong return value"], "2024-03-10T00:00:00+0000")


class TestClassify(unittest.TestCase):
    def test_fix_pattern(self):
        for subject in ["Fix crash", "fixes #31", "Bugfix naming", "hotfix: patch", "regression in parser"]:
            self.assertTrue(is_fix_subject(subject), subject)
        for subject in ["Add feature", "Update docs", "Refactor parser"]:
            self.assertFalse(is_fix_subject(subject), subject)

    def test_noise_pattern(self):
        for subject in ["Fix typo", "fix docs link", "Fix lint", "fix typing", "Fix test failure", "Fix CI build"]:
            self.assertTrue(is_noise_subject(subject), subject)
        self.assertFalse(is_noise_subject("Fix crash when value missing"))

    def test_code_files_filter(self):
        files = ["pkg/app.py", "tests/test_app.py", "README.md", "pkg/data.json"]
        self.assertEqual(code_files_of(files, ("pkg/",)), ("pkg/app.py",))

    def test_test_paths_excluded(self):
        files = [
            "pkg/app.py",
            "pkg/testsuite/basic.py",
            "pkg/tests/helpers.py",
            "pkg/test_app.py",
        ]
        self.assertEqual(code_files_of(files, ("pkg/",)), ("pkg/app.py",))

    def test_classify_requires_all_three(self):
        self.assertTrue(classify_commit("Fix crash", ["pkg/app.py"], ("pkg/",)))
        self.assertFalse(classify_commit("Fix crash", ["docs/guide.rst"], ("pkg/",)))
        self.assertFalse(classify_commit("Fix typo in pkg/app.py", ["pkg/app.py"], ("pkg/",)))
        self.assertFalse(classify_commit("Add feature", ["pkg/app.py"], ("pkg/",)))


class TestReaderAndBlame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        cls.repo = cls.root / "toy"
        build_fixture_repo(cls.repo)
        cls.records = read_commits("toy", str(cls.repo), ("pkg/",))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_read_commits_counts(self):
        self.assertEqual(len(self.records), 6)
        fixes = [r for r in self.records if r.is_fix]
        self.assertEqual(len(fixes), 2)
        self.assertEqual({r.subject for r in fixes}, {"Fix crash when value missing", "Fix wrong return value"})

    def test_record_fields(self):
        first = self.records[-1]
        self.assertEqual(first.subject, "chore: init")
        self.assertFalse(first.is_fix)
        self.assertEqual(first.date, "2024-01-01")
        self.assertEqual(len(first.commit_hash), 40)

    def test_read_tags(self):
        tags = read_tags(str(self.repo))
        self.assertEqual(len(tags), 1)
        self.assertEqual(tags[0]["tag"], "v0.1")

    def test_parse_removed_hunks(self):
        diff = (
            "diff --git a/pkg/app.py b/pkg/app.py\n"
            "--- a/pkg/app.py\n"
            "+++ b/pkg/app.py\n"
            "@@ -2,2 +2,0 @@\n"
            "-    return 2\n"
            "@@ -10 +9 @@\n"
            "-old\n"
            "+new\n"
            "diff --git a/new.py b/new.py\n"
            "--- /dev/null\n"
            "+++ b/new.py\n"
            "@@ -0,0 +1,2 @@\n"
            "+x\n"
        )
        self.assertEqual(parse_removed_hunks(diff), [("pkg/app.py", 2, 3), ("pkg/app.py", 10, 10)])

    def test_latent_samples(self):
        result = collect_latent_samples("toy", str(self.repo), self.records, ("pkg/",))
        samples = result["samples"]
        self.assertGreaterEqual(result["blame_calls"], 1)
        crash_samples = [s for s in samples if s["fix_hash"] == self.records[3].commit_hash]
        self.assertTrue(crash_samples)
        # 第一次修复改的是 2024-01-11 写的行 -> 2024-02-10 - 2024-01-11 = 30 天
        self.assertAlmostEqual(crash_samples[0]["latent_days"], 30.0, delta=0.01)

    def test_run_git_contract(self):
        with self.assertRaises(Exception):
            run_git(str(self.repo), [])


class TestMetrics(unittest.TestCase):
    def make_records(self):
        return [
            QwertyCommitRecord("x", "a" * 40, "Alice", "2024-01-02", 1704153600, "init", False, ()),
            QwertyCommitRecord("x", "b" * 40, "Alice", "2024-02-02", 1706832000, "Fix crash", True, ("pkg/a.py", "pkg/b.py")),
            QwertyCommitRecord("x", "c" * 40, "Bob", "2024-03-02", 1709337600, "Fix wrong value", True, ("pkg/a.py",)),
            QwertyCommitRecord("x", "d" * 40, "Bob", "2024-03-05", 1709596800, "add feature", False, ("pkg/b.py",)),
            QwertyCommitRecord("x", "e" * 40, "Cara", "2024-03-20", 1710892800, "Fix crash again", True, ("pkg/a.py",)),
        ]

    def test_fix_ratio_by_year(self):
        rows = fix_ratio_by_year(self.make_records())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["year"], 2024)
        self.assertEqual(rows[0]["total"], 5)
        self.assertEqual(rows[0]["fixes"], 3)
        self.assertAlmostEqual(rows[0]["fix_ratio"], 0.6)

    def test_hotspots(self):
        rows = hotspot_files(self.make_records(), top_n=2)
        self.assertEqual(rows[0]["file"], "pkg/a.py")
        self.assertEqual(rows[0]["fix_commits"], 3)
        self.assertEqual(rows[1]["file"], "pkg/b.py")
        self.assertEqual(rows[1]["fix_commits"], 1)

    def test_author_concentration(self):
        result = author_concentration(self.make_records())
        self.assertEqual(result["fix_commits"], 3)
        self.assertEqual(result["authors"], 3)
        self.assertEqual(result["bus_factor"], 2)
        self.assertAlmostEqual(result["top1_share"], 1 / 3, places=4)
        curve = author_cumulative(self.make_records())
        self.assertEqual(len(curve), 3)
        self.assertAlmostEqual(curve[-1], 1.0)

    def test_release_window(self):
        records = self.make_records()
        tags = [{"tag": "v1", "timestamp": 1706745600, "date": "2024-02-01"}]  # 2024-02-01
        stats = release_window_stats(records, tags, window_days=30)
        self.assertEqual(stats["windows"], 1)
        # 窗口 [2/1, 3/2) 只含 2/2 的一条修复；全期 47 天共 3 条修复
        self.assertEqual(stats["windows"], 1)
        self.assertAlmostEqual(stats["mean_multiple"], (1 / 30) / (3 / 47), places=4)

    def test_summarize_latent(self):
        samples = [
            {"fix_hash": "b", "latent_days": 10.0},
            {"fix_hash": "b", "latent_days": 30.0},
            {"fix_hash": "c", "latent_days": 2.0},
        ]
        summary = summarize_latent(samples)
        self.assertEqual(summary["fix_commits"], 2)
        self.assertEqual(summary["line_samples"], 3)
        # 两条修复提交各自的中位数是 20 和 2，二者中位数 = 11
        self.assertAlmostEqual(summary["median_days"], 11.0)

    def test_qwerty_alias(self):
        self.assertIs(qwerty, QwertyCommitRecord)


class TestConfigAndPlotting(unittest.TestCase):
    def test_config(self):
        from src.config import DATA_DIR, REPOS

        self.assertEqual(set(REPOS), {"flask", "requests"})
        self.assertIn("src/flask/", REPOS["flask"]["code_roots"])
        self.assertIn("src/requests/", REPOS["requests"]["code_roots"])
        self.assertEqual(DATA_DIR.name, "data")

    def test_all_figures_created(self):
        from src.plotting import (
            plot_author_curves,
            plot_fix_ratio,
            plot_hotspots,
            plot_latent_box,
            plot_release_window,
        )

        by_year = {
            "flask": [
                {"year": 2023, "total": 10, "fixes": 2, "fix_ratio": 0.2},
                {"year": 2024, "total": 20, "fixes": 5, "fix_ratio": 0.25},
            ],
            "requests": [
                {"year": 2023, "total": 8, "fixes": 1, "fix_ratio": 0.125},
                {"year": 2024, "total": 16, "fixes": 3, "fix_ratio": 0.1875},
            ],
        }
        release = {
            "flask": {"windows": 3, "mean_multiple": 1.5, "median_multiple": 1.2},
            "requests": {"windows": 4, "mean_multiple": 1.8, "median_multiple": 1.4},
        }
        latent = {
            "flask": {"median_days": 12.0, "fix_commits": 5, "per_commit_medians": [1, 5, 12, 20, 100]},
            "requests": {"median_days": 8.0, "fix_commits": 4, "per_commit_medians": [0, 2, 8, 30]},
        }
        hotspots = {
            "flask": [{"file": "flask/app.py", "fix_commits": 5, "share": 0.5}],
            "requests": [{"file": "requests/models.py", "fix_commits": 9, "share": 0.6}],
        }
        curves = {"flask": [0.5, 1.0], "requests": [0.3, 0.6, 1.0]}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            plot_fix_ratio(by_year, out / "fig1.png")
            plot_release_window(release, out / "fig2.png")
            plot_latent_box(latent, out / "fig3.png")
            plot_hotspots(hotspots, out / "fig4.png")
            plot_author_curves(curves, {"flask": 1, "requests": 2}, out / "fig5.png")
            for name in ["fig1.png", "fig2.png", "fig3.png", "fig4.png", "fig5.png"]:
                path = out / name
                self.assertTrue(path.exists(), name)
                self.assertGreater(path.stat().st_size, 5000, name)


class TestStorage(unittest.TestCase):
    def test_table_named_qwerty(self):
        records = TestMetrics().make_records()
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "qwerty.db"
            written = save_commits(str(db), records)
            self.assertEqual(written, 5)
            conn = sqlite3.connect(str(db))
            count = conn.execute("SELECT COUNT(*) FROM qwerty").fetchone()[0]
            fixes = conn.execute("SELECT COUNT(*) FROM qwerty WHERE is_fix = 1").fetchone()[0]
            conn.close()
            self.assertEqual(count, 5)
            self.assertEqual(fixes, 3)


if __name__ == "__main__":
    unittest.main()
