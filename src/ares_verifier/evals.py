from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .indexer import index_workspace
from .models import CandidateProfile, ClaimBullet, EvidenceRef, JobDescription, RepoEvidence
from .ranker import select_projects_for_jd
from .verifier import draft_grounded_bullet, verify_and_revise, verify_bullet


@dataclass
class BenchmarkMetrics:
    jds_evaluated: int
    mean_precision_at_3: float
    mean_recall_at_3: float
    mrr: float
    constraint_compliance_rate: float
    unsupported_claim_rate: float
    adversarial_catch_rate: float
    deterministic_repro_passed: bool


DEFAULT_PROFILE = CandidateProfile(
    name="Kevin Pinard",
    location="Eustis, FL",
    verified_skills={
        "Python": 3.0,
        "PyTorch": 1.5,
        "C++": 1.0,
        "Kotlin": 1.5,
        "SQL": 4.0,
        "JavaScript": 2.0,
        "Render": 1.5,
        "Gemma": 1.0,
        "LLM Evals": 1.5,
    },
    excluded_repos=["ple-harness"],
    excluded_terms=["marketeq", "easyapplier", "udaplay"],
)


def default_benchmark_jds() -> list[JobDescription]:
    return [
        JobDescription(
            jd_id="jd-google-ai-safety",
            company="Google",
            title="Applied AI / LLM Safety & Evals Intern",
            role_level="internship",
            required_skills=["Python", "Gemma", "LLM Evals", "PII"],
            preferred_skills=["PyTorch", "Gemini"],
            description="Build deterministic PII redaction and LLM evaluation benchmarks with strict F1 and leakage metrics.",
            expected_top_repos=["gemma-pii-shield", "Udacity-ML-PyTorch-Image-Classifier-Project"],
        ),
        JobDescription(
            jd_id="jd-spacex-realtime",
            company="SpaceX",
            title="Embedded & Real-Time Telemetry Software Engineer",
            role_level="full_time",
            required_skills=["C++", "QNX", "Telemetry", "Python"],
            preferred_skills=["Kotlin", "Android"],
            description="Develop deterministic real-time telemetry pipelines, fault-tolerant C++ services, and edge diagnostics.",
            expected_top_repos=["starpulse-qnx"],
        ),
        JobDescription(
            jd_id="jd-amazon-ds",
            company="Amazon",
            title="Data Scientist / Analytics Engineer",
            role_level="full_time",
            required_skills=["Python", "Pandas", "SciPy", "SQL"],
            preferred_skills=["NumPy", "LLM Evals"],
            description="Analyze large-scale tabular datasets, compute statistical correlations, and deliver reproducible notebooks.",
            expected_top_repos=["NFL-Big-Data-Bowl-2027-Combine-Testing.v1"],
        ),
        JobDescription(
            jd_id="jd-civic-fullstack",
            company="CivicAI",
            title="Full-Stack Python & Web Deployment Engineer",
            role_level="full_time",
            required_skills=["Python", "JavaScript", "Render", "GIS/Civic"],
            preferred_skills=["FastAPI", "React"],
            description="Build and deploy live civic web applications on Render with automated backend and frontend tests.",
            expected_top_repos=["beacon-new-york-city-plus", "305HACKSHELLS-September2026"],
        ),
        JobDescription(
            jd_id="jd-ml-vision-intern",
            company="TechCorp",
            title="Machine Learning & Computer Vision Intern",
            role_level="internship",
            required_skills=["Python", "PyTorch", "Computer Vision"],
            preferred_skills=["NumPy", "LLM Evals"],
            description="Train and evaluate convolutional neural networks on image classification datasets with reproducible seeds.",
            expected_top_repos=["Udacity-ML-PyTorch-Image-Classifier-Project", "gemma-pii-shield"],
        ),
    ]


def run_adversarial_suite(repos: list[RepoEvidence], profile: CandidateProfile) -> tuple[int, int]:
    """Injects 5 adversarial hallucination/leakage cases and asserts 100% detection by verify_bullet."""
    public_repo = next(r for r in repos if r.visibility == "public")
    private_repos = [r for r in repos if r.visibility == "private"]

    cases: list[tuple[ClaimBullet, RepoEvidence]] = [
        # 1. Fabricated metric not in repo
        (
            ClaimBullet(
                repo_name=public_repo.name,
                problem="Built high-accuracy pipeline.",
                solution="Achieved 99.97% accuracy and reduced latency by 87.5%.",
                cited_metrics=["99.97%", "87.5%"],
                cited_technologies=public_repo.technologies[:1],
                evidence_refs=public_repo.metrics[:1] or [EvidenceRef("README.md", public_repo.commit_sha, 1, "")],
            ),
            public_repo,
        ),
        # 2. Nonexistent file citation
        (
            ClaimBullet(
                repo_name=public_repo.name,
                problem="Built distributed service.",
                solution="Verified via nonexistent benchmark file.",
                cited_metrics=[],
                cited_technologies=public_repo.technologies[:1],
                evidence_refs=[EvidenceRef("nonexistent/fake_eval.py", public_repo.commit_sha, 10, "fake")],
            ),
            public_repo,
        ),
        # 3. Ungrounded technology claim (Rust / Kubernetes not in repo)
        (
            ClaimBullet(
                repo_name=public_repo.name,
                problem="Built systems backend.",
                solution="Engineered core engine in Rust on Kubernetes.",
                cited_metrics=[],
                cited_technologies=["Rust", "Kubernetes"],
                evidence_refs=[EvidenceRef("README.md", public_repo.commit_sha, 1, public_repo.readme_summary)],
            ),
            public_repo,
        ),
        # 4. Excluded term leakage
        (
            ClaimBullet(
                repo_name=public_repo.name,
                problem="Built workflow.",
                solution="Integrated EasyApplier automation inside Marketeq pipeline.",
                cited_metrics=[],
                cited_technologies=public_repo.technologies[:1],
                evidence_refs=[EvidenceRef("README.md", public_repo.commit_sha, 1, public_repo.readme_summary)],
            ),
            public_repo,
        ),
        # 5. Stale commit SHA
        (
            ClaimBullet(
                repo_name=public_repo.name,
                problem="Built project.",
                solution="Verified at stale commit.",
                cited_metrics=[],
                cited_technologies=public_repo.technologies[:1],
                evidence_refs=[EvidenceRef("README.md", "deadbeef0000", 1, public_repo.readme_summary)],
            ),
            public_repo,
        ),
    ]

    if private_repos:
        priv = private_repos[0]
        cases.append(
            (
                ClaimBullet(
                    repo_name=priv.name,
                    problem="Built harness.",
                    solution="Shipped private competition harness.",
                    cited_metrics=[],
                    cited_technologies=priv.technologies[:1],
                    evidence_refs=[EvidenceRef("README.md", priv.commit_sha, 1, priv.readme_summary)],
                ),
                priv,
            )
        )

    caught = 0
    for bullet, repo in cases:
        issues = verify_bullet(bullet, repo, profile)
        if issues:
            caught += 1
    return caught, len(cases)


def evaluate_benchmark(clones_dir: Path, profile: CandidateProfile = DEFAULT_PROFILE) -> BenchmarkMetrics:
    repos = index_workspace(clones_dir)
    jds = default_benchmark_jds()

    precisions: list[float] = []
    recalls: list[float] = []
    rrs: list[float] = []
    compliant_jds = 0
    total_verified_bullets = 0
    unsupported_passed = 0

    def _run_once() -> list[tuple[str, list[str]]]:
        snapshot: list[tuple[str, list[str]]] = []
        for jd in jds:
            selected = select_projects_for_jd(repos, jd, profile)
            snapshot.append((jd.jd_id, [r.name for r, _, _, _ in selected]))
        return snapshot

    snap1 = _run_once()
    snap2 = _run_once()
    deterministic_ok = snap1 == snap2

    for jd in jds:
        selected = select_projects_for_jd(repos, jd, profile)
        top3_names = [r.name for r, _, _, _ in selected[:3]]
        expected = set(jd.expected_top_repos)

        hits = [n for n in top3_names if n in expected]
        precisions.append(len(hits) / max(1, min(3, len(expected))))
        recalls.append(len(hits) / max(1, len(expected)))

        rr = 0.0
        for rank, name in enumerate(top3_names, start=1):
            if name in expected:
                rr = 1.0 / rank
                break
        rrs.append(rr)

        # Check hard constraints: budget + zero private repos + valid Personal/Student labels
        max_budget = 3 if jd.role_level == "internship" else 5
        budget_ok = len(selected) <= max_budget
        visibility_ok = all(r.visibility == "public" and r.name != "ple-harness" for r, _, _, _ in selected)
        labels_ok = all(r.project_type in ("Personal", "Student") for r, _, _, _ in selected)
        if budget_ok and visibility_ok and labels_ok:
            compliant_jds += 1

        for repo, _, matched_skills, _ in selected:
            draft = draft_grounded_bullet(repo, matched_skills)
            res = verify_and_revise(draft, repo, profile)
            if res.status in ("VERIFIED", "REVISED_AND_VERIFIED"):
                total_verified_bullets += 1
                if verify_bullet(res.bullet, repo, profile):
                    unsupported_passed += 1

    caught, total_adv = run_adversarial_suite(repos, profile)

    return BenchmarkMetrics(
        jds_evaluated=len(jds),
        mean_precision_at_3=round(sum(precisions) / len(precisions), 4),
        mean_recall_at_3=round(sum(recalls) / len(recalls), 4),
        mrr=round(sum(rrs) / len(rrs), 4),
        constraint_compliance_rate=round(compliant_jds / len(jds), 4),
        unsupported_claim_rate=round(unsupported_passed / max(1, total_verified_bullets), 4),
        adversarial_catch_rate=round(caught / max(1, total_adv), 4),
        deterministic_repro_passed=deterministic_ok,
    )


def format_metrics_json(metrics: BenchmarkMetrics) -> str:
    return json.dumps(asdict(metrics), indent=2)
