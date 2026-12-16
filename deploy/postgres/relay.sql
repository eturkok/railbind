-- Apply as the schema owner to a dedicated login without inherited roles.
BEGIN;
GRANT USAGE ON SCHEMA public TO :"relay_role";
GRANT SELECT ON public.installation, public.rb_schema, public.rb_outbox TO :"relay_role";
GRANT UPDATE (lease, due_ms, attempts, ack_ms) ON public.rb_outbox TO :"relay_role";
COMMIT;
