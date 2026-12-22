# Verify a Lexara release

A preview can be READY while the public alias still serves an older
production build. Check the exact bytes served by both release surfaces,
not just the provider dashboard or the latest Git branch:

```sh
node scripts/check-release.mjs <expected-full-git-sha>
```

This manual check sends unauthenticated GET requests to the public web
origin's `/release.json` and API origin's `/health`. It never deploys,
promotes, or writes data. Both responses must be JSON and identify the
expected SHA, and the API/database must both be healthy. A wrong, unknown,
missing, or malformed revision fails. A pre-manifest deployment may return
the landing page at this path and will also fail. Independent or deliberately
staged releases may legitimately be on different revisions; the command
will report that they are not yet one aligned release. A Render Free cold
start can time out; recheck after the service reports live rather than
inferring a failed deployment from one timeout.

For a read-only check of individual staging or loopback test origins, pass
both origins after the required SHA. Do not use protected preview links
or embed credentials. The check does not send authorization or cookies,
and it rejects redirects.

## Where revision identity comes from

- Frontend: Vite emits a new static `release.json` during the build. It
  uses [Vercel's Git commit variable](https://vercel.com/docs/environment-variables/system-environment-variables#vercel_git_commit_sha)
  when provided. CI exercises that contract after verifying its checked
  out Git commit matches the workflow SHA. Missing or invalid provider
  metadata means `null`; do not claim a revision for a local or prebuilt
  artifact just to satisfy the check. The build removes an old manifest
  before invoking Vite and
  removes partial manifests on build failure.
- API: `/health` includes the validated
  [Render Git commit](https://render.com/docs/environment-variables#render_git_commit)
  if set. It still performs the existing `SELECT 1` readiness check.
  Health is not a signed-in user-flow test and does not call a model.
- No authorization or provider setting changes are needed for the local
  checks. If a Git-backed build does not expose a system revision, treat
  the result as unverified rather than bypassing the verification gate.

## Migration and reproducibility debt (not changed here)

- The Render Docker command currently runs `alembic upgrade head` before
  uvicorn, and FastAPI startup invokes the migration helper again. The
  older Railway command goes straight to uvicorn, so it depends on the
  startup path. The local README documents an explicit upgrade followed
  by uvicorn, which then also runs startup migrations. Don't remove either
  runtime call without testing a fresh database and a previous-revision
  upgrade on the actual Docker and local boot paths. The SQLite suite
  patches startup migrations and cannot establish Postgres migration
  compatibility.
- The Docker file downloads MiniLM by a floating model name. Python
  requirements are partly unpinned and Docker does not share the CI's
  explicit CPU-only Torch install. Preserve a known-good image and test
  pinned model/runtime inputs on an isolated build before changing them.
  An npm lockfile is already tracked and CI uses `npm ci`.
- Before a release with schema changes, verify the provider restore point,
  rehearse the migration and recovery on an isolated database, and confirm
  backward compatibility before any application rollback. No recovery or
  rollback rehearsal against production was performed for this cleanup.
