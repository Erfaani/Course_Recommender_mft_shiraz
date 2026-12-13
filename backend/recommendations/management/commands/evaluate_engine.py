"""Offline evaluation of the recommender and the roadmap planner.

    python manage.py evaluate_engine
    python manage.py evaluate_engine --k 5 --verbose-cases --json out.json

Reads the active catalogue and `evaluation/cases.json`; writes nothing to the
database. The judgements are hand-made and small, so treat the numbers as a
regression alarm for engine changes, not as a measure of real user satisfaction.
"""

from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

from django.core.management.base import BaseCommand

from engine.recommender.dedupe import course_family_key
from engine.recommender.profile import AnswerSet, build_profile
from evaluation.metrics import ndcg_at_k, precision_at_k, prerequisite_report, recall_at_k
from recommendations.services import RecommendationService

CASES_PATH = Path(__file__).resolve().parents[3] / "evaluation" / "cases.json"


def _grade(title: str, case: dict) -> int:
    if any(re.search(pattern, title) for pattern in case["core"]):
        return 2
    if any(re.search(pattern, title) for pattern in case["related"]):
        return 1
    return 0


class Command(BaseCommand):
    help = "Measure ranking and roadmap quality against the labelled cases."

    def add_arguments(self, parser):
        parser.add_argument("--k", type=int, default=5)
        parser.add_argument("--json", dest="json_path", default=None)
        parser.add_argument("--verbose-cases", action="store_true")

    def handle(self, *args, **options):
        k = options["k"]
        data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        service = RecommendationService()
        candidates = service.load_candidates()
        families = {course_family_key(c.title_fa) for c in candidates}

        rows: list[dict] = []
        shown: set[str] = set()
        checked = satisfied = out_of_order = with_path = 0

        for case in data["cases"]:
            profile = build_profile(
                AnswerSet(
                    values={
                        key: value if isinstance(value, list) else [value]
                        for key, value in case["answers"].items()
                    },
                    free_text={"about_you": case["text"]} if case.get("text") else {},
                )
            )
            result = service.engine.recommend(candidates, profile, top_n=k)
            titles = [course_family_key(item.course.title_fa) for item in result.items]
            shown.update(titles)

            ceiling = profile.budget_ceiling_toman
            reachable: dict[str, int] = {}
            for course in candidates:
                price = course.effective_price
                if ceiling is not None and price is not None and price > ceiling:
                    continue
                title = course_family_key(course.title_fa)
                grade = _grade(title, case)
                if grade:
                    reachable[title] = grade

            grades = [_grade(title, case) for title in titles]
            row = {
                "id": case["id"],
                "precision": precision_at_k(grades, k),
                "recall": recall_at_k(grades, len(reachable), k),
                "ndcg": ndcg_at_k(grades, list(reachable.values()), k),
                "titles": titles,
                "paths": [],
            }

            plans = service.plan_paths(candidates, profile, result)
            with_path += bool(plans)
            for plan in plans:
                steps = [course_family_key(s.course.title_fa) for s in plan.steps if s.course]
                a, b, c = prerequisite_report(
                    steps, data["prerequisite_pairs"], plan.declared_requirements
                )
                checked += a
                satisfied += b
                out_of_order += c
                row["paths"].append(steps)
            rows.append(row)

        summary = {
            "engine_version": result.engine_version,
            "cases": len(rows),
            "k": k,
            "precision_at_k": round(statistics.mean(r["precision"] for r in rows), 3),
            "recall_at_k": round(statistics.mean(r["recall"] for r in rows), 3),
            "ndcg_at_k": round(statistics.mean(r["ndcg"] for r in rows), 3),
            "catalogue_coverage": round(len(shown & families) / len(families), 3),
            "cases_with_roadmap": with_path,
            "prerequisites_checked": checked,
            "prerequisites_satisfied_or_declared": satisfied,
            "prerequisites_out_of_order": out_of_order,
            "prerequisite_consistency": round(satisfied / checked, 3) if checked else None,
        }

        if options["verbose_cases"]:
            for row in rows:
                self.stdout.write(
                    f"\n{row['id']}: P={row['precision']:.2f} R={row['recall']:.2f} "
                    f"N={row['ndcg']:.2f}\n  list: {' | '.join(row['titles'])}"
                )
                for path in row["paths"]:
                    self.stdout.write(f"  path: {' > '.join(path)}")
        self.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2))
        if options["json_path"]:
            Path(options["json_path"]).write_text(
                json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
