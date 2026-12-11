// Reads page frontmatter straight from disk, for scripts that run outside Astro
// (scripts/check-dist.mjs).

import { readdirSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { isDeepStrictEqual } from 'node:util';
import { parse } from 'yaml';

const DOCS_DIR = fileURLToPath(new URL('../content/docs/', import.meta.url));

function walk(dir) {
	return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
		e.isDirectory() ? walk(join(dir, e.name)) : e.name.endsWith('.md') ? [join(dir, e.name)] : []
	);
}

/**
 * Every page as `{ id, data }`, with ids matching the content collection ids. `cache`
 * (has, get, set by key; scripts/check-pool.mjs) keeps parsed frontmatter between runs, keyed by
 * its text; a value JSON cannot carry is parsed every time.
 */
export function readPages({ cache, key = (text) => text } = {}) {
	const frontmatter = (text) => {
		if (!cache) return parse(text);
		const k = 'frontmatter ' + key(text);
		if (cache.has(k)) return cache.get(k);
		const data = parse(text);
		if (isDeepStrictEqual(JSON.parse(JSON.stringify(data)), data)) cache.set(k, data);
		return data;
	};
	return walk(DOCS_DIR)
		.map((file) => {
			const rel = relative(DOCS_DIR, file).replace(/\\/g, '/').replace(/\.md$/, '');
			const id = rel === 'index' ? 'index' : rel.replace(/\/index$/, '');
			const match = /^---\n([\s\S]*?)\n---/.exec(readFileSync(file, 'utf8'));
			return { id, data: match ? frontmatter(match[1]) : {} };
		})
		.filter((page) => !page.data.draft)
		.sort((a, b) => a.id.localeCompare(b.id));
}

/**
 * Old addresses of pages that now live elsewhere (`live` in data/moved.json, written by
 * pipeline/build_pages.py), as `{ id, to }`: old page id and the id of its page now.
 * Read from the site's folder, where every command runs: in a build this module is bundled
 * into another folder, so a path relative to it finds nothing.
 */
export function readMoved() {
	const map = JSON.parse(readFileSync(join(process.cwd(), 'data/moved.json'), 'utf8')).live;
	return Object.entries(map).map(([id, to]) => ({ id, to }));
}
