/**
 * Copy the Vazirmatn variable font from node_modules into `public/fonts`.
 *
 * Run automatically before `dev` and `build`. The font is a tracked npm
 * dependency rather than a committed binary or a CDN link, because:
 *
 *   - the Content Security Policy in deploy/nginx/nginx.conf forbids external
 *     font hosts, so it must be self-hosted;
 *   - Google Fonts is slow or unreachable for many Iranian users;
 *   - `next/font/local` needs a real path under the project, and reaching into
 *     `node_modules` from `src/app/layout.tsx` would break the Docker build,
 *     where only `public/` and `.next/` are copied into the runtime image.
 *
 * Idempotent: skips the copy when the destination is already current.
 */

import { copyFileSync, existsSync, mkdirSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const projectRoot = join(here, '..');

const FONT_FILE = 'Vazirmatn[wght].woff2';
const source = join(projectRoot, 'node_modules', 'vazirmatn', 'fonts', 'webfonts', FONT_FILE);
const targetDir = join(projectRoot, 'public', 'fonts');
const target = join(targetDir, FONT_FILE);

if (!existsSync(source)) {
  console.error(
    `[copy-fonts] Missing ${source}\n` +
      '            Run `npm install` first — the font ships in the `vazirmatn` package.',
  );
  process.exit(1);
}

mkdirSync(targetDir, { recursive: true });

// Compare sizes rather than hashing: the font only ever changes when the pinned
// package version does, so this is enough to make repeat builds a no-op.
if (existsSync(target) && statSync(target).size === statSync(source).size) {
  console.log('[copy-fonts] up to date');
  process.exit(0);
}

copyFileSync(source, target);
console.log(`[copy-fonts] copied ${FONT_FILE} (${statSync(target).size} bytes)`);
