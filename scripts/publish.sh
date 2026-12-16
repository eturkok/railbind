#!/usr/bin/env bash
# Called by the public release job after all verification jobs have passed.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RUNNER_TEMP:?}" "${VERSION:?}" "${GH_TOKEN:?}" "${GITHUB_SHA:?}"
tag="v$VERSION"
image="ghcr.io/eturkok/railbind"
chart="oci://ghcr.io/eturkok/charts"
out="$RUNNER_TEMP/release"
notes="$RUNNER_TEMP/notes.md"
zip="RailBind_$tag.zip"
tgz="railbind-$VERSION.tgz"
archive="railbind-$VERSION-linux-amd64.tar.gz"
mkdir "$out"
cp "$RUNNER_TEMP/application/dist/$zip" "$out/"
python3 scripts/release.py --tag "$tag" --archive "$out/$zip" --notes "$notes"
unzip -p "$out/$zip" railbind/dist/RailBind_Demo.html > "$out/RailBind_Demo.html"
cp "$RUNNER_TEMP/application/reports/postgres-drill.json" "$out/postgres-drill.json"
jq -e '(.before.audited == .before.requests) and (.after.audited == .after.requests) and (.before.journaled == .before.requests) and (.after.journaled == .after.requests) and (.before.requests == 200) and (.after.requests == 200)' "$out/postgres-drill.json" >/dev/null
cp "$RUNNER_TEMP/sbom/image.cdx.json" LICENSE NOTICE THIRD_PARTY_NOTICES.txt "$out/"
jq -e '.bomFormat == "CycloneDX" and (.components | length > 0)' "$out/image.cdx.json" >/dev/null

cp LICENSE NOTICE THIRD_PARTY_NOTICES.txt deploy/railbind/
helm package deploy/railbind --destination "$out"
tar -czf "$out/railbind-$VERSION-multi-dc.tar.gz" LICENSE NOTICE THIRD_PARTY_NOTICES.txt \
  docs/MULTI_DC.md docs/ROLLOUT.md docs/AUDIT.md docs/AUDIT.tr.md deploy/postgres/{grants,relay,audit-reader}.sql deploy/multi-dc/{common,dc-a,dc-b}.yaml \
  deploy/monitoring/{dashboard.json,alerts.yaml} deploy/policies/support.yaml
helm lint "$out/$tgz" -f deploy/pilot/values.example.yaml \
  --set-string image.digest="sha256:$(printf '%064d' 0)"
mv "$RUNNER_TEMP/image/railbind-image.tar.gz" "$out/$archive"
docker load -i "$out/$archive"
id="$(cat "$RUNNER_TEMP/image/image-id.txt")"
test "$(docker inspect railbind:checked -f '{{.Id}}')" = "$id"
test "$(docker inspect railbind:checked -f '{{.Os}}/{{.Architecture}}')" = linux/amd64
test "$(docker inspect railbind:checked -f '{{index .Config.Labels "org.opencontainers.image.version"}}')" = "$VERSION"

# Only a missing manifest is a safe reason to write a new version.
ensure_unused() {
  local result
  if result="$(docker buildx imagetools inspect "$1" --raw 2>&1)"; then
    echo "::error::Refusing to overwrite $1"
    exit 1
  fi
  if ! grep -Eiq 'manifest unknown|not found|name unknown|404' <<<"$result"; then
    echo "::error::Unable to check $1"
    exit 1
  fi
}
printf '%s' "$GH_TOKEN" | helm registry login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
ensure_unused "$image:$VERSION"
ensure_unused "${chart#oci://}/railbind:$VERSION"
# Stage by source revision so a signing failure leaves the release version free.
docker tag "$id" "$image:build-$GITHUB_SHA"
docker push "$image:build-$GITHUB_SHA" | tee "$RUNNER_TEMP/push.log"
digest="$(sed -nE 's/^.*digest: (sha256:[0-9a-f]{64}).*/\1/p' "$RUNNER_TEMP/push.log" | tail -1)"
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
ref="$image@$digest"
echo "$ref" > "$out/image-ref.txt"
# Check the exact release chart and digest with the overlays that users download.
mkdir "$RUNNER_TEMP/overlays"
tar -xzf "$out/railbind-$VERSION-multi-dc.tar.gz" -C "$RUNNER_TEMP/overlays"
profiles="$RUNNER_TEMP/overlays/deploy/multi-dc"
for site in dc-a dc-b; do
  helm template rb "$out/$tgz" -f "$profiles/common.yaml" -f "$profiles/$site.yaml" \
    --set-string "image.repository=$image,image.digest=$digest" > "$RUNNER_TEMP/$site.yaml"
  grep -Fq "$ref" "$RUNNER_TEMP/$site.yaml"
  grep -Fq "railbind.io/site: \"$site\"" "$RUNNER_TEMP/$site.yaml"
done
identity=(--certificate-identity "$GITHUB_SERVER_URL/$GITHUB_WORKFLOW_REF"
          --certificate-oidc-issuer https://token.actions.githubusercontent.com)
cosign sign --yes "$ref"
cosign attest --yes --type cyclonedx --predicate "$out/image.cdx.json" "$ref"
cosign verify "${identity[@]}" "$ref" > "$out/signature.json"
cosign verify-attestation "${identity[@]}" --type cyclonedx "$ref" >/dev/null

(
  cd "$out"
  cosign sign-blob --yes --bundle "$tgz.sigstore.json" "$tgz"
  cosign verify-blob "${identity[@]}" --bundle "$tgz.sigstore.json" "$tgz"
  sha256sum ./* > "$RUNNER_TEMP/SHA256SUMS"
  mv "$RUNNER_TEMP/SHA256SUMS" .
  cosign sign-blob --yes --bundle SHA256SUMS.sigstore.json SHA256SUMS
  cosign verify-blob "${identity[@]}" --bundle SHA256SUMS.sigstore.json SHA256SUMS
)
docker tag "$id" "$image:$VERSION"
docker push "$image:$VERSION"
docker pull "$image:$VERSION"
test "$(docker inspect "$image:$VERSION" -f '{{.Id}}')" = "$id"
docker inspect "$image:$VERSION" -f '{{json .RepoDigests}}' | jq -e --arg ref "$ref" 'index($ref) != null'
helm push "$out/$tgz" "$chart"
mkdir "$RUNNER_TEMP/pulled"
helm pull "$chart/railbind" --version "$VERSION" -d "$RUNNER_TEMP/pulled"
cmp "$out/$tgz" "$RUNNER_TEMP/pulled/$tgz"
cosign verify-blob "${identity[@]}" --bundle "$out/$tgz.sigstore.json" "$RUNNER_TEMP/pulled/$tgz"
helm template rb "$RUNNER_TEMP/pulled/$tgz" -f deploy/pilot/values.example.yaml \
  --set-string "image.repository=$image,image.digest=$digest" > "$RUNNER_TEMP/rendered.yaml"
grep -Fq "$ref" "$RUNNER_TEMP/rendered.yaml"

cat >> "$notes" <<EOF

### Install and verify

- **Image** · \`$ref\`
- **Helm** · \`helm pull $chart/railbind --version $VERSION\`
- **Multi-DC** · [Configure active-active sites]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/MULTI_DC.md) with the common and site-specific Helm overlays in the multi-dc archive.
- [Migrate the journal and configure delivery]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/AUDIT.md)
- [Operate this version]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/ROLLOUT.md) · [Review a YAML policy]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/deploy/policies/support.yaml)
- **Offline** · Download the ZIP for the API and console or open RailBind_Demo.html for a browser-only demo.
- [Verify the signed checksums and packages]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/RELEASING.md) · [Deployment guide]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/OPERATIONS.md)
EOF
gh release create "$tag" "$out"/* --target "$GITHUB_SHA" --title "RailBind $tag" --notes-file "$notes"
gh release download "$tag" --dir "$RUNNER_TEMP/download"
(
  cd "$RUNNER_TEMP/download"
  cosign verify-blob "${identity[@]}" --bundle SHA256SUMS.sigstore.json SHA256SUMS
  sha256sum --check SHA256SUMS
  cosign verify-blob "${identity[@]}" --bundle "$tgz.sigstore.json" "$tgz"
)
echo "[$tag]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/releases/tag/$tag) · $ref" >> "$GITHUB_STEP_SUMMARY"

# Pull both registry packages from a clean client after the release is durable.
# New repositories may need the owner to enable public package visibility.
(
  unset GH_TOKEN GITHUB_TOKEN DOCKER_AUTH_CONFIG
  export DOCKER_CONFIG="$RUNNER_TEMP/anonymous-docker"
  export HELM_REGISTRY_CONFIG="$RUNNER_TEMP/anonymous-helm/config.json"
  mkdir -p "$DOCKER_CONFIG" "$(dirname "$HELM_REGISTRY_CONFIG")" "$RUNNER_TEMP/anonymous"
  for pause in 0 5 15; do
    sleep "$pause"
    if docker pull "$image:$VERSION" && \
       helm pull "$chart/railbind" --version "$VERSION" -d "$RUNNER_TEMP/anonymous" && \
       cmp "$out/$tgz" "$RUNNER_TEMP/anonymous/$tgz" && \
       test "$(docker inspect "$image:$VERSION" -f '{{.Id}}')" = "$id"; then
      echo "Anonymous image and Helm downloads verified for $tag"
      exit 0
    fi
  done
  echo "::error::Release published, but the anonymous registry check failed. Check both GHCR packages before announcing availability."
  exit 1
)
