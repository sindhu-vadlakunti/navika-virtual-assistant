"""Give every approved spare a TEST stock count, or remove all stock before deployment.

    .venv\\Scripts\\python scripts\\seed_test_spares_stock.py           # add test counts
    .venv\\Scripts\\python scripts\\seed_test_spares_stock.py --reset   # clear before deployment

Test counts are recorded like an administrator's stock-take (Set count), by the
user "test-data" with a note saying they are test values, so they are easy to
recognise in the stock history. Counts are fixed per part ID and spread so the
page shows every status (about 70% in stock, 20% low, 10% out). Parts that
already have stock are left alone, so it never overwrites real counts.

--reset keeps a backup (data/spares_stock.json.<time>.bak) and deletes the
stock file; the next time the Spares page loads, stock tracking starts again
from zero with the current Logbook as the baseline. Then enter the real counts.
"""
import argparse
import hashlib
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
import logbook  # noqa: E402
import spare_parts  # noqa: E402
import spares_stock  # noqa: E402

TEST_USER = "test-data"
TEST_NOTE = "Test value for trials. Replace with the real count before deployment."


def test_count(part):
    score = int(hashlib.sha1(str(part["id"]).encode("utf-8")).hexdigest(), 16) % 100
    try:
        required = int(part.get("quantity"))
    except (TypeError, ValueError):
        required = None
    if score < 10:
        return 0                                   # out of stock
    if required is None:
        return 1 + score % 5                       # no required quantity: 1-5
    if score < 30 and required >= 2:
        return 1 + score % (required - 1)          # low: between 1 and required-1
    return required + score % 3                    # in stock: required to required+2


def seed():
    parts = spare_parts.list_spares()
    entries = logbook.list_entries(None)
    current = spares_stock.snapshot(parts, entries, 0)["stock"]
    counts = {"set": 0, "kept": 0, "zero": 0}
    for part in parts:
        if current.get(str(part["id"])):
            counts["kept"] += 1
            continue
        value = test_count(part)
        if value == 0:
            counts["zero"] += 1
            continue
        spares_stock.adjust(part, "set", value, "Stock-take count", TEST_NOTE, TEST_USER, entries=entries, parts=parts)
        counts["set"] += 1
    stock = spares_stock.snapshot(parts, entries, 0)["stock"]
    status = {"in": 0, "low": 0, "out": 0}
    for part in parts:
        n = stock.get(str(part["id"]), 0)
        try:
            required = int(part.get("quantity"))
        except (TypeError, ValueError):
            required = None
        status["out" if n <= 0 else "low" if required is not None and n < required else "in"] += 1
    print(f"Test stock added to {counts['set']} parts; {counts['zero']} left at 0; {counts['kept']} already had stock and were not changed.")
    print(f"Now: {status['in']} in stock, {status['low']} low, {status['out']} out of stock ({len(parts)} parts).")


def reset():
    path = spares_stock.STOCK_FILE
    if not path.exists():
        print("No stock file; nothing to reset.")
        return
    backup = path.with_name(f"{path.name}.{datetime.now().strftime('%Y%m%d-%H%M%S')}.bak")
    shutil.copy2(path, backup)
    path.unlink()
    print(f"Stock cleared. Backup: {backup}")
    print("Reload the Spares page, then enter the real counts with Adjust stock > Set count.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reset", action="store_true", help="remove all stock (keeps a backup) before deployment")
    reset() if parser.parse_args().reset else seed()
