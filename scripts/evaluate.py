"""Evaluation runner (SPEC §13). Usage: python scripts/evaluate.py --all

Phase 0: no evaluations exist yet. Each later phase registers its evaluation here
(rule engine accuracy in Phase 1, extraction F1 in Phase 2, ...).
"""

import argparse

EVALUATIONS: dict[str, str] = {}  # name -> description, filled in from Phase 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="run every evaluation")
    parser.parse_args()
    if not EVALUATIONS:
        print("No evaluations registered yet (Phase 0). Nothing to run.")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
