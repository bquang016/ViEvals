"""Framework-agnostic CLI proving Python Core runs without FastAPI/Starlette (AR03, P1-AC03)."""

from __future__ import annotations

import argparse
import json
import sys

from vieval_core.interfaces import EvaluationContext
from vieval_core.mock_adapters import ContainsKeywordEvaluator


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vieval-core", description="ViEvals Core CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check-isolation", help="Verify FastAPI/Starlette are not imported")

    eval_cmd = sub.add_parser("smoke-eval", help="Run a synthetic deterministic evaluation")
    eval_cmd.add_argument("--input", required=True)
    eval_cmd.add_argument("--response", required=True)
    eval_cmd.add_argument("--expected", required=True)

    args = parser.parse_args(argv)
    if args.command == "check-isolation":
        forbidden = [m for m in ("fastapi", "starlette") if m in sys.modules]
        payload = {"isolated": len(forbidden) == 0, "forbidden_loaded": forbidden}
        print(json.dumps(payload))
        return 0 if not forbidden else 1

    if args.command == "smoke-eval":
        evaluator = ContainsKeywordEvaluator()
        res = evaluator.evaluate(
            EvaluationContext(
                case_id="cli-smoke-1",
                user_input=args.input,
                bot_response=args.response,
                expected_output=args.expected,
            )
        )
        print(res.model_dump_json())
        return 0 if res.verdict == "PASS" else 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
