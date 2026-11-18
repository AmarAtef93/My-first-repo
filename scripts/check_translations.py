"""Fails when the Arabic catalogue has duplicate keys, empty translations or templates whose {} do not match."""
import json
import os
import sys

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "native_ui", "assets", "translations_ar.json")


def problems() -> list[str]:
    out: list[str] = []

    def no_dupes(pairs):
        seen = {}
        for k, v in pairs:
            if k in seen and seen[k] != v:
                out.append(f"duplicate key with two translations: {k!r}")
            seen[k] = v
        return seen

    with open(PATH, encoding="utf-8") as fh:
        cat = json.load(fh, object_pairs_hook=no_dupes)
    for en, ar in cat.get("strings", {}).items():
        if not str(ar).strip():
            out.append(f"empty translation: {en!r}")
    for en, ar in cat.get("templates", []):
        if en.count("{}") != ar.count("{}"):
            out.append(f"template placeholders differ: {en!r}")
    return out


if __name__ == "__main__":
    found = problems()
    for p in found:
        print(p)
    sys.exit(1 if found else 0)
