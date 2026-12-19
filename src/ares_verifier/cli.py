from __future__ import annotations

import argparse
import json
from pathlib import Path

from .evals import DEFAULT_PROFILE, evaluate_benchmark, format_metrics_json
from .indexer import index_workspace, save_index
from .models import JobDescription
from .ranker import select_projects_for_jd
from .verifier import draft_grounded_bullet, verify_and_revise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ares-verifier", description="Evidence-grounded project selection and claim-verification agent.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_idx = sub.add_parser("index", help="Index local Git repositories into a deterministic evidence JSON.")
    p_idx.add_argument("--clones-dir", type=Path, required=True)
    p_idx.add_argument("--out", type=Path, required=True)

    p_eval = sub.add_parser("eval", help="Run the offline JD retrieval + 0% hallucination benchmark suite.")
    p_eval.add_argument("--clones-dir", type=Path, required=True)

    p_sel = sub.add_parser("select", help="Select and verify projects for a target JD.")
    p_sel.add_argument("--clones-dir", type=Path, required=True)
    p_sel.add_argument("--title", required=True)
    p_sel.add_argument("--company", default="TargetCompany")
    p_sel.add_argument("--role-level", choices=["internship", "full_time"], default="internship")
    p_sel.add_argument("--skills", required=True, help="Comma-separated required skills")
    p_sel.add_argument("--description", default="")

    args = parser.parse_args(argv)

    if args.cmd == "index":
        repos = index_workspace(args.clones_dir)
        save_index(repos, args.out)
        print(f"Indexed {len(repos)} repositories -> {args.out}")
        return 0

    if args.cmd == "eval":
        metrics = evaluate_benchmark(args.clones_dir)
        print(format_metrics_json(metrics))
        if metrics.unsupported_claim_rate > 0.0 or metrics.adversarial_catch_rate < 1.0 or not metrics.deterministic_repro_passed:
            return 1
        return 0

    if args.cmd == "select":
        repos = index_workspace(args.clones_dir)
        jd = JobDescription(
            jd_id="cli-jd",
            company=args.company,
            title=args.title,
            role_level=args.role_level,
            required_skills=[s.strip() for s in args.skills.split(",") if s.strip()],
            preferred_skills=[],
            description=args.description,
        )
        selected = select_projects_for_jd(repos, jd, DEFAULT_PROFILE)
        out = []
        for repo, score, matched_skills, _ in selected:
            draft = draft_grounded_bullet(repo, matched_skills)
            ver = verify_and_revise(draft, repo, DEFAULT_PROFILE)
            out.append({
                "repo": repo.name,
                "project_type": repo.project_type,
                "score": score,
                "matched_skills": matched_skills,
                "verification_status": ver.status,
                "problem": ver.bullet.problem,
                "solution": ver.bullet.solution,
            })
        print(json.dumps(out, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
