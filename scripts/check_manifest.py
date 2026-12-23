"""Project rules that neither dbt nor the evaluator package checks.

    python scripts/check_manifest.py transform/target/v2-duckdb/manifest.json
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TESTS = {"data": 49, "unit": 8, "freshness": 3}
PII_NAMES = re.compile(r"email|full_name|phone|address", re.IGNORECASE)
# Dialect syntax that belongs in macros/portable/ and nowhere else.
DIALECT_BRANCH = re.compile(r"target\.type|adapter\.dispatch|::|\bqualify\b", re.IGNORECASE)


def count_tests(manifest: dict) -> dict[str, int]:
    kinds = Counter(n["resource_type"] for n in manifest["nodes"].values() if n["package_name"] == "shop")
    fresh = [s for s in manifest["sources"].values()
             if any((s.get("freshness") or {}).get(k, {}) and (s["freshness"][k] or {}).get("count")
                    for k in ("warn_after", "error_after"))]
    return {"data": kinds["test"], "unit": len(manifest["unit_tests"]), "freshness": len(fresh)}


def find_problems(manifest: dict) -> list[str]:
    problems = []
    models = [n for n in manifest["nodes"].values()
              if n["resource_type"] == "model" and n["package_name"] == "shop"]
    for model in models:
        name, config = model["name"], model["config"]
        tagged = {c for c, col in model["columns"].items()
                  if ((col.get("config") or {}).get("meta") or col.get("meta") or {}).get("contains_pii")}
        if config.get("access") == "public" and tagged:
            problems.append(f"{name}: public model exposes PII columns {sorted(tagged)}")
        untagged = {c for c in model["columns"] if PII_NAMES.search(c)} - tagged
        if untagged:
            problems.append(f"{name}: columns look like PII but are not tagged: {sorted(untagged)}")
        if "marts" in model["fqn"]:
            if not model["description"].startswith("Grain: "):
                problems.append(f"{name}: description must start with the grain")
            if not (config.get("contract") or {}).get("enforced"):
                problems.append(f"{name}: contract is not enforced")
    tests = count_tests(manifest)
    if tests != EXPECTED_TESTS:
        problems.append(f"expected tests {EXPECTED_TESTS}, found {tests}; update the README if this is intended")
    return problems


def dialect_leaks(transform: Path) -> list[str]:
    leaks = []
    for path in [*transform.glob("models/**/*.sql"), *transform.glob("macros/*.sql"), *transform.glob("tests/**/*.sql")]:
        code = re.sub(r"\{#.*?#\}|--[^\n]*", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
        leaks += [f"{path.relative_to(transform)}: {m.group()} belongs in macros/portable/" for m in DIALECT_BRANCH.finditer(code)]
    return leaks


def main() -> None:
    manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    problems = find_problems(manifest) + dialect_leaks(ROOT / "transform")
    print("\n".join(problems))
    portable = sorted(p.stem for p in (ROOT / "transform" / "macros" / "portable").glob("*.sql"))
    print(f"tests: {count_tests(manifest)}; dialect macros: {len(portable)} ({', '.join(portable)})")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
