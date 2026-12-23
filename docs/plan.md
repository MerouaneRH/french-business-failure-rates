# Plan

## Question

A sector risk analyst, in a bank or a credit insurer, reviews sector limits. Which sectors,
departments and creation cohorts show the highest failure rates, and how reliable is each rate?

The project does not estimate a bank's losses or the default probability of a portfolio.

## What exploration showed (2026-12-23)

| Measure | Result | Consequence |
|---|---|---|
| Failures, Nov 2025 to Oct 2026 | 70,720 against 71,153 published (-0.6%) | usable control total, with a tolerance |
| Units shown active in SIRENE | 16.9 million | includes dormant units, not a safe denominator |
| Economically active units, INSEE 2024 | 6.0 million | denominator of the rates |
| Notices without a SIREN | about 7%, of which 92% natural persons | rejected with a reason, coverage published by sector |
| Corrections linked to their notice | 1,249 of 1,257 | applied to the original notice |
| Cancellations linked to their notice | 109 of 109 | remove the original notice |
| Department against postcode | 1,185 of 1,197 equal | BODACC gives the department at the notice date |
| Failed companies active on the judgment date | 62,233 of 66,774 (52,525 today) | join on the judgment date, not on today's state |

Agriculture is out of scope: counts are 56% below Banque de France for an unexplained reason,
and INSEE publishes no active stock for it.

## Model

- `fct_failure`: one row per company and failure, corrections applied and cancellations removed.
- `mart_failure_rate`: sector, department and month; 12-month rate and coverage.
- `mart_cohort_failure`: share of companies created in a year that failed within N months.
- `mart_bdf_reconciliation`: gap with Banque de France by sector.
- `dim_company` (SCD2), `dim_sector`, `dim_department`, `dim_date`.
- `rejected_notices`: missing SIREN, unknown SIREN, judgment after publication, duplicate.

## Decisions

| Choice | Reason | Rejected alternative |
|---|---|---|
| INSEE active stock as denominator | dormant units would hide the real rates | SIRENE active units |
| Age read through creation cohorts | INSEE publishes no age | rate by age on SIRENE |
| Incremental load on publication date, merge on notice id | a late judgment still arrives with a recent notice | filter on judgment date |
| SCD2 from our own dated SIRENE files | the move to NAF 2025 on 2027-01-05 is a real, dated change | reuse the INSEE history as is |
| GitHub Actions | one scheduled flow; Snowflake trials block outbound calls | Airflow |
| SQL in Snowflake | the largest table has 72.7 million rows | PySpark, reviewed after phase 5 |

The counting rule follows the Banque de France definition and is fixed before looking at the gap.

## Personal data

Names, addresses and free-text judgments are never loaded. Notices about natural persons without
a SIREN are counted, not identified. Published results are aggregates.
