from __future__ import annotations

import re
from pathlib import Path

from .models import (
    CandidateProfile,
    ClaimBullet,
    EvidenceRef,
    RepoEvidence,
    VerificationIssue,
    VerificationResult,
)

NUMBER_TOKEN_RE = re.compile(r"\b\d+(?:\.\d+)?%|\b0\.\d{2,3}\b|[+-]0\.\d{2}\b|\b\d{1,3}(?:,\d{3})+\b")
MAX_BULLET_CHARS = 240


def verify_bullet(
    bullet: ClaimBullet,
    repo: RepoEvidence,
    profile: CandidateProfile,
) -> list[VerificationIssue]:
    issues: list[VerificationIssue] = []

    if bullet.repo_name != repo.name:
        issues.append(VerificationIssue("REPO_MISMATCH", f"Bullet targets {bullet.repo_name} but verified against {repo.name}", "repo_name"))

    if repo.visibility != "public":
        issues.append(VerificationIssue("PRIVATE_REPO_LEAK", f"Private repo {repo.name} cannot appear on a resume", "repo_name"))

    if not bullet.evidence_refs:
        issues.append(VerificationIssue("MISSING_EVIDENCE", "Bullet has no file/commit evidence references", "evidence_refs"))

    # 1. Verify every cited file exists in the repo and commit SHA matches
    repo_files_set = set(repo.all_files)
    evidence_corpus_parts: list[str] = []
    for ref in bullet.evidence_refs:
        if ref.commit_sha != repo.commit_sha:
            issues.append(
                VerificationIssue(
                    "STALE_COMMIT",
                    f"Evidence commit {ref.commit_sha} does not match indexed HEAD {repo.commit_sha}",
                    "evidence_refs",
                )
            )
        if ref.file_path not in repo_files_set:
            issues.append(
                VerificationIssue(
                    "MISSING_FILE",
                    f"Cited file '{ref.file_path}' does not exist in {repo.name}",
                    "evidence_refs",
                )
            )
        else:
            evidence_corpus_parts.append(ref.excerpt)
            full_path = Path(repo.path) / ref.file_path
            if full_path.is_file():
                try:
                    evidence_corpus_parts.append(full_path.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    pass

    evidence_corpus = "\n".join(evidence_corpus_parts)
    combined_text = f"{bullet.problem} {bullet.solution}"

    # 2. Verify every numeric metric in problem/solution or cited_metrics exists verbatim in cited evidence
    found_numbers = set(NUMBER_TOKEN_RE.findall(combined_text)) | set(bullet.cited_metrics)
    for num in sorted(found_numbers):
        if num not in evidence_corpus:
            issues.append(
                VerificationIssue(
                    "UNSUPPORTED_METRIC",
                    f"Metric '{num}' is not present in cited evidence for {repo.name}",
                    "solution",
                )
            )

    # 3. Verify every cited technology is grounded in the repo's indexed technologies
    repo_tech_low = {t.lower() for t in repo.technologies}
    for tech in bullet.cited_technologies:
        if tech.lower() not in repo_tech_low:
            issues.append(
                VerificationIssue(
                    "UNGROUNDED_TECHNOLOGY",
                    f"Technology '{tech}' not detected in {repo.name} repository files",
                    "cited_technologies",
                )
            )

    # 4. Forbidden/excluded terms check
    low_combined = combined_text.lower()
    for term in profile.excluded_terms:
        if term.lower() in low_combined:
            issues.append(
                VerificationIssue(
                    "EXCLUDED_TERM",
                    f"Excluded term '{term}' found in bullet text",
                    "solution",
                )
            )

    # 5. Conciseness budget
    if len(bullet.problem) > MAX_BULLET_CHARS:
        issues.append(VerificationIssue("PROBLEM_TOO_LONG", f"Problem exceeds {MAX_BULLET_CHARS} chars", "problem"))
    if len(bullet.solution) > MAX_BULLET_CHARS:
        issues.append(VerificationIssue("SOLUTION_TOO_LONG", f"Solution exceeds {MAX_BULLET_CHARS} chars", "solution"))

    return issues


def draft_grounded_bullet(repo: RepoEvidence, matched_skills: list[str]) -> ClaimBullet:
    """Draft a tight Problem-then-Solution bullet strictly from indexed repository evidence."""
    top_techs = [t for t in matched_skills if t.lower() in {x.lower() for x in repo.technologies}][:4]
    if not top_techs:
        top_techs = repo.technologies[:3]

    refs: list[EvidenceRef] = []
    cited_metrics: list[str] = []
    if repo.metrics:
        first_metric_ref = repo.metrics[0]
        refs.append(first_metric_ref)
        nums = NUMBER_TOKEN_RE.findall(first_metric_ref.excerpt)
        if nums:
            cited_metrics.append(nums[0])
    elif "README.md" in repo.all_files:
        refs.append(EvidenceRef("README.md", repo.commit_sha, 1, repo.readme_summary))
    elif repo.all_files:
        refs.append(EvidenceRef(repo.all_files[0], repo.commit_sha, 1, f"Source file {repo.all_files[0]}"))

    label = f"[{repo.project_type} project]"
    tech_str = ", ".join(top_techs) if top_techs else "Python"
    problem = f"{label} Built {repo.name} to deliver verifiable engineering capabilities using {tech_str}."[:MAX_BULLET_CHARS]

    if cited_metrics and refs:
        solution = (
            f"Implemented in {tech_str} (commit {repo.commit_sha}); verified evidence reports {cited_metrics[0]} "
            f"({refs[0].file_path}:{refs[0].line_number}) with {len(repo.test_files)} test file(s)."
        )[:MAX_BULLET_CHARS]
    else:
        solution = (
            f"Implemented in {tech_str} (commit {repo.commit_sha}) across {len(repo.all_files)} tracked files "
            f"with {len(repo.test_files)} test file(s)."
        )[:MAX_BULLET_CHARS]

    return ClaimBullet(
        repo_name=repo.name,
        problem=problem,
        solution=solution,
        cited_metrics=cited_metrics,
        cited_technologies=top_techs,
        evidence_refs=refs,
    )


def verify_and_revise(
    bullet: ClaimBullet,
    repo: RepoEvidence,
    profile: CandidateProfile,
    max_iters: int = 3,
) -> VerificationResult:
    """Agentic verify-and-revise loop enforcing a hard 0% unsupported-claim guardrail."""
    current = bullet
    fixed_history: list[VerificationIssue] = []

    for iteration in range(1, max_iters + 1):
        issues = verify_bullet(current, repo, profile)
        if not issues:
            status = "VERIFIED" if iteration == 1 else "REVISED_AND_VERIFIED"
            return VerificationResult(
                bullet=current,
                status=status,
                iterations=iteration,
                issues_fixed=fixed_history,
                remaining_issues=[],
            )

        # Hard unfixable violations -> reject immediately for human review
        fatal_codes = {"PRIVATE_REPO_LEAK", "REPO_MISMATCH"}
        if any(i.code in fatal_codes for i in issues):
            return VerificationResult(
                bullet=current,
                status="REJECTED_FOR_HUMAN_REVIEW",
                iterations=iteration,
                issues_fixed=fixed_history,
                remaining_issues=issues,
            )

        fixed_history.extend(issues)
        # Deterministic re-grounding pass: strip ungrounded claims/metrics/techs and re-anchor to verified repo evidence
        valid_refs = [
            ref
            for ref in current.evidence_refs
            if ref.file_path in set(repo.all_files) and ref.commit_sha == repo.commit_sha
        ]
        if not valid_refs:
            valid_refs = repo.metrics[:1] or (
                [EvidenceRef("README.md", repo.commit_sha, 1, repo.readme_summary)]
                if "README.md" in repo.all_files
                else []
            )

        repo_tech_low = {t.lower(): t for t in repo.technologies}
        valid_techs = [repo_tech_low[t.lower()] for t in current.cited_technologies if t.lower() in repo_tech_low]

        if not valid_refs:
            return VerificationResult(
                bullet=current,
                status="REJECTED_FOR_HUMAN_REVIEW",
                iterations=iteration,
                issues_fixed=fixed_history,
                remaining_issues=issues,
            )

        # Rebuild strictly from verified evidence (guaranteed zero fabricated numbers or excluded terms)
        current = draft_grounded_bullet(repo, valid_techs)

    final_issues = verify_bullet(current, repo, profile)
    if not final_issues:
        return VerificationResult(
            bullet=current,
            status="REVISED_AND_VERIFIED",
            iterations=max_iters,
            issues_fixed=fixed_history,
            remaining_issues=[],
        )
    return VerificationResult(
        bullet=current,
        status="REJECTED_FOR_HUMAN_REVIEW",
        iterations=max_iters,
        issues_fixed=fixed_history,
        remaining_issues=final_issues,
    )
