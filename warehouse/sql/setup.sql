-- Run once in Snowflake, as the administrator. Everything after this is done by the program.
use role accountadmin;

-- a small warehouse that stops after a minute, and a limit of 20 credits a month
create resource monitor if not exists fpl_limit with credit_quota = 20
  frequency = monthly start_timestamp = immediately
  triggers on 80 percent do notify on 100 percent do suspend_immediate;
create warehouse if not exists fpl_wh warehouse_size = xsmall
  auto_suspend = 60 auto_resume = true initially_suspended = true
  resource_monitor = fpl_limit;

-- a role that can only use its own database
create database if not exists fpl;
create role if not exists fpl_loader;
grant usage on warehouse fpl_wh to role fpl_loader;
grant usage, create schema on database fpl to role fpl_loader;
grant role fpl_loader to role sysadmin;

-- a user for the program, which signs in with a key and has no password
create user if not exists fpl_loader type = service
  default_role = fpl_loader default_warehouse = fpl_wh default_namespace = fpl
  rsa_public_key = '<your public key, without the first and last line>';
grant role fpl_loader to user fpl_loader;

select 'Ready' as result;
