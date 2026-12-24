# French business failure rates

In which sectors, departments and creation cohorts do French companies fail most often?
This project turns public insolvency notices into failure **rates**, checked against the totals
published by Banque de France.

Status: ingestion, Snowflake and dbt models in place; dashboard to come. See [docs/plan.md](docs/plan.md).

## Sources

| Source | Content | Licence |
|---|---|---|
| [BODACC](https://www.data.gouv.fr/datasets/bodacc) | insolvency notices since 2008 | `fr-lo` |
| [SIRENE](https://www.data.gouv.fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret) | company register and history | `lov2` |
| [INSEE SIDE](https://www.insee.fr/fr/statistiques/9027472) | economically active legal units, 2014-2024 | Licence Ouverte 2.0 |
| [Banque de France, through INSEE](https://bdm.insee.fr/series/sdmx/data/DEFAILLANCES-ENTREPRISES) | published failures by sector and department, used as a control | not checked yet |

No raw data and no personal data are stored in this repository.

## Run the checks

```bash
uv sync
uv run pytest
# dbt runs on fictitious companies, without Snowflake
uv run python scripts/sample_landing.py --landing dbt/target/sample_landing
uv run python scripts/build_local_raw.py --landing dbt/target/sample_landing --database dbt/target/ci.duckdb
(cd dbt && uv run dbt build --profiles-dir . --vars '{full_data: false}')
python3 scripts/check_repo.py
```

After cloning, enable the local hooks with `git config core.hooksPath .githooks` and
`scripts/install_gitleaks.sh`.

## Set up Snowflake

1. Read `snowflake/01_setup.sql`, then run it in Snowsight as the account owner. To receive the
   spending alerts, turn on resource monitor notifications in the Snowsight settings.
2. Run `scripts/create_service_keys.sh` on a Mac. It prints the SQL that registers the public keys.
3. Run that SQL in Snowsight. The private keys stay in `~/.snowflake-keys`, outside the repository.
4. Check the rights: `SNOWFLAKE_ACCOUNT=<account> uv run python scripts/check_access.py`.
5. Load the landing files: `SNOWFLAKE_ACCOUNT=<account> uv run python -m ingestion load insee published bodacc sirene`.
6. Build the models: `SNOWFLAKE_ACCOUNT=<account> scripts/dbt_snowflake.sh build`.
7. Automate: `SNOWFLAKE_ACCOUNT=<account> scripts/set_github_secrets.sh` copies the keys to the GitHub
   secrets. The `pipeline` workflow then runs every Monday, or on demand from the Actions tab.
