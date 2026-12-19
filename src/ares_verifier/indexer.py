from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from .models import EvidenceRef, RepoEvidence

EXT_TO_LANG = {
    ".py": "Python",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".c": "C",
    ".h": "C/C++",
    ".hpp": "C++",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".jsx": "JavaScript",
    ".sql": "SQL",
    ".sh": "Shell",
    ".ipynb": "Jupyter/Python",
    ".html": "HTML",
    ".css": "CSS",
}

TECH_PATTERNS: dict[str, re.Pattern[str]] = {
    "Python": re.compile(r"\bpython\b", re.I),
    "PyTorch": re.compile(r"\bpytorch\b|\btorch\b", re.I),
    "C++": re.compile(r"\bc\+\+\b|\bcpp\b|\bqnx\b", re.I),
    "QNX": re.compile(r"\bqnx\b", re.I),
    "Kotlin": re.compile(r"\bkotlin\b", re.I),
    "Android": re.compile(r"\bandroid\b|\bgradle\b", re.I),
    "FastAPI": re.compile(r"\bfastapi\b", re.I),
    "Flask": re.compile(r"\bflask\b", re.I),
    "React": re.compile(r"\breact\b", re.I),
    "JavaScript": re.compile(r"\bjavascript\b|\.js\b", re.I),
    "SQL": re.compile(r"\bsql\b|\bsqlite\b|\bpostgres", re.I),
    "Docker": re.compile(r"\bdocker\b|dockerfile", re.I),
    "Render": re.compile(r"\brender\.com\b|\bonrender\.com\b|render\.yaml", re.I),
    "Gemini": re.compile(r"\bgemini\b", re.I),
    "Gemma": re.compile(r"\bgemma\b", re.I),
    "PII": re.compile(r"\bpii\b|\bpresidio\b|\bredact", re.I),
    "Pandas": re.compile(r"\bpandas\b", re.I),
    "NumPy": re.compile(r"\bnumpy\b", re.I),
    "SciPy": re.compile(r"\bscipy\b|\bspearman\b", re.I),
    "Computer Vision": re.compile(r"\bcifar\b|\bcnn\b|\bimage classif|\bcomputer vision\b", re.I),
    "Telemetry": re.compile(r"\btelemetry\b|\bobd\b|\bcan bus\b|\breal-?time\b", re.I),
    "LLM Evals": re.compile(r"\beval\b|\bbenchmark\b|\bf1\b|\bleakage?\b", re.I),
    "AI Agents": re.compile(r"\bagent\b|\bagentic\b|\bmulti-agent\b", re.I),
    "GIS/Civic": re.compile(r"\bnyc\b|\bfood\b|\btransit\b|\bmapping\b|\bleaflet\b", re.I),
}

METRIC_PATTERN = re.compile(
    r"(?:\b\d+(?:\.\d+)?%|\b0\.\d{2,3}\b|[+-]0\.\d{2}\b|\b\d{1,3}(?:,\d{3})+\b|\b\d+(?:\.\d+)?\s*(?:ms|s|Hz|MB|GB|fps)\b)"
)
URL_PATTERN = re.compile(r"https://[a-zA-Z0-9._~:/?#\[\]@!$&'()*+,;=-]+")

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache"}


def _git_head(repo_dir: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo_dir), "rev-parse", "--short=12", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def _is_test_file(rel_path: str) -> bool:
    low = rel_path.lower()
    name = Path(low).name
    return (
        "test" in name
        and any(low.endswith(ext) for ext in (".py", ".kt", ".js", ".ts", ".cpp", ".c"))
        and not low.startswith("docs/")
    )


def index_repository(
    repo_dir: Path,
    visibility: str = "public",
    project_type: str = "Personal",
    excluded_reason: str | None = None,
) -> RepoEvidence:
    commit_sha = _git_head(repo_dir)
    languages: dict[str, int] = {}
    test_files: list[str] = []
    all_files: list[str] = []
    has_ci = False
    readme_text = ""
    readme_path = ""
    metrics: list[EvidenceRef] = []
    live_urls: list[str] = []
    tech_found: set[str] = set()

    for root, dirs, files in os.walk(repo_dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for fname in sorted(files):
            full = Path(root) / fname
            rel = str(full.relative_to(repo_dir))
            all_files.append(rel)
            ext = full.suffix.lower()
            if ext in EXT_TO_LANG:
                lang = EXT_TO_LANG[ext]
                languages[lang] = languages.get(lang, 0) + 1
                tech_found.add(lang)
            if _is_test_file(rel):
                test_files.append(rel)
            if rel.startswith(".github/workflows/") and ext in (".yml", ".yaml"):
                has_ci = True
            if fname.lower() == "readme.md" and not readme_path:
                readme_path = rel
                try:
                    readme_text = full.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    readme_text = ""

    # Detect technologies from file names and README
    corpus = "\n".join(all_files) + "\n" + readme_text[:30000]
    for tech, pat in TECH_PATTERNS.items():
        if pat.search(corpus):
            tech_found.add(tech)

    # Extract verified metric citations from README with exact line numbers
    seen_excerpts: set[str] = set()
    if readme_text and readme_path:
        for idx, raw_line in enumerate(readme_text.splitlines(), start=1):
            line = raw_line.strip()
            if not line or line.startswith("![") or line.startswith("```"):
                continue
            for url in URL_PATTERN.findall(line):
                clean_url = url.rstrip(").,;\"'")
                if any(h in clean_url for h in ("onrender.com", "youtu.be", "youtube.com", "kaggle.com")):
                    if clean_url not in live_urls:
                        live_urls.append(clean_url)
            if METRIC_PATTERN.search(line):
                clipped = line[:180]
                if clipped not in seen_excerpts and len(metrics) < 12:
                    seen_excerpts.add(clipped)
                    metrics.append(
                        EvidenceRef(
                            file_path=readme_path,
                            commit_sha=commit_sha,
                            line_number=idx,
                            excerpt=clipped,
                        )
                    )

    # Extract short README summary (first non-heading prose paragraph)
    summary_lines: list[str] = []
    for raw_line in readme_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("![") or line.startswith("[![") or line.startswith("<"):
            if summary_lines:
                break
            continue
        if "private working repo" in line.lower():
            continue
        summary_lines.append(line)
        if len(" ".join(summary_lines)) > 220:
            break
    readme_summary = " ".join(summary_lines)[:260] or f"Repository {repo_dir.name} at commit {commit_sha}."

    return RepoEvidence(
        name=repo_dir.name,
        path=str(repo_dir),
        visibility="private" if visibility == "private" else "public",
        project_type="Student" if project_type == "Student" else "Personal",
        commit_sha=commit_sha,
        languages=dict(sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))),
        technologies=sorted(tech_found),
        test_files=sorted(test_files),
        has_ci=has_ci,
        live_urls=live_urls[:5],
        metrics=metrics,
        readme_summary=readme_summary,
        all_files=all_files,
        excluded_reason=excluded_reason,
    )


def index_workspace(clones_dir: Path, private_repos: set[str] | None = None, student_repos: set[str] | None = None) -> list[RepoEvidence]:
    private_repos = private_repos or {"ple-harness"}
    student_repos = student_repos or {"Udacity-ML-PyTorch-Image-Classifier-Project"}
    results: list[RepoEvidence] = []
    for child in sorted(clones_dir.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        is_priv = child.name in private_repos
        ptype = "Student" if child.name in student_repos else "Personal"
        reason = "Private repository with unverified redistribution/secret cleanup blocker" if is_priv else None
        results.append(index_repository(child, visibility="private" if is_priv else "public", project_type=ptype, excluded_reason=reason))
    return results


def save_index(repos: list[RepoEvidence], out_path: Path) -> None:
    payload = [
        {
            "name": r.name,
            "path": r.path,
            "visibility": r.visibility,
            "project_type": r.project_type,
            "commit_sha": r.commit_sha,
            "languages": r.languages,
            "technologies": r.technologies,
            "test_file_count": len(r.test_files),
            "test_files": r.test_files[:20],
            "has_ci": r.has_ci,
            "live_urls": r.live_urls,
            "metrics": [
                {
                    "file_path": m.file_path,
                    "commit_sha": m.commit_sha,
                    "line_number": m.line_number,
                    "excerpt": m.excerpt,
                }
                for m in r.metrics
            ],
            "readme_summary": r.readme_summary,
            "excluded_reason": r.excluded_reason,
        }
        for r in repos
    ]
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
