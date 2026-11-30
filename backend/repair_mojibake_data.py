"""One-time repair for mojibake already persisted in JSON data files."""

import json
from pathlib import Path
from storage_resolver import path as storage_path

from text_cleanup import repair_structure


PROJECT_ROOT = Path(__file__).resolve().parent.parent
TARGETS = (
    storage_path('faults'),
    storage_path('logbook'),
)


def repair_file(path):
    with path.open("r", encoding="utf-8-sig") as source:
        original = json.load(source)
    repaired = repair_structure(original)
    if repaired == original:
        return False
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as destination:
        json.dump(repaired, destination, indent=2, ensure_ascii=False)
        destination.write("\n")
    temporary.replace(path)
    return True


if __name__ == "__main__":
    for target in TARGETS:
        print(f"{'Repaired' if repair_file(target) else 'Already clean'}: {target}")
