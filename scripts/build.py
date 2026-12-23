"""Build and test the project on one target: python scripts/build.py --target snowflake

Picks the right dbt engine, checks source freshness, then runs `dbt build`.
Anything after `--` goes to `dbt build`, e.g. `-- --select fct_order_lines+`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRANSFORM = ROOT / "transform"
# dbt v2 has no Fabric adapter, so Fabric is the only target that needs v1.12.
DEFAULT_ENGINE = {"fabric": "v1-fabric"}
REQUIRED_ENV = {
    "snowflake": ["SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PRIVATE_KEY_PATH"],
    "databricks": ["DATABRICKS_HOST", "DATABRICKS_HTTP_PATH", "DATABRICKS_TOKEN"],
    "fabric": ["FABRIC_HOST", "FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "FABRIC_CLIENT_SECRET"],
}
RAW_TABLES = ["customers", "products", "orders", "order_items", "payments"]


def dbt_path(engine: str) -> str:
    bin_dir = ROOT / "envs" / engine / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    found = shutil.which("dbt", path=str(bin_dir))
    if not found:
        sys.exit(f"dbt not found in {bin_dir}. Run: uv sync --locked --project envs/{engine}")
    return found


def engine_env(engine: str, target: str) -> dict[str, str]:
    env = {**os.environ, "DBT_TARGET": target, "DBT_TARGET_PATH": f"target/{engine}-{target}"}
    env.setdefault("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")
    env.setdefault("PYTHONUTF8", "1")  # v1.12 prints arrows that a Windows code page cannot encode
    if engine == "v1-fabric":
        # dbt_project_evaluator 2.x declares dbt >=2.0 and v1 would refuse the whole project.
        # v1 ignores the package's checks, so skipping the version check is safe here.
        env["DBT_VERSION_CHECK"] = "false"
    return env


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", default="duckdb", choices=["duckdb", "ci", *REQUIRED_ENV])
    parser.add_argument("--engine", choices=["v2", "v1-fabric"], help="override the engine for this target")
    parser.add_argument("--load-raw", action="store_true", help="first copy the generator's CSV export to the target")
    parser.add_argument("dbt_args", nargs="*", help="extra arguments for dbt build, after --")
    args = parser.parse_args()

    missing = [name for name in REQUIRED_ENV.get(args.target, []) if not os.environ.get(name)]
    if missing:
        sys.exit(f"Target {args.target} needs these environment variables: {', '.join(missing)}")
    if args.load_raw and args.target in ("duckdb", "ci"):
        sys.exit("The generator writes to DuckDB directly; --load-raw is for the cloud targets.")
    if args.load_raw and not all((ROOT / "loader" / "seeds" / f"{table}.csv").exists() for table in RAW_TABLES):
        sys.exit("--load-raw needs the CSV export. Run: python -m generator.shop export")

    engine = args.engine or DEFAULT_ENGINE.get(args.target, "v2")
    dbt, env = dbt_path(engine), engine_env(engine, args.target)

    def run(*command: str, cwd: Path = TRANSFORM) -> None:
        print(f"\n> dbt {' '.join(command)}  [{engine}, {args.target}]", flush=True)
        code = subprocess.run([dbt, *command], cwd=cwd, env=env, check=False).returncode
        if code:
            sys.exit(code)

    if not (TRANSFORM / "dbt_packages" / "dbt_utils").exists():
        run("deps")
    if args.load_raw:
        run("seed", "--full-refresh", "--profiles-dir", str(TRANSFORM), cwd=ROOT / "loader")
    run("source", "freshness")
    run("build", *args.dbt_args)
    run("run-operation", "print_totals")


if __name__ == "__main__":
    main()
