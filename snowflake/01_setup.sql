-- Roles, users, warehouse, database and grants. Run once by the account owner, in Snowsight.
-- Running it again changes nothing, and repairs nothing: scripts/check_access.py finds differences.
-- No password and no key appear here.
-- ACCOUNTADMIN is used for one object only: the spending limit.
-- noqa: disable=LT02

-- 1. Spending limit for every warehouse of the account, including the default COMPUTE_WH.
--    One credit is one hour of an X-Small warehouse. NEVER means the counter is never reset.
use role ACCOUNTADMIN;

create resource monitor if not exists TRIAL_LIMIT with
    credit_quota = 20
    frequency = never
    start_timestamp = immediately
    triggers
        on 50 percent do notify
        on 80 percent do notify
        on 95 percent do suspend
        on 100 percent do suspend_immediate;

alter account set resource_monitor = TRIAL_LIMIT;

-- 2. Roles and service users.
--    A SERVICE user cannot have a password: it signs in with a key pair only.
use role USERADMIN;

create role if not exists LOADER comment = 'Writes the RAW layer';
create role if not exists TRANSFORMER comment = 'Reads RAW, builds every dbt schema';
create role if not exists REPORTER comment = 'Reads the published aggregates only';

grant role LOADER to role SYSADMIN;
grant role TRANSFORMER to role SYSADMIN;
grant role REPORTER to role SYSADMIN;

create user if not exists LOADER_SVC
    type = SERVICE
    default_role = LOADER
    default_warehouse = PIPELINE_WH
    default_secondary_roles = ()
    comment = 'Python ingestion';

create user if not exists TRANSFORMER_SVC
    type = SERVICE
    default_role = TRANSFORMER
    default_warehouse = PIPELINE_WH
    default_secondary_roles = ()
    comment = 'dbt';

grant role LOADER to user LOADER_SVC;
grant role TRANSFORMER to user TRANSFORMER_SVC;

-- 3. Warehouse, database and schemas.
--    WITH MANAGED ACCESS: only the schema owner grants access, not the role that creates a table.
use role SYSADMIN;

-- STANDARD is explicit: without it, this account creates an ADAPTIVE warehouse, billed per query,
-- without a fixed size. Query acceleration is off because the spending limit does not cover it.
create warehouse if not exists PIPELINE_WH with
    warehouse_type = STANDARD
    warehouse_size = XSMALL
    enable_query_acceleration = FALSE
    auto_suspend = 60
    auto_resume = TRUE
    initially_suspended = TRUE
    statement_timeout_in_seconds = 1800;

create database if not exists BUSINESS_FAILURES;

create schema if not exists BUSINESS_FAILURES.RAW with managed access;
create schema if not exists BUSINESS_FAILURES.REFERENCE with managed access;
create schema if not exists BUSINESS_FAILURES.STAGING with managed access;
create schema if not exists BUSINESS_FAILURES.SNAPSHOTS with managed access;
create schema if not exists BUSINESS_FAILURES.INTERMEDIATE with managed access;
create schema if not exists BUSINESS_FAILURES.MARTS with managed access;
create schema if not exists BUSINESS_FAILURES.QUALITY with managed access;
create schema if not exists BUSINESS_FAILURES.REPORTING with managed access;

-- Durable copy of the landing files: the disk of a GitHub Actions runner is erased after each run.
create stage if not exists BUSINESS_FAILURES.RAW.LANDING;

-- 4. LOADER: writes RAW, sees nothing else.
grant usage on warehouse PIPELINE_WH to role LOADER;
grant usage on database BUSINESS_FAILURES to role LOADER;
grant usage, create table on schema BUSINESS_FAILURES.RAW to role LOADER;
grant read on stage BUSINESS_FAILURES.RAW.LANDING to role LOADER;
grant write on stage BUSINESS_FAILURES.RAW.LANDING to role LOADER;

-- 5. TRANSFORMER: reads RAW without being able to change it, builds the dbt schemas.
grant usage on warehouse PIPELINE_WH to role TRANSFORMER;
grant usage on database BUSINESS_FAILURES to role TRANSFORMER;
grant usage on schema BUSINESS_FAILURES.RAW to role TRANSFORMER;
grant select on all tables in schema BUSINESS_FAILURES.RAW to role TRANSFORMER;
grant select on future tables in schema BUSINESS_FAILURES.RAW to role TRANSFORMER;

grant usage, create table, create view on schema BUSINESS_FAILURES.REFERENCE to role TRANSFORMER;
grant usage, create table, create view on schema BUSINESS_FAILURES.STAGING to role TRANSFORMER;
grant usage, create table, create view on schema BUSINESS_FAILURES.SNAPSHOTS to role TRANSFORMER;
grant usage, create table, create view on schema BUSINESS_FAILURES.INTERMEDIATE to role TRANSFORMER;
grant usage, create table, create view on schema BUSINESS_FAILURES.MARTS to role TRANSFORMER;
grant usage, create table, create view on schema BUSINESS_FAILURES.QUALITY to role TRANSFORMER;
grant usage, create table, create view on schema BUSINESS_FAILURES.REPORTING to role TRANSFORMER;

-- 6. REPORTER: reads REPORTING only. MARTS holds the SIREN of sole traders, so it stays closed.
grant usage on warehouse PIPELINE_WH to role REPORTER;
grant usage on database BUSINESS_FAILURES to role REPORTER;
grant usage on schema BUSINESS_FAILURES.REPORTING to role REPORTER;
grant select on all tables in schema BUSINESS_FAILURES.REPORTING to role REPORTER;
grant select on future tables in schema BUSINESS_FAILURES.REPORTING to role REPORTER;
grant select on all views in schema BUSINESS_FAILURES.REPORTING to role REPORTER;
grant select on future views in schema BUSINESS_FAILURES.REPORTING to role REPORTER;
