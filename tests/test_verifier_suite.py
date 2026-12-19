from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from ares_verifier.evals import DEFAULT_PROFILE, evaluate_benchmark, run_adversarial_suite
from ares_verifier.indexer import index_repository
from ares_verifier.models import ClaimBullet, EvidenceRef, JobDescription
from ares_verifier.ranker import select_projects_for_jd
from ares_verifier.verifier import draft_grounded_bullet, verify_and_revise, verify_bullet


def _make_mock_repo(base: Path, name: str, readme: str, files: dict[str, str]) -> Path:
    repo = base / name
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "README.md").write_text(readme, encoding="utf-8")
    for rel, content in files.items():
        fp = repo / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "ci@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "CI"], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
    return repo


class TestAresClaimVerifier(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.pii_dir = _make_mock_repo(
            self.root,
            "gemma-pii-shield",
            "# Gemma PII Shield\nAchieves strict F1 0.764 and 16.9% leak rate on PII evals with Python and Gemma.\n",
            {"tests/test_eval.py": "def test_ok(): assert True\n", "app.py": "import re\n"},
        )
        self.qnx_dir = _make_mock_repo(
            self.root,
            "starpulse-qnx",
            "# StarPulse QNX\nReal-time C++ QNX telemetry engine with 12.4 ms p99 latency.\n",
            {"src/main.cpp": "int main() { return 0; }\n", "tests/TelemetryTest.kt": "class TelemetryTest {}\n"},
        )
        self.priv_dir = _make_mock_repo(
            self.root,
            "ple-harness",
            "# Private Harness\nPrivate competition harness.\n",
            {"harness.py": "print('private')\n"},
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_private_repo_is_never_selected(self) -> None:
        repos = [
            index_repository(self.pii_dir, visibility="public"),
            index_repository(self.qnx_dir, visibility="public"),
            index_repository(self.priv_dir, visibility="private", excluded_reason="Private blocker"),
        ]
        jd = JobDescription(
            jd_id="test-1",
            company="Google",
            title="AI Safety Intern",
            role_level="internship",
            required_skills=["Python", "Gemma", "PII"],
            preferred_skills=["LLM Evals"],
            description="Build PII redaction and evaluation harness.",
        )
        selected = select_projects_for_jd(repos, jd, DEFAULT_PROFILE)
        names = [r.name for r, _, _, _ in selected]
        self.assertNotIn("ple-harness", names)
        self.assertEqual(names[0], "gemma-pii-shield")

    def test_verifier_catches_hallucinated_metric_and_revises_to_zero_unsupported(self) -> None:
        repo = index_repository(self.pii_dir, visibility="public")
        bad_bullet = ClaimBullet(
            repo_name=repo.name,
            problem="Built PII redaction.",
            solution="Achieved 99.99% F1 using Rust and Kubernetes.",
            cited_metrics=["99.99%"],
            cited_technologies=["Rust", "Kubernetes"],
            evidence_refs=repo.metrics[:1],
        )
        initial_issues = verify_bullet(bad_bullet, repo, DEFAULT_PROFILE)
        codes = {i.code for i in initial_issues}
        self.assertIn("UNSUPPORTED_METRIC", codes)
        self.assertIn("UNGROUNDED_TECHNOLOGY", codes)

        revised = verify_and_revise(bad_bullet, repo, DEFAULT_PROFILE)
        self.assertEqual(revised.status, "REVISED_AND_VERIFIED")
        self.assertEqual(verify_bullet(revised.bullet, repo, DEFAULT_PROFILE), [])

    def test_private_repo_bullet_is_rejected_for_human_review(self) -> None:
        priv = index_repository(self.priv_dir, visibility="private", excluded_reason="Private")
        draft = draft_grounded_bullet(priv, ["Python"])
        res = verify_and_revise(draft, priv, DEFAULT_PROFILE)
        self.assertEqual(res.status, "REJECTED_FOR_HUMAN_REVIEW")
        self.assertTrue(any(i.code == "PRIVATE_REPO_LEAK" for i in res.remaining_issues))

    def test_adversarial_suite_catches_100_percent(self) -> None:
        repos = [
            index_repository(self.pii_dir, visibility="public"),
            index_repository(self.priv_dir, visibility="private", excluded_reason="Private"),
        ]
        caught, total = run_adversarial_suite(repos, DEFAULT_PROFILE)
        self.assertEqual(caught, total)

    def test_offline_benchmark_on_mock_workspace(self) -> None:
        metrics = evaluate_benchmark(self.root)
        self.assertEqual(metrics.unsupported_claim_rate, 0.0)
        self.assertEqual(metrics.adversarial_catch_rate, 1.0)
        self.assertEqual(metrics.constraint_compliance_rate, 1.0)
        self.assertTrue(metrics.deterministic_repro_passed)


if __name__ == "__main__":
    unittest.main()
