# Plan

## Question

A sector risk analyst, in a bank or a credit insurer, reviews sector limits. Which sectors,
departments and creation cohorts show the highest failure rates, and how reliable is each rate?

The project does not estimate a bank's losses or the default probability of a portfolio.

## What the data showed

Measured on 2026-12-24 on the complete BODACC history: 3,399,015 insolvency notices from 2008 to 2026,
the exact total announced by the API, without duplicates.

| Measure | Result | Consequence |
|---|---|---|
| Units shown active in SIRENE | 16.9 million | includes dormant units, not a safe denominator |
| Economically active units, INSEE 2024 | 6.0 million | denominator of the rates |
| Openings without a usable SIREN | 12.4% in 2008, 5.7% in 2026 | rejected with a reason; a raw trend would mix failures and better identification |
| Corrections and cancellations linked to their notice | 11,526 of 11,972 and 2,212 of 2,300 | applied to the original notice, the others are rejected |
| Department against postcode | 2% of notices differ, but 45% in Belfort | BODACC gives the department of the court: the one of the company comes from its postcode |
| Failed companies active on the judgment date | 57,034 of 61,238 (50,436 today) | join on the judgment date, not on today's state |

### Reconciliation with Banque de France

INSEE distributes the failures counted by Banque de France, by sector for France and for each
department. `REPORTING.BDF_RECONCILIATION` compares them with ours at each run.

| 12 months to | Published | Companies with a SIREN | Gap | With notices without a SIREN | Gap |
|---|---|---|---|---|---|
| August 2026 | 70,766 | 66,639 | -5.8% | 70,999 | +0.3% |
| December 2025 | 68,502 | 64,811 | -5.4% | 69,100 | +0.9% |
| December 2019 | 51,145 | 48,329 | -5.5% | 51,518 | +0.7% |
| December 2014 | 62,564 | 57,701 | -7.8% | 62,486 | -0.1% |

These counts include agriculture, as the published ones do. The rates leave it out: 69,184 failures in
August 2026.

At every year end since 2009 the counted total is between -0.2% and +1.4% of the published one. By
department the mean gap is 1.8% (August 2026), against 7.5% with identified companies only.

**Sectors.** A notice without a SIREN has no sector, so sector rates are too low, and unevenly: less
than 1% in hotels and restaurants, 2% in trade, 8% in transport, 13% in construction and finance
(August 2026). The gaps were larger before: up to 24% in education, health and social services in
2016. They also vary by department, since notices without a SIREN make up to 17% of the failures of
some rural departments.

**Alsace-Moselle.** Local law also allows the bankruptcy of private individuals (code de commerce,
article L670-1). In Bas-Rhin, Haut-Rhin and Moselle, the notices without a SIREN exceed the published
figures by 7% to 26% depending on the year, so they are not counted there.

**Unexplained.** Calvados stays 12% above the published figure. Mayotte has no published series, and its
INSEE stock went from 1,711 companies in 2017 to 4,775 in 2024: its rate is shown but not ranked.

### Errors that the figures revealed

| Error | What looked right | What showed it |
|---|---|---|
| Lists of claims counted as openings, openings missing | total gap of -0.6% | gaps by year |
| Openings published under a catch-all label | nothing | gap by department (Moselle) |
| Department of the court read as the one of the company | 99% of a sample matched the postcode | Belfort first of France at 2.27%, its neighbour Doubs near the bottom at 0.67% |
| Notices without a SIREN left out of department rates | "about 6% too low" | published figures by department: from 0% to -22% |

A small total gap is no proof of quality. The checks now also run by department and by sector.

Agriculture is out of scope for the rates: INSEE publishes no active stock for it.

## Known source defects

| Defect | Extent | Treatment |
|---|---|---|
| Lists of claims whose label contains *jugement d'ouverture* | 171,508 notices | filter on the judgment family, not only on the label |
| Openings published under a catch-all label (*Autre jugement...*) | Alsace-Moselle: 33 failures seen without them, 2,614 with them, over the last 12 months | the text is read in memory, only its type is stored |
| "Prononce la liquidation", said of new failures and of conversions alike | 24,430 catch-all notices | stored as `liquidation_unspecified`, counted only without an open procedure |
| Judgment dates written in French text | 1,719,504 notices, 2008 to 2016, of which 274,332 with a non-breaking space | parsed, all readable |
| Day and month swapped in the publication date | 83,561 openings before 2017 | repaired before any check on dates; rates use the judgment date |
| Wrongly encoded accents (`procÃ©dure`) | 13,029 notices, 2016 to 2018 | repaired before any filter |

## Definitions

**Failure.** Same definition as Banque de France: a legal unit placed in *redressement* or
*liquidation judiciaire*, dated by the judgment. *Sauvegarde* is excluded. A liquidation that follows
a redressement belongs to the same failure, unless the procedure was closed, a plan was adopted or
the opening was withdrawn in between. Appeal decisions are not followed: their label does not say
which judgment they change (4,157 notices). The rule comes
from their method note, not from the gap. The text classifier only reads catch-all notices. On
labelled notices of 2025 and 2026 it recognises 97.7% of liquidations and 99.3% of redressements. It
is weak on older texts (15.8% of liquidations in 2014), which rarely give the insolvency date: they
become `liquidation_unspecified` and count only when the company has no open procedure.

**Rate.** Failures judged over 12 months, divided by the economically active legal units of the same
sector and department (INSEE SIDE).

- INSEE covers 2014 to 2024, so rates start in 2014. The stock of the last month's year is used.
- After 2024 the 2024 stock is carried forward, and `is_stock_carried_forward` says so.
- All sectors together also count the failures without a SIREN, except in Alsace-Moselle.
- Rates compare sectors or departments at one date, not years: the INSEE stock grew by 54% between
  2014 and 2024, so the rate falls while the number of failures rises.
- The numerator cannot be limited to economically active units: a failed company is counted even if
  INSEE did not see it as active. The rate is an indicator, not a probability.

**Cohort.** Companies created in a given year according to SIRENE, followed month by month. BODACC
starts in 2008, so cohorts start in 2008. Units that never traded remain in the denominator. They are
many among sole traders since the micro-entrepreneur status of 2009, so legal forms are never compared
with each other.

## Model

- `fct_failure`: one row per company and failure episode, not per notice.
- `mart_failure_rate`: sector, department and month; 12-month rate and coverage.
- `mart_cohort_failure`: share of companies created in a year that failed within N months, by legal
  form.
- `mart_bdf_reconciliation`: gap with Banque de France by sector, by department and in total.
- `dim_company` (SCD2), `dim_sector`, `dim_department`, `dim_date`.
- `rejected_notices`: missing or unknown SIREN, doubtful judgment date, correction of an unknown
  notice.
- `quality_report`: about twenty measures added at each run.
- `snap_companies`: what SIRENE said in each monthly file (dbt snapshot). RAW keeps every file, so it
  can be rebuilt by replaying the dates in order.

The star schema (`fct_failure` and the dimensions) lives in the `MARTS` schema and holds SIRENs. The
aggregates (`mart_*`) are built there too, and tested. Only then does dbt copy them to `REPORTING`, the
only schema that the dashboard role can read: a wrong table never replaces the former one.

## Decisions

| Choice | Reason | Rejected alternative |
|---|---|---|
| INSEE active stock as denominator | dormant units would hide the real rates | SIRENE active units |
| Age read through creation cohorts | INSEE publishes no age | rate by age on SIRENE |
| Notices merged on notice id, by publication date | a late judgment still arrives with a recent notice | filter on judgment date |
| A notice that leaves its file is marked as withdrawn, and a company left without failure gets a row numbered 0 | delete and insert only sees the companies of the new batch: a cancelled failure would stay forever | deleting rows in a hook, outside the main statement |
| Whole chain of corrections and cancellations recomputed | a second correction can remove the failure of a company that it does not name | companies named by the new notices only |
| Batch number given by the warehouse | a run started from a computer whose clock is late would be skipped | time of the dbt run |
| Last NAF Rev. 2 code used when the current one is unknown | from 2027-01-05 every company moves to NAF 2025 and would leave the rates | sector *other* |
| Company dimension limited to companies with a notice | 1.1 million companies instead of 30 million, and less personal data | the whole register |
| Failures rebuilt for every company touched by a new notice (delete and insert by SIREN) | one failure spans several notices, and a cancelled notice must remove its failure | merge on notice id, which would count a redressement and its liquidation twice |
| SCD2 started from the INSEE history, then extended by our dated SIRENE files | past judgments need a version valid on their date; our files alone start in December 2026 | our files only, or today's state |
| Sector mapping keyed by NAF version | SIRENE moves to NAF 2025 on 2027-01-05, Banque de France still publishes in NAF Rev. 2 | one mapping without a version |
| GitHub Actions | one scheduled flow; Snowflake trials block outbound calls | Airflow |
| Three roles (LOADER, TRANSFORMER, REPORTER), one service user per program | a leaked ingestion key opens RAW but not the models, and dbt cannot change the raw data | one role with every right |
| Landing file as the unit of replacement: delete its rows and copy them again in one transaction | a load can be run again after any failure, and a wrong row count cancels it | append and remove duplicates later |
| One lock row updated first in every load | two loads at once would both see a new file as missing and copy it twice | relying on the scheduler alone |
| Columns of the RAW table compared with the expected ones before each load | COPY ignores a column that the table lacks, and the row count still matches | trusting the row count |
| SIRENE files written with row groups of 8 million rows | Snowflake read the whole file once per row group: 61.6 GB scanned for a 249 MB file, and the history hit the 30-minute limit | default row groups; a larger warehouse |
| SQL in Snowflake | the largest table has 72.7 million rows, and a full rebuild with its tests takes about a minute on the smallest warehouse | PySpark: one more tool, and nothing to gain |

The INSEE history says when a value was valid, not when it became known. Only our own dated files
show what was known on a given day.

## Personal data

**Never stored.** Names and streets are not requested from BODACC. The postcode and the text of a
judgment are read in memory: only the department and the type of the judgment are written. The
SIRENE files published by INSEE do contain names: only the useful columns are kept, and the
published file is deleted as soon as it is loaded, even when the load fails.

**What remains.** A SIREN can lead back to a person when the company is a sole trader. The landing
files link 178,871 sole traders to 480,866 notices, and 14,206 of them asked INSEE to limit the
diffusion of their data. Therefore:

- landing files and the RAW layer are never published, and only LOADER and TRANSFORMER can read them;
- the SIREN stays in the warehouse and never reaches a published mart or the dashboard;
- published results are aggregates. Counts below 5, zero included, are hidden because a rate on so
  few failures is not reliable. This is not a protection: BODACC is public, and a hidden count can be found by
  subtraction;
- the diffusion status used is the most recent one.

The Snowflake account runs in AWS Zurich (`eu-central-2`), in Switzerland, outside the EU. The European
Commission recognises Switzerland as offering an adequate level of data protection.

The exact legal obligations have not been checked with a specialist.

## Accepted risks in Snowflake

- **A leaked LOADER key can read and delete RAW and the stage.** BODACC and INSEE can be downloaded
  again. A past SIRENE file cannot. The one of 2026-12-01 is also kept outside Snowflake; the next ones
  only if `python -m ingestion sirene` is run elsewhere while they are online.
- **The spending limit covers warehouses only**, not serverless or AI features. The project uses none
  of them, and AI features stay off on a trial account without a payment card.
- **Snowflake does not know what a SIREN is.** A model written to `REPORTING` by mistake would be
  readable, so a dbt test refuses any SIREN column before the copy, and `scripts/check_access.py`
  checks `REPORTING` itself.

## Dashboard

`dashboard/` runs inside Snowflake (Streamlit) and, for development, on a local DuckDB file with the
same code. It is in French, for the analysts who read it.

| Choice | Reason | Rejected alternative |
|---|---|---|
| The app belongs to REPORTER | an app runs with the rights of its owner: this one can only read `REPORTING` | owner SYSADMIN |
| Warehouse runtime, named in the deployment | this account creates a container by default, which the spending limit does not cover; the deployment removes the app if it finds one | container runtime |
| Number of failures over time, not the rate | the INSEE stock grew by 54% in ten years | a falling rate that would mislead |
| Section *Peut-on s'y fier ?* | the reader sees what is missing in each sector | limits written only here |
| Colours readable on a light and a dark page | Streamlit cannot tell which one is shown at the first display | one palette per mode |

After the end of the Snowflake trial the app stops. The screenshots of the README stay, and the
dashboard still runs locally.

## Scheduled runs

`.github/workflows/pipeline.yml` runs every Monday. It reads the last three months of BODACC again,
because notices can still be added there, the published failures and the INSEE stock, and the SIRENE
files only when their date is new. BODACC is required; without another source the run goes on and
shows a warning. A file that lost more than 5% of its rows is refused. Then dbt checks the freshness
of the sources, builds, tests, and writes a report in the summary of the run. After a merge that
changes dbt, the CI runs, then the models are rebuilt from scratch so that the tables follow the
code.

| Choice | Reason | Rejected alternative |
|---|---|---|
| Two jobs, each with its own key | the job that downloads files cannot read the models, and a failed load stops the build | one job with both keys |
| Key pairs in GitHub secrets | chosen by the owner; the usual practice | OpenID Connect, which stores no secret and is the next step |
| Pull requests run on DuckDB only | no secret in a pull request, no Snowflake cost | a Snowflake schema per pull request |
| Weekly run | sector limits are reviewed monthly; one run costs a few minutes of an X-Small warehouse | daily run |

### Life of the keys

- **Replace a key** without interruption: register the new public key as `RSA_PUBLIC_KEY_2`, change the
  GitHub secrets, then remove the former one with `alter user LOADER_SVC unset RSA_PUBLIC_KEY`.
- **Suspected leak**: `alter user LOADER_SVC set disabled = true`, then replace the key.
- **Who can use them**: anyone who can write to the repository, since a changed workflow can read the
  secrets. The GitHub account needs two-factor authentication.
- **End of the Snowflake trial**, about 30 days after 2026-12-24: disable the workflow, delete the five
  GitHub secrets and the local keys.
- **Public logs**: everyone can read the runs of a public repository, and a database error can quote a
  value. The output of dbt stays on the runner, and only names, counts and error codes are written.

The disk of a GitHub Actions runner is erased after each run. The landing files are kept in a Snowflake
stage, and `RAW.LOADED_FILES` tells which ones are already loaded.

SHA-1 is the checksum published by data.gouv.fr. It detects a cut or damaged file, not a compromised
source.
