#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
chart=deploy/railbind
args=(-f deploy/pilot/values.example.yaml --set-string image.digest="sha256:$(printf '%064d' 0)")
helm lint "$chart" "${args[@]}"
render="$(mktemp)"
trap 'rm -f "$render"' EXIT
helm template rb "$chart" "${args[@]}" --set worker.enabled=true --set migration.enabled=true > "$render"
test "$(grep -c '^kind: NetworkPolicy$' "$render")" -eq 6
test "$(grep -c '^kind: Job$' "$render")" -eq 1
test "$(grep -c 'type: ClusterIP' "$render")" -eq 3
! grep -E 'type: (NodePort|LoadBalancer)|kind: Ingress' "$render"
helm template rb "$chart" "${args[@]}" --set admin.enabled=false --set runtime.enabled=false --set migration.enabled=true > "$render"
grep -q '^kind: Job$' "$render"
if grep -q '^kind: Deployment$' "$render"; then exit 1; fi
for invalid in 'runtime.gatewaySources=[]' 'egress.database=[]' 'egress.endpoints=[]' 'admin.gatewaySources=[{"namespace":"unsafe","podLabels":{}}]'; do
  if helm template rb "$chart" "${args[@]}" --set-json "$invalid" >/dev/null 2>&1; then
    echo "Unexpected acceptance of invalid input: $invalid" >&2
    exit 1
  fi
done

# Each cluster gets a complete install. Do not allow both sites to run DDL.
dc=(-f deploy/multi-dc/common.yaml --set-string image.digest="sha256:$(printf '%064d' 0)")
for site in dc-a dc-b; do
  args=("${dc[@]}" -f "deploy/multi-dc/$site.yaml")
  helm lint "$chart" "${args[@]}"
  helm template rb "$chart" "${args[@]}" > "$render"
  test "$(grep -c "railbind.io/site: \"$site\"" "$render")" -eq 2
  test "$(grep -c 'name: RB_SITE_ID' "$render")" -eq 2
  test "$(grep -c 'name: RB_MIN_CATALOG_REVISION' "$render")" -eq 2
  test "$(grep -c 'topology.kubernetes.io/zone' "$render")" -eq 2
  grep -Fq "railbind-runtime-$site" "$render"
  for cidr in 192.0.2.10/32 198.51.100.10/32; do
    test "$(grep -Fc "$cidr" "$render")" -eq 2
  done
  if grep -Eq '^kind: (Ingress|Job)$|type: (NodePort|LoadBalancer)' "$render"; then exit 1; fi
done
helm template rb "$chart" "${dc[@]}" -f deploy/multi-dc/dc-a.yaml --set migration.enabled=true > "$render"
test "$(grep -c '^kind: Job$' "$render")" -eq 1
for invalid in 'migration.enabled=true' 'multiDC.site=unknown' 'multiDC.sites[1]=dc-a' \
               'multiDC.minCatalogRevision=0' 'multiDC.migrationSite=other' 'multiDC.site=BAD_NAME'; do
  if helm template rb "$chart" "${dc[@]}" -f deploy/multi-dc/dc-b.yaml --set "$invalid" >/dev/null 2>&1; then
    echo "Unexpected acceptance of multi-DC setting: $invalid" >&2
    exit 1
  fi
done

ops=("${dc[@]}" -f deploy/multi-dc/dc-a.yaml --set autoscaling.enabled=true --set monitoring.enabled=true --set monitoring.podMonitor=true --set worker.enabled=true --set worker.runtimeDocuments=true)
helm template rb "$chart" "${ops[@]}" > "$render"
grep -q '^kind: HorizontalPodAutoscaler$' "$render"
grep -q '^kind: PodMonitor$' "$render"
test "$(grep -c 'containerPort: 9090' "$render")" -eq 2
test "$(grep -c 'name: RB_WORKER_URL' "$render")" -eq 2
test "$(grep -c '^  replicas:' "$render")" -eq 2
for invalid in 'autoscaling.minReplicas=1' 'autoscaling.maxReplicas=1' 'autoscaling.targetCPU=101' \
               'monitoring.namespace=' 'database.poolSize=65' 'worker.enabled=false' 'multiDC.minCatalogSha256=invalid'; do
  if helm template rb "$chart" "${ops[@]}" --set "$invalid" >/dev/null 2>&1; then
    echo "Unexpected acceptance of $invalid" >&2
    exit 1
  fi
done

delivery=("${ops[@]}" --set relay.enabled=true --set relay.url=https://collector.example.org/audit \
  --set 'relay.destinations[0].cidr=203.0.113.40/32' --set 'relay.destinations[0].port=443' --set audit.hold=true)
helm template rb "$chart" "${delivery[@]}" > "$render"
grep -q 'railbind.relay' "$render"
grep -q 'RB_AUDIT_HOLD' "$render"
test "$(grep -Fc '203.0.113.40/32' "$render")" -eq 1
test "$(grep -Fc 'railbind-relay-mtls' "$render")" -eq 1
for invalid in 'relay.url=http://sink.test/store' 'relay.replicas=0' 'relay.secret=railbind-migration' \
               'relay.destinations[0].cidr=0.0.0.0/0' 'audit.retentionDays=0' 'audit.hold=unknown'; do
  if helm template rb "$chart" "${delivery[@]}" --set "$invalid" >/dev/null 2>&1; then
    echo "Unexpected acceptance of $invalid" >&2
    exit 1
  fi
done
