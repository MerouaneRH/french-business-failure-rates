"""Land the INSEE stock of economically active legal units (SIDE), the denominator of the rates."""

import zipfile
from pathlib import Path

import duckdb
import httpx

from ingestion.http import get
from ingestion.landing import sql_text

STOCK_URL = (
    "https://www.insee.fr/fr/statistiques/fichier/9027472/"
    "TAB_SIDE_STOCKS_DEP_REG_NAT_APE_2024_CSV.zip"
)
TOTAL_CODE = "_T"
MAX_SECTOR_GAP = 0.001


class InconsistentStockError(RuntimeError):
    """The activity lines do not add up to the published total."""


def fetch_stock(client: httpx.Client, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    temporary.write_bytes(get(client, STOCK_URL).content)
    if not zipfile.is_zipfile(temporary):
        temporary.unlink()
        raise zipfile.BadZipFile(f"{STOCK_URL} did not return a complete zip file")
    temporary.replace(target)
    return target


def land_active_stock(archive: Path, landing: Path) -> tuple[Path, int]:
    """Keep legal units by department and activity, after checking them against the total line."""
    target = landing / "insee" / "active_legal_units" / "part.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    extracted = target.with_name("source.csv.tmp")
    temporary = target.with_suffix(".parquet.tmp")
    try:
        with zipfile.ZipFile(archive) as content:
            names = [name for name in content.namelist() if name.endswith(".csv")]
            if len(names) != 1:
                raise zipfile.BadZipFile(f"one CSV expected in {archive.name}, found {names}")
            extracted.write_bytes(content.read(names[0]))
        with duckdb.connect() as connection:
            connection.execute(
                """
                create table stock as
                select
                    cast(TIME_PERIOD as integer) as stock_year,
                    GEO as department_code,
                    ACTIVITY as activity_code,
                    cast(OBS_VALUE as bigint) as active_legal_units,
                    CONF_STATUS as confidentiality_status,
                    OBS_STATUS as observation_status
                from read_csv($path, delim = ';', header = true, all_varchar = true)
                where GEO_OBJECT = 'DEP' and SIDE_MEASURE = 'LEGAL_UNIT'
                """,
                {"path": str(extracted)},
            )
            worst = connection.execute(
                """
                select max(abs(1 - coalesce(detail, 0) / nullif(total, 0)))
                from (
                    select
                        sum(active_legal_units) filter (activity_code != $code) as detail,
                        sum(active_legal_units) filter (activity_code = $code) as total
                    from stock
                    group by stock_year
                )
                """,
                {"code": TOTAL_CODE},
            ).fetchone()[0]
            if worst is None or worst > MAX_SECTOR_GAP:
                raise InconsistentStockError(f"largest yearly gap with the total line: {worst}")
            connection.execute(
                f"copy (select * from stock where activity_code != '{TOTAL_CODE}' "  # noqa: S608
                f"order by all) to {sql_text(temporary)} (format parquet, compression zstd)"
            )
            rows = connection.execute(
                "select count(*) from stock where activity_code != $code", {"code": TOTAL_CODE}
            ).fetchone()[0]
        temporary.replace(target)
    finally:
        extracted.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)
    return target, rows
