/** Stamp the current output via Rollup, never copy a prior manifest from disk. */
export function releaseRevision(value) {
  const revision = typeof value === 'string' ? value.trim().toLowerCase() : '';
  return /^[0-9a-f]{40}$/.test(revision) && !/^0+$/.test(revision) ? revision : null;
}

export function releaseManifest(revision = process.env.VERCEL_GIT_COMMIT_SHA) {
  return {
    name: 'lexara-release-manifest',
    apply: 'build',
    generateBundle() {
      this.emitFile({
        type: 'asset',
        fileName: 'release.json',
        source: JSON.stringify({ revision: releaseRevision(revision) }) + '\n',
      });
    },
  };
}
