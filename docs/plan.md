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
| Failures judged Nov 2025 to Oct 2026 | 71,634 against 71,153 published by Banque de France (+0.7%) | usable control total, with a tolerance |
| Same period one year earlier | 68,917 against 68,083 (+1.2%) | the gap is stable |
| Yearly mean 2010 to 2019 | 58,543 against 59,342 (-1.3%) | long series are comparable |
| Failures of the last 12 months without a usable SIREN | 4,646, about as many as the sum of the sector gaps (4,178) | coverage is published by sector |
| Units shown active in SIRENE | 16.9 million | includes dormant units, not a safe denominator |
| Economically active units, INSEE 2024 | 6.0 million | denominator of the rates |
| Openings without a usable SIREN | 12.4% in 2008, 5.7% in 2026 | rejected with a reason; a raw trend would mix failures and better identification |
| Corrections and cancellations linked to their notice | 11,526 of 11,972 and 2,212 of 2,300 | applied to the original notice, the others are rejected |
| Department against postcode | 1,185 of 1,197 equal | BODACC gives the department at the notice date |
| Failed companies active on the judgment date | 57,034 of 61,238 (50,436 today) | join on the judgment date, not on today's state |

Two earlier counts were wrong. The first gave -0.6%: a filter on the word *ouverture* also kept lists
of claims, and hid missing openings. The second, without those lists, gave -8.7%: openings published
under a catch-all label were missing. A small total gap is no proof of quality; it was the checks by
year and by department that revealed both errors.

Agriculture is out of scope for the rates: INSEE publishes no active stock for it. Its failures are
found (1,609 against 1,812 published) and stay in the reconciliation.

## Known source defects

| Defect | Extent | Treatment |
|---|---|---|
| Lists of claims whose label contains *jugement d'ouverture* | 171,508 notices | filter on the judgment family, not only on the label |
| Openings published under a catch-all label (*Autre jugement...*) | Alsace-Moselle: 33 failures seen without them, 2,614 with them, over the last 12 months | the text is read in memory, only its type is stored |
| "Prononce la liquidation", said of new failures and of conversions alike | 24,430 catch-all notices | stored as `liquidation_unspecified`, not counted as a new failure |
| Judgment dates written in French text | 1,719,504 notices, 2008 to 2016, of which 274,332 with a non-breaking space | parsed, all readable |
| Day and month swapped in the publication date | 83,561 openings before 2017 | detected when the judgment is later than the publication; rates use the judgment date |
| Wrongly encoded accents (`procÃ©dure`) | 13,029 notices, 2016 to 2018 | repaired before any filter |

## Definitions

**Failure.** Same definition as Banque de France: a legal unit placed in *redressement* or
*liquidation judiciaire*, dated by the judgment. *Sauvegarde* is excluded. A liquidation that follows
a redressement belongs to the same failure, unless a plan was adopted in between. The rule comes
from their method note, not from the gap. The classifier was tuned on three months and checked on
three others: 97.7% of liquidations and 99.3% of redressements recognised, with a precision of 98.3%
and 99.6%.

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

Names and addresses are never requested. The text of a judgment is read in memory to find its type
and is never stored. Notices about natural persons without
a SIREN are counted, not identified. Published results are aggregates.
