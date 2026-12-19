from __future__ import annotations

import math
import re

from .models import CandidateProfile, JobDescription, RepoEvidence

TOKEN_RE = re.compile(r"[a-zA-Z0-9+#]{2,}")
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "will", "have", "are",
    "you", "our", "using", "build", "work", "team", "experience", "strong", "ability",
}


def _tokenize(text: str) -> set[str]:
    return {t.lower() for t in TOKEN_RE.findall(text) if t.lower() not in STOPWORDS}


def is_eligible_repo(repo: RepoEvidence, profile: CandidateProfile) -> tuple[bool, str | None]:
    if repo.visibility != "public":
        return False, repo.excluded_reason or "Non-public repository excluded"
    if repo.excluded_reason:
        return False, repo.excluded_reason
    if repo.name in set(profile.excluded_repos):
        return False, "Explicitly excluded in candidate profile"
    low_name = repo.name.lower()
    for term in profile.excluded_terms:
        if term.lower() in low_name:
            return False, f"Matches excluded term '{term}'"
    return True, None


def score_repo_for_jd(repo: RepoEvidence, jd: JobDescription) -> tuple[float, list[str], list[str]]:
    repo_tech_lower = {t.lower(): t for t in repo.technologies}
    repo_corpus = " ".join([
        repo.name,
        repo.readme_summary,
        " ".join(repo.technologies),
        " ".join(m.excerpt for m in repo.metrics),
        " ".join(repo.all_files[:150]),
    ])
    repo_tokens = _tokenize(repo_corpus)

    matched_skills: list[str] = []
    score = 0.0

    # Required skills carry highest weight (3.0 each)
    for skill in jd.required_skills:
        s_low = skill.lower()
        if s_low in repo_tech_lower or s_low in repo_tokens or s_low in repo_corpus.lower():
            matched_skills.append(skill)
            score += 3.0

    # Preferred skills carry secondary weight (1.5 each)
    for skill in jd.preferred_skills:
        s_low = skill.lower()
        if s_low in repo_tech_lower or s_low in repo_tokens or s_low in repo_corpus.lower():
            if skill not in matched_skills:
                matched_skills.append(skill)
            score += 1.5

    # Lexical overlap with JD description (bounded TF-like contribution)
    jd_tokens = _tokenize(jd.title + " " + jd.description)
    overlap = sorted(jd_tokens & repo_tokens)
    score += min(4.0, len(overlap) * 0.35)

    # Evidence maturity bonus (tests, verified metrics, CI, live URLs)
    if repo.test_files:
        score += min(1.5, 0.5 + 0.25 * math.log1p(len(repo.test_files)))
    if repo.metrics:
        score += min(1.5, 0.3 * len(repo.metrics))
    if repo.has_ci:
        score += 1.0
    if repo.live_urls:
        score += 0.5

    return round(score, 4), sorted(matched_skills), overlap[:12]


def select_projects_for_jd(
    repos: list[RepoEvidence],
    jd: JobDescription,
    profile: CandidateProfile,
    max_projects: int | None = None,
) -> list[tuple[RepoEvidence, float, list[str], list[str]]]:
    budget = max_projects if max_projects is not None else (3 if jd.role_level == "internship" else 5)
    scored: list[tuple[RepoEvidence, float, list[str], list[str]]] = []
    for repo in repos:
        ok, _ = is_eligible_repo(repo, profile)
        if not ok:
            continue
        score, matched_skills, matched_terms = score_repo_for_jd(repo, jd)
        scored.append((repo, score, matched_skills, matched_terms))

    scored.sort(key=lambda item: (-item[1], item[0].name))
    return scored[:budget]
