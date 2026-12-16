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
cp "$RUNNER_TEMP/sbom/image.cdx.json" LICENSE NOTICE THIRD_PARTY_NOTICES.txt "$out/"
jq -e '.bomFormat == "CycloneDX" and (.components | length > 0)' "$out/image.cdx.json" >/dev/null

cp LICENSE NOTICE THIRD_PARTY_NOTICES.txt deploy/railbind/
helm package deploy/railbind --destination "$out"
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
identity=(--certificate-identity "$GITHUB_SERVER_URL/$GITHUB_WORKFLOW_REF"
          --certificate-oidc-issuer https://token.actions.githubusercontent.com)
cosign sign --yes "$ref"
cosign attest --yes --type cyclonedx --predicate "$out/image.cdx.json" "$ref"
cosign verify "${identity[@]}" "$ref" > "$out/signature.json"
cosign verify-attestation "${identity[@]}" --type cyclonedx "$ref" >/dev/null

(
  cd "$out"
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
helm template rb "$RUNNER_TEMP/pulled/$tgz" -f deploy/pilot/values.example.yaml \
  --set-string "image.repository=$image,image.digest=$digest" > "$RUNNER_TEMP/rendered.yaml"
grep -Fq "$ref" "$RUNNER_TEMP/rendered.yaml"

cat >> "$notes" <<EOF

### Install and verify

- **Image** · \`$ref\`
- **Helm** · \`helm pull $chart/railbind --version $VERSION\`
- **Offline** · Download the ZIP for the API and console or open RailBind_Demo.html for a browser-only demo.
- [Verify the signed checksums and packages]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/RELEASING.md) · [Deployment guide]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/OPERATIONS.md)
EOF
gh release create "$tag" "$out"/* --target "$GITHUB_SHA" --title "RailBind $tag" --notes-file "$notes"
gh release download "$tag" --dir "$RUNNER_TEMP/download"
(
  cd "$RUNNER_TEMP/download"
  cosign verify-blob "${identity[@]}" --bundle SHA256SUMS.sigstore.json SHA256SUMS
  sha256sum --check SHA256SUMS
)
echo "[$tag]($GITHUB_SERVER_URL/$GITHUB_REPOSITORY/releases/tag/$tag) · $ref" >> "$GITHUB_STEP_SUMMARY"
