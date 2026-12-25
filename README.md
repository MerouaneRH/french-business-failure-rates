# French business failure rates

In which sectors and departments do French companies fail most often? This project turns public
insolvency notices into failure **rates**, and checks them against the figures published by Banque de
France.

> **En français.** Ce projet calcule le taux de défaillance des entreprises françaises par secteur,
> par département et par année de création, à partir de 3,4 millions d'annonces du BODACC et de
> l'historique complet de SIRENE. Chaque semaine, GitHub Actions télécharge les nouveautés, les charge
> dans Snowflake, puis dbt construit et teste les tables. Le total compté reste entre -0,2 % et +1,4 %
> du chiffre de la Banque de France à chaque fin d'année depuis 2009.

![Failure rate by sector, October 2026](docs/images/overview.png)

| 12 months to | Published by Banque de France | Counted here, agriculture included | Gap |
|---|---|---|---|
| August 2026 | 70,766 | 70,999 | +0.3% |
| December 2025 | 68,502 | 69,100 | +0.9% |
| December 2019 | 51,145 | 51,518 | +0.7% |
| December 2014 | 62,564 | 62,486 | -0.1% |

By department, the mean gap is 1.8%, from -9.9% to +12.1% (August 2026). The rates leave agriculture
out, because INSEE publishes no number of active farms.

## Architecture

```mermaid
flowchart LR
    subgraph sources [Public sources]
        bodacc[BODACC<br/>insolvency notices]
        sirene[SIRENE<br/>company register and history]
        insee[INSEE<br/>active companies]
        bdf[Banque de France<br/>published failures]
    end
    subgraph actions [GitHub Actions, scheduled every Monday]
        python[Python ingestion<br/>checked Parquet files]
        dbt[dbt Core<br/>build and test]
    end
    subgraph snowflake [Snowflake]
        raw[(RAW)] --> staging[(STAGING<br/>INTERMEDIATE)]
        staging --> marts[(MARTS<br/>star schema, tested)]
        marts -- only if every test passes --> reporting[(REPORTING)]
        reporting --> app[Streamlit dashboard]
    end
    bodacc & sirene & insee & bdf --> python
    python -- role LOADER --> raw
    dbt -. role TRANSFORMER .-> staging
```

| Layer | Content | Who can read it |
|---|---|---|
| `RAW` | landing files as they are, 107 million rows | LOADER, TRANSFORMER |
| `STAGING`, `INTERMEDIATE` | repaired dates and accents, corrections applied, failures | TRANSFORMER |
| `MARTS` | failures, companies (SCD2), sectors, departments, dates | TRANSFORMER |
| `REPORTING` | aggregates without any company number | REPORTER, the dashboard |

## What makes it reliable

- **Loads can be run again.** A changed file replaces its former rows in one transaction. A file that
  lost rows, or a table with other columns, is refused.
- **Incremental equals full.** Corrections and cancellations change the past. A test compares an
  incremental run with a full rebuild, and `scripts/break_models.py` breaks the models on purpose to
  prove that the test sees it.
- **Write, audit, publish.** The dashboard only receives tables whose tests all passed.
- **Least privilege.** One service user per program. A script compares the grants with an exact list,
  then tries what each role must not do.
- **An outside control.** Every run compares the counts with Banque de France, by sector and by
  department. The total was within 1% while some departments looked up to 22% safer than they are:
  only the comparison by department showed it.

![Failure rate in construction by department](docs/images/map.png)

The reasons for each choice, the defects of the sources and the errors made on the way are in
[docs/plan.md](docs/plan.md).

## Limits

- Sector rates are too low, because a notice without a company number has no sector: by up to 13% in
  August 2026, and more in earlier years.
- Compare sectors or departments at one date, not years: the number of active companies grew by 54%
  between 2014 and 2024.
- A rate is not a probability of default.

![What is missing in each sector](docs/images/reliability.png)

## Run it without Snowflake

The CI uses the same commands, on **fictitious** companies in a local DuckDB file.

```bash
uv sync --group dashboard
uv run python scripts/sample_landing.py --landing dbt/target/sample_landing
uv run python scripts/build_local_raw.py --landing dbt/target/sample_landing --database dbt/target/ci.duckdb
(cd dbt && uv run dbt build --profiles-dir . --vars '{full_data: false}')
DASHBOARD_DUCKDB=dbt/target/ci.duckdb uv run streamlit run dashboard/streamlit_app.py
uv run pytest
```

After cloning, enable the local hooks with `git config core.hooksPath .githooks` and
`scripts/install_gitleaks.sh`.

## Run it on Snowflake

1. Read `snowflake/01_setup.sql` and `snowflake/02_dashboard.sql`, then run them in Snowsight as the
   account owner. To receive the spending alerts, turn on resource monitor notifications in the
   Snowsight settings.
2. Run `scripts/create_service_keys.sh` on a Mac. It prints the SQL that registers the public keys. The
   private keys stay in `~/.snowflake-keys`, outside the repository.
3. `export SNOWFLAKE_ACCOUNT=<account>`, then:

```bash
uv run python -m ingestion bodacc --from 2008-01 --to 2026-12   # the first time only
uv run python -m ingestion update                              # what is new, from every source
scripts/dbt_snowflake.sh build
uv run python scripts/deploy_dashboard.py
uv run python scripts/check_access.py
```

4. `scripts/set_github_secrets.sh` copies the keys to the GitHub secrets. The `pipeline` workflow then
   runs every Monday, or on demand from the Actions tab.

## Sources

| Source | Content | Licence |
|---|---|---|
| [BODACC](https://www.data.gouv.fr/datasets/bodacc) | insolvency notices since 2008 | `fr-lo` |
| [SIRENE](https://www.data.gouv.fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret) | company register and history | `lov2` |
| [INSEE SIDE](https://www.insee.fr/fr/statistiques/9027472) | economically active legal units, 2014-2024 | Licence Ouverte 2.0 |
| [Banque de France, through INSEE](https://bdm.insee.fr/series/sdmx/data/DEFAILLANCES-ENTREPRISES) | published failures by sector and department | not stated in the file |
| [Contours administratifs](https://www.data.gouv.fr/datasets/contours-administratifs) | map, from IGN and OpenStreetMap contributors | ODbL 1.0 |

`dashboard/departments.geojson` is derived from the last one and keeps the ODbL licence. No raw data
and no personal data are stored in this repository.
