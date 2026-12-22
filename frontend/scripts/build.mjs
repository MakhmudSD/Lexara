import { spawnSync } from 'node:child_process';
import { rmSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const frontend = fileURLToPath(new URL('..', import.meta.url));

export function build({ directory = frontend, spawn = spawnSync } = {}) {
  const manifest = resolve(directory, 'dist', 'release.json');
  const clearManifest = () => rmSync(manifest, { force: true });
  clearManifest();
  let success = false;
  try {
    const result = spawn(process.execPath, [resolve(directory, 'node_modules', 'vite', 'bin', 'vite.js'), 'build'], {
      cwd: directory,
      stdio: 'inherit',
    });
    if (result.error) throw result.error;
    success = result.status === 0;
    return result.status ?? 1;
  } finally {
    // A canceled/failed Vite invocation must not leave a previous or partially
    // emitted manifest available to an operator publishing an old dist folder.
    if (!success) clearManifest();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = build();
}
