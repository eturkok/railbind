-- Run as the schema owner after migration, with psql -v admin_role=... -v runtime_role=...
-- The database and both login roles must already exist. Keep this schema dedicated to RailBind.
BEGIN;
GRANT USAGE ON SCHEMA public TO :"admin_role", :"runtime_role";
GRANT SELECT ON public.installation, public.rb_schema, public.catalog TO :"admin_role", :"runtime_role";
GRANT UPDATE ON public.catalog TO :"admin_role";
GRANT SELECT, INSERT, UPDATE, DELETE ON public.drafts TO :"admin_role";
GRANT INSERT ON public.audit TO :"admin_role";
REVOKE DELETE ON public.events FROM :"admin_role";
GRANT SELECT, INSERT ON public.events TO :"admin_role";
GRANT INSERT ON public.events TO :"runtime_role";
GRANT INSERT (event_id,kind,ref,created_ms,request_id,payload,digest,due_ms) ON public.rb_outbox TO :"admin_role", :"runtime_role";
GRANT SELECT ON public.rb_outbox, public.rb_inflight TO :"admin_role";
GRANT INSERT, DELETE ON public.rb_inflight TO :"runtime_role";
GRANT SELECT (trace) ON public.rb_inflight TO :"runtime_role";

-- Retention runs under the schema owner. Neither workload can delete raw decisions.
CREATE OR REPLACE FUNCTION public.rb_expire(cutoff bigint) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  removed integer;
BEGIN
  WITH eligible AS MATERIALIZED (
    SELECT o.kind, o.ref FROM public.rb_outbox o
    WHERE o.ack_ms IS NOT NULL AND o.kind <> 'intent'
      AND o.created_ms < least(cutoff, (extract(epoch FROM now()) * 1000)::bigint - 86400000)
      AND NOT EXISTS (SELECT FROM public.rb_outbox i
                      WHERE i.kind='intent' AND i.ref=o.ref AND i.ack_ms IS NULL)
    ORDER BY o.created_ms LIMIT 1000 FOR UPDATE OF o SKIP LOCKED
  ), decisions AS (
    DELETE FROM public.events e USING eligible x WHERE x.kind='decision' AND e.trace=x.ref
  )
  DELETE FROM public.rb_outbox o USING eligible x
    WHERE o.ref=x.ref AND (o.kind=x.kind OR (x.kind='decision' AND o.kind='intent'));
  GET DIAGNOSTICS removed = ROW_COUNT;
  RETURN removed;
END;
$$;
REVOKE ALL ON FUNCTION public.rb_expire(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.rb_expire(bigint) TO :"admin_role";
COMMIT;
