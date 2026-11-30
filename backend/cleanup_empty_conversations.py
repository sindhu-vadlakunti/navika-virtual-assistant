"""Preview first; delete only reviewed empty conversation IDs with --apply."""
import argparse
import json

import conversations
import storage_resolver as storage


def history_files():
    paths = {conversations.CONVERSATIONS_FILE.path()}
    platform_history = storage.path("company_conversations")
    platform_path = platform_history.path()
    if platform_path.is_file():
        paths.add(platform_path)
    return sorted(path for path in paths if path.is_file())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="apply reviewed IDs")
    parser.add_argument("--id", action="append", default=[], help="empty conversation ID from the preview (repeatable)")
    args = parser.parse_args()
    candidates = [item for path in history_files() for item in conversations.preview_empty_conversations(path)]
    print(json.dumps({"mode": "apply" if args.apply else "preview", "candidate_count": len(candidates),
                      "candidates": candidates}, indent=2))
    if not args.apply:
        return
    if not args.id:
        parser.error("--apply requires one or more reviewed --id values")
    allowed = {(item["file"], item["id"]) for item in candidates}
    unknown = set(args.id) - {conversation_id for _, conversation_id in allowed}
    if unknown:
        parser.error("IDs are not empty preview candidates: " + ", ".join(sorted(unknown)))
    results = []
    for path in history_files():
        selected = [conversation_id for file, conversation_id in allowed if file == str(path) and conversation_id in args.id]
        if selected:
            results.append(conversations.apply_empty_conversation_cleanup(path, selected))
    print(json.dumps({"results": results}, indent=2))


if __name__ == "__main__":
    main()
