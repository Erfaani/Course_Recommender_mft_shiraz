/**
 * Copy the Estedad variable font from node_modules into `public/fonts`.
 *
 * Run automatically before `dev` and `build`. The font is a tracked npm
 * dependency rather than a committed binary or a CDN link, because:
 *
 *   - the Content Security Policy in deploy/nginx/nginx.conf forbids external
 *     font hosts, so it must be self-hosted;
 *   - Google Fonts is slow or unreachable for many Iranian users;
 *   - reaching into `node_modules` from CSS at request time would break the
 *     Docker build, where only `public/` and `.next/` are copied into the
 *     runtime image.
 *
 * Only the `arabic` (Persian script) and `latin` (course titles routinely mix
 * in English terms — "Python", "Django") subsets are copied; `latin-ext` and
 * `vietnamese` carry glyphs this UI never renders. `src/styles/fonts.css`
 * declares both under one family via `unicode-range`, so the browser fetches
 * whichever subset a given piece of text actually needs.
 *
 * Idempotent: skips a copy once the destination is already current.
 */

import { copyFileSync, existsSync, mkdirSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const projectRoot = join(here, '..');

const FONT_FILES = ['estedad-arabic-wght-normal.woff2', 'estedad-latin-wght-normal.woff2'];
const sourceDir = join(projectRoot, 'node_modules', '@fontsource-variable', 'estedad', 'files');
const targetDir = join(projectRoot, 'public', 'fonts');

mkdirSync(targetDir, { recursive: true });

for (const file of FONT_FILES) {
  const source = join(sourceDir, file);
  const target = join(targetDir, file);

  if (!existsSync(source)) {
    console.error(
      `[copy-fonts] Missing ${source}\n` +
        '            Run `npm install` first — the font ships in the `@fontsource-variable/estedad` package.',
    );
    process.exit(1);
  }

  // Compare sizes rather than hashing: the font only ever changes when the
  // pinned package version does, so this is enough to make repeat builds a no-op.
  if (existsSync(target) && statSync(target).size === statSync(source).size) {
    console.log(`[copy-fonts] ${file} up to date`);
    continue;
  }

  copyFileSync(source, target);
  console.log(`[copy-fonts] copied ${file} (${statSync(target).size} bytes)`);
}
