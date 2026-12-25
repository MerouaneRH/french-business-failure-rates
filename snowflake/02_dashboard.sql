-- noqa: disable=LT02
-- Rights to publish the dashboard. Run once by the account owner, in Snowsight, after 01_setup.sql.
-- Running it again changes nothing. No password and no key appear here.

-- 1. A service user for the deployment. It only has the role that reads the published tables.
use role USERADMIN;

create user if not exists REPORTER_SVC
    type = SERVICE
    default_role = REPORTER
    default_warehouse = PIPELINE_WH
    default_secondary_roles = ()
    comment = 'Deploys the dashboard';

grant role REPORTER to user REPORTER_SVC;

-- 2. A schema for the application. An app runs with the rights of the role that owns it: REPORTER
--    sees REPORTING and nothing else, so the dashboard cannot show a company number.
use role SYSADMIN;

create schema if not exists BUSINESS_FAILURES.DASHBOARD with managed access;

grant usage, create streamlit, create stage
on schema BUSINESS_FAILURES.DASHBOARD to role REPORTER;
