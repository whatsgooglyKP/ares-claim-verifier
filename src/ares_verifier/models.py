from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class EvidenceRef:
    file_path: str
    commit_sha: str
    line_number: int
    excerpt: str


@dataclass
class RepoEvidence:
    name: str
    path: str
    visibility: Literal["public", "private"]
    project_type: Literal["Personal", "Student"]
    commit_sha: str
    languages: dict[str, int]
    technologies: list[str]
    test_files: list[str]
    has_ci: bool
    live_urls: list[str]
    metrics: list[EvidenceRef]
    readme_summary: str
    all_files: list[str] = field(default_factory=list)
    excluded_reason: str | None = None


@dataclass
class CandidateProfile:
    name: str
    location: str
    verified_skills: dict[str, float]  # skill -> years of experience
    excluded_repos: list[str] = field(default_factory=list)
    excluded_terms: list[str] = field(default_factory=list)


@dataclass
class JobDescription:
    jd_id: str
    company: str
    title: str
    role_level: Literal["internship", "full_time"]
    required_skills: list[str]
    preferred_skills: list[str]
    description: str
    expected_top_repos: list[str] = field(default_factory=list)


@dataclass
class ClaimBullet:
    repo_name: str
    problem: str
    solution: str
    cited_metrics: list[str]
    cited_technologies: list[str]
    evidence_refs: list[EvidenceRef]


@dataclass
class VerificationIssue:
    code: str
    message: str
    field: str


@dataclass
class VerificationResult:
    bullet: ClaimBullet
    status: Literal["VERIFIED", "REVISED_AND_VERIFIED", "REJECTED_FOR_HUMAN_REVIEW"]
    iterations: int
    issues_fixed: list[VerificationIssue] = field(default_factory=list)
    remaining_issues: list[VerificationIssue] = field(default_factory=list)


@dataclass
class RankedProject:
    repo: RepoEvidence
    score: float
    matched_skills: list[str]
    matched_terms: list[str]
    verified_bullets: list[VerificationResult]
