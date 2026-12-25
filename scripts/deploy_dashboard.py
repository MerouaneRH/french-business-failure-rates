"""Send the dashboard to Snowflake.

SNOWFLAKE_ACCOUNT=<account> uv run python scripts/deploy_dashboard.py
"""

from pathlib import Path

from ingestion.warehouse import connect

FOLDER = Path(__file__).parent.parent / "dashboard"
FILES = ("streamlit_app.py", "charts.py", "data.py", "departments.geojson", "environment.yml")
STAGE, APP = "DASHBOARD.SOURCE", "DASHBOARD.BUSINESS_FAILURE_RATES"


def main() -> None:
    with connect("REPORTER_SVC") as connection:
        cursor = connection.cursor()
        cursor.execute(f"create stage if not exists {STAGE}")
        for name in FILES:
            path = (FOLDER / name).as_posix()
            cursor.execute(f"put 'file://{path}' @{STAGE} auto_compress = false overwrite = true")
        cursor.execute(
            f"create or replace streamlit {APP} from '@{STAGE}' "
            "main_file = 'streamlit_app.py' query_warehouse = PIPELINE_WH "
            # Explicit: this account chooses a container by default, and the spending limit covers
            # warehouses only.
            "runtime_name = 'SYSTEM$WAREHOUSE_RUNTIME' "
            "title = 'Défaillances d''entreprises en France'"
        )
        cursor.execute(f"alter streamlit {APP} add live version from last")
        cursor.execute(f"describe streamlit {APP}")
        names = [column[0] for column in cursor.description]
        settings = dict(zip(names, cursor.fetchone(), strict=True))
        if settings.get("compute_pool"):
            cursor.execute(f"drop streamlit {APP}")
            raise RuntimeError("the app uses a compute pool, outside the spending limit: removed")
    print(f"{APP} deployed: Snowsight, Projects, Streamlit")


if __name__ == "__main__":
    main()
