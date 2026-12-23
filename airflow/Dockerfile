# Two environments in one image: Airflow never shares a dependency with dbt.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
COPY envs/v2/pyproject.toml envs/v2/uv.lock /opt/venvs/dbt-v2/
RUN uv sync --locked --no-dev --no-cache --project /opt/venvs/dbt-v2
COPY envs/airflow/pyproject.toml envs/airflow/uv.lock /opt/venvs/airflow/
RUN uv sync --locked --no-dev --no-cache --project /opt/venvs/airflow

# The triggerer imports the deadline callback from the DAGs folder, which is not on its own path.
ENV PATH=/opt/venvs/airflow/.venv/bin:$PATH \
    PYTHONPATH=/opt/shop/airflow/dags \
    AIRFLOW_HOME=/opt/airflow \
    AIRFLOW__CORE__DAGS_FOLDER=/opt/shop/airflow/dags \
    AIRFLOW__CORE__LOAD_EXAMPLES=false \
    AIRFLOW__API__WORKERS=1 \
    AIRFLOW__SCHEDULER__PARSING_PROCESSES=1 \
    AIRFLOW__CORE__PARALLELISM=1 \
    SHOP_HOME=/opt/shop \
    DBT_EXECUTABLE=/opt/venvs/dbt-v2/.venv/bin/dbt \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    SHOP_DUCKDB_PATH=/opt/shop/warehouse/shop.duckdb

RUN useradd --create-home --uid 1000 shop && mkdir -p /opt/airflow /opt/shop/warehouse && chown -R shop /opt/airflow /opt/shop
USER shop
WORKDIR /opt/shop
COPY --chown=shop generator generator
COPY --chown=shop transform transform
COPY --chown=shop airflow airflow
# Parse once at build time: Cosmos then reads the manifest and never runs dbt while parsing.
RUN cd transform && $DBT_EXECUTABLE deps && $DBT_EXECUTABLE parse
CMD ["airflow", "standalone"]
