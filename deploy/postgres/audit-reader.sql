-- Operator-only export job. Supply a dedicated, pre-created login with no inherited roles.
BEGIN;
GRANT USAGE ON SCHEMA public TO :"audit_reader";
GRANT SELECT ON public.installation, public.events, public.audit TO :"audit_reader";
COMMIT;
