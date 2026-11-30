"""One-time/idempotent migration for all fixed-fault answer wording."""

from __future__ import annotations

import json
from storage_resolver import path as storage_path
from pathlib import Path

from instructional_wording import make_instructional


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FAULT_DATA_FILE = storage_path('faults')


def main() -> None:
    faults = json.loads(FAULT_DATA_FILE.read_text(encoding="utf-8"))
    changed = 0
    for fault in faults:
        original = fault.get("fixed_answer", "")
        rewritten = make_instructional(original, "en")
        if rewritten != original:
            fault["fixed_answer"] = rewritten
            changed += 1

        original_hi = fault.get("fixed_answer_hi")
        if original_hi:
            fault["fixed_answer_hi"] = make_instructional(original_hi, "hi")

    FAULT_DATA_FILE.write_text(
        json.dumps(faults, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Rewrote {changed} of {len(faults)} fixed-fault answers.")


if __name__ == "__main__":
    main()

