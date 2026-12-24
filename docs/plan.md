# Plan

## Question

A sector risk analyst, in a bank or a credit insurer, reviews sector limits. Which sectors,
departments and creation cohorts show the highest failure rates, and how reliable is each rate?

The project does not estimate a bank's losses or the default probability of a portfolio.

## What exploration showed (2026-12-23)

| Measure | Result | Consequence |
|---|---|---|
| Failures, Nov 2025 to Oct 2026, all sectors | 70,720 against 71,153 published (-0.6%), including 3,939 notices without a SIREN | the small total gap hides sector gaps that offset each other |
| Same, with a SIREN, sectors in scope | 65,735 against 69,140 published (-4.9%) | coverage is published by sector |
| Units shown active in SIRENE | 16.9 million | includes dormant units, not a safe denominator |
| Economically active units, INSEE 2024 | 6.0 million | denominator of the rates |
| Notices without a SIREN | about 7%, of which 92% natural persons | rejected with a reason, coverage published by sector |
| Corrections linked to their notice | 1,249 of 1,257 | applied to the original notice |
| Cancellations linked to their notice | 109 of 109 | remove the original notice |
| Department against postcode | 1,185 of 1,197 equal | BODACC gives the department at the notice date |
| Failed companies active on the judgment date | 62,233 of 66,774 (52,525 today) | join on the judgment date, not on today's state |

Agriculture is out of scope: counts are 56% below Banque de France for an unexplained reason,
and INSEE publishes no active stock for it.

## Definitions

**Failure.** Same definition as Banque de France: a legal unit placed in *redressement* or
*liquidation judiciaire*, dated by the judgment. *Sauvegarde* is excluded. A liquidation that follows
a redressement belongs to the same failure, unless a plan was adopted in between. The rule is fixed
before looking at the gap with the published figures.

**Rate.** Failures judged over 12 months, divided by the economically active legal units of the same
sector and department (INSEE SIDE).

- INSEE covers 2014 to 2024, so rates start in 2014. The stock of the last month's year is used.
- After 2024 the 2024 stock is carried forward, and `is_stock_carried_forward` says so.
- The numerator cannot be limited to economically active units: a failed company is counted even if
  INSEE did not see it as active. The rate is an indicator, not a probability.

**Cohort.** Companies created in a given year according to SIRENE, followed month by month. BODACC
starts in 2008, so cohorts start in 2008. Units that never traded remain in the denominator.

## Model

- `fct_failure`: one row per company and failure episode, not per notice.
- `mart_failure_rate`: sector, department and month; 12-month rate and coverage.
- `mart_cohort_failure`: share of companies created in a year that failed within N months.
- `mart_bdf_reconciliation`: gap with Banque de France by sector, with and without agriculture.
- `dim_company` (SCD2), `dim_sector`, `dim_department`, `dim_date`.
- `rejected_notices`: missing SIREN, unknown SIREN, judgment after publication, duplicate.

## Decisions

| Choice | Reason | Rejected alternative |
|---|---|---|
| INSEE active stock as denominator | dormant units would hide the real rates | SIRENE active units |
| Age read through creation cohorts | INSEE publishes no age | rate by age on SIRENE |
| Notices merged on notice id, by publication date | a late judgment still arrives with a recent notice | filter on judgment date |
| Failures rebuilt for every company touched by a new notice (delete and insert by SIREN) | one failure spans several notices, and a cancelled notice must remove its failure | merge on notice id, which would count a redressement and its liquidation twice |
| SCD2 started from the INSEE history, then extended by our dated SIRENE files | past judgments need a version valid on their date; our files alone start in December 2026 | our files only, or today's state |
| Sector mapping keyed by NAF version | SIRENE moves to NAF 2025 on 2027-01-05, Banque de France still publishes in NAF Rev. 2 | one mapping without a version |
| GitHub Actions | one scheduled flow; Snowflake trials block outbound calls | Airflow |
| SQL in Snowflake | the largest table has 72.7 million rows | PySpark, reviewed after phase 5 |

The INSEE history says when a value was valid, not when it became known. Only our own dated files
show what was known on a given day.

## Personal data

Names, addresses and free-text judgments are never loaded. Notices about natural persons without
a SIREN are counted, not identified. Published results are aggregates.
