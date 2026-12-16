-- Run as the schema owner after migration, with psql -v admin_role=... -v runtime_role=...
-- The database and both login roles must already exist. Keep this schema dedicated to RailBind.
BEGIN;
GRANT USAGE ON SCHEMA public TO :"admin_role", :"runtime_role";
GRANT SELECT ON public.installation, public.rb_schema, public.catalog TO :"admin_role", :"runtime_role";
GRANT UPDATE ON public.catalog TO :"admin_role";
GRANT SELECT, INSERT, UPDATE, DELETE ON public.drafts TO :"admin_role";
GRANT INSERT ON public.audit TO :"admin_role";
GRANT SELECT, INSERT, DELETE ON public.events TO :"admin_role";
GRANT INSERT ON public.events TO :"runtime_role";
COMMIT;
