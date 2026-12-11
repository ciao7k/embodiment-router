"""Run the fixed offline Phase 4 suite and write its complete auditable result."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.embodiment_router.evaluation import EvaluationService
from backend.embodiment_router.models import EvaluationRequest
from backend.embodiment_router.storage import Repository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="JSON report path; parent directories are created")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="embodiment-evaluation-cli-") as directory:
        repo = Repository(Path(directory) / "audit.rl")
        repo.seed()
        result = EvaluationService(repo).run(EvaluationRequest(suite_id="phase4-v1"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result.model_dump(), ensure_ascii=False,
                                      allow_nan=False, indent=2) + "\n", encoding="utf-8")
    print(f"{result.status}: {len(result.rows)} rows, {result.elapsed_ms} ms; {args.output}")
    if result.status != "completed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
