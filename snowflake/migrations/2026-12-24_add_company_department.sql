-- Run as LOADER, owner of the table, before the load that brings the column.
-- A new account does not need it: the loader creates the table with every column.
alter table BUSINESS_FAILURES.RAW.BODACC_NOTICES
add column if not exists COMPANY_DEPARTMENT_CODE varchar;
