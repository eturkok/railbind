# RailBind releases

[Download the latest release](https://github.com/eturkok/railbind/releases/latest) · [Changelog](../CHANGELOG.md) · [Deployment](OPERATIONS.md) · [Pilot checks](PILOT.md)

## Choose a distribution

| Goal | Asset | How to start |
| --- | --- | --- |
| Explore the console | `RailBind_Demo.html` | Open in a browser. All data is in memory. No API or model is called. |
| Run the API and built console | `RailBind_v0.10.0.zip` | Extract the ZIP, enter `railbind/` and run `./run.sh` with Python 3.14. First start downloads locked dependencies. |
| Import the image without registry access | `railbind-0.10.0-linux-amd64.tar.gz` | Use `docker load` after verification. The archive loads as `railbind:checked`. Retag the image for your registry. |
| Deploy to Kubernetes or OpenShift | `railbind-0.10.0.tgz` | Use the Helm chart with your own values and a verified image digest. |

For two or more data centers, use the [deployment guide](MULTI_DC.md). The signed checksum list also covers `railbind-0.10.0-multi-dc.tar.gz`, which contains the Helm overlays, monitoring files, sample policy, database grants and [audit runbook](AUDIT.md). Extract it alongside the application source tree in a clean directory.

The GitHub-generated source snapshots omit compiled assets. The named RailBind ZIP includes the compiled console and standalone demo. Each release includes the Apache license, project notice and third-party browser notices.

## Verify a download

Use GitHub CLI, Cosign 3 and GNU Coreutils. Download into a new directory. Check the signing identity against the release workflow and ref. A release triggered by a version tag uses `refs/tags/v0.10.0` in the identity.

```sh
mkdir railbind-0.10.0 && cd railbind-0.10.0
gh release download v0.10.0 --repo eturkok/railbind
issuer=https://token.actions.githubusercontent.com
identity=https://github.com/eturkok/railbind/.github/workflows/release.yaml@refs/heads/main
cosign verify-blob --certificate-identity "$identity" --certificate-oidc-issuer "$issuer" \
  --bundle SHA256SUMS.sigstore.json SHA256SUMS
sha256sum --check SHA256SUMS
```

Stop if verification fails. On macOS, use `shasum -a 256 -c SHA256SUMS`. The signed checksum list covers the PostgreSQL drill report, detached chart signature, application ZIP, demo, chart, image archive, image reference, signature record, license files and CycloneDX inventory. It excludes the list itself, its signature bundle and GitHub-generated source snapshots.

## Verify the registry packages

```sh
ref=$(cat image-ref.txt)
cosign verify --certificate-identity "$identity" --certificate-oidc-issuer "$issuer" "$ref"
cosign verify-attestation --type cyclonedx --certificate-identity "$identity" \
  --certificate-oidc-issuer "$issuer" "$ref"
docker pull "$ref"
mkdir -p registry
helm pull oci://ghcr.io/eturkok/charts/railbind --version 0.10.0 -d registry
cmp railbind-0.10.0.tgz registry/railbind-0.10.0.tgz
cosign verify-blob --certificate-identity "$identity" --certificate-oidc-issuer "$issuer" \
  --bundle railbind-0.10.0.tgz.sigstore.json registry/railbind-0.10.0.tgz
```

The detached Sigstore bundle authenticates the exact chart bytes from GitHub and OCI. The versioned image is `ghcr.io/eturkok/railbind:0.10.0` for Linux AMD64. Use the immutable digest from the verified reference for deployments. To preview the manifests, replace the example values with your reviewed site configuration.

```sh
helm template railbind ./railbind-0.10.0.tgz -f site-values.yaml \
  --set-string "image.repository=${ref%@*},image.digest=${ref#*@}"
```

A registry mirror may change the manifest digest. Verify the mirrored image independently and use that registry's digest. The [deployment guide](OPERATIONS.md) covers database provisioning, migrations, TLS and network isolation. Keep management and inference behind their respective gateways. Complete the [pilot](PILOT.md) before enabling live traffic.

## Publish a new version

1. Update the API and MCP versions, console, npm lockfile, Compose image, Docker label and both chart versions. Set [the release version](../.github/release-version) to `vX.Y.Z`. Run `make contracts` to refresh the API schema, rule metadata and [README badge](assets/release.svg). Add the newest dated entry to [CHANGELOG.md](../CHANGELOG.md) and update example commands.
2. Run `make lint quality package` and `.venv/bin/python scripts/release.py --tag vX.Y.Z --archive dist/RailBind_vX.Y.Z.zip`. Check migration and rollback instructions.
3. Commit the generated files and version change together. Merging the reviewed change to main starts [Publish RailBind](../.github/workflows/release.yaml). Ordinary pushes run verification only. A matching version tag on a commit in main or a manual dispatch on main also starts publication. Use one trigger per version.
4. The verification workflow exercises the split stack, checks the chart, runs the application checks and scans the exact image exported for release. The publish job needs GitHub contents and packages write access and OIDC for keyless signing. It checks the image ID, signs the digest, attaches the SBOM and signs the asset checksums. Existing release versions are protected against replacement.
5. Confirm that the downloaded assets pass verification. On first publication, check the visibility of both GHCR packages independently using an unauthenticated client. If a run stops after a version has been written, inspect the published digests and release state before retrying. Use a new patch version for changed artifacts.

The [candidate registry workflow](../.github/workflows/candidate.yaml) is a separate manual path for an operator's own registry. Neither workflow deploys into a cluster.
