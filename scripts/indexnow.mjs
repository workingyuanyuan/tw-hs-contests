// Prints the IndexNow request body for pages whose content changed, or nothing.
//
// Run after `pnpm verify` and before the deploy. A page counts as changed when its
// Markdown twin in dist/ differs from the live one (or the live one is missing). The
// twin is built from the content only, so a change to the skin submits nothing.
//
// The deploy replaces the live twins, so a change that is not submitted now is never seen again:
// when the comparison fails, every page counts as changed; and with INDEXNOW_STATE set (the deploy
// workflow keeps that folder in its cache), the URLs of an earlier deploy that were not submitted
// (pending.json: the request failed, or they were past the 10,000 of one request) go again, and
// those past the 10,000 of this request are written to rest.json for the workflow to keep.
//
// The key file lives at the root of the domain (served by the user site), which
// authorizes every URL on the host, project sites included.
//
// Usage: node scripts/indexnow.mjs > body.json   (empty output: nothing to submit)
import { readFileSync, readdirSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { SITE as SITE_RAW } from '../src/lib/site.mjs';

const INDEXNOW_KEY = '633317ad5747c8e6a159c88e888ec920';
const SITE = SITE_RAW.replace(/\/+$/, '');
const DIST = 'dist';
const STATE = process.env.INDEXNOW_STATE;
const origin = new URL(SITE).origin;

const locs = readdirSync(DIST)
	.filter((f) => /^sitemap-\d+\.xml$/.test(f))
	.flatMap((f) => [...readFileSync(join(DIST, f), 'utf8').matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]));
if (locs.length === 0) throw new Error('indexnow: no URLs in dist/sitemap-*.xml');

/** `${SITE}/a/b/` -> `${SITE}/a/b.md`; the site root -> `${SITE}/index.md`. */
function twinUrl(loc) {
	const trimmed = loc.replace(/\/+$/, '');
	return (trimmed === SITE ? `${SITE}/index` : trimmed) + '.md';
}

/** The live twin, or null when there is none (404, a new page); tried twice. */
async function liveTwin(url) {
	for (let attempt = 0; ; attempt++) {
		try {
			const res = await fetch(url, { signal: AbortSignal.timeout(15000) });
			if (res.ok) return await res.text();
			if (res.status === 404) return null;
			throw new Error(`${url} returned ${res.status}`);
		} catch (e) {
			if (attempt) throw e;
		}
	}
}

let changed = [];
try {
	for (const loc of locs) {
		const twin = twinUrl(loc);
		const local = readFileSync(join(DIST, twin.slice(SITE.length + 1)), 'utf8');
		if ((await liveTwin(twin)) !== local) changed.push(loc);
	}
} catch (e) {
	console.error(`indexnow: the comparison failed (${e.message}); every page counts as changed`);
	changed = [...locs];
}

submit(changed);

/** Prints the body for the changed pages and those still pending, 10,000 at most; keeps the rest. */
function submit(changed) {
	const inSitemap = new Set(locs);
	let pending = [];
	try {
		if (STATE && existsSync(join(STATE, 'pending.json'))) pending = JSON.parse(readFileSync(join(STATE, 'pending.json'), 'utf8')).filter((u) => inSitemap.has(u));
	} catch (e) {
		console.error(`indexnow: ${join(STATE, 'pending.json')} could not be read (${e.message})`);
	}
	const urls = [...new Set([...changed, ...pending])];
	console.error(`indexnow: ${changed.length} of ${locs.length} pages changed, ${pending.length} waiting from earlier deploys`);
	for (const url of urls) console.error(`  ${url}`);
	// IndexNow takes at most 10,000 URLs in one request.
	if (STATE) {
		mkdirSync(STATE, { recursive: true });
		writeFileSync(join(STATE, 'rest.json'), JSON.stringify(urls.slice(10000)) + '\n');
	}
	if (urls.length > 0) {
		console.log(
			JSON.stringify({
				host: new URL(SITE).host,
				key: INDEXNOW_KEY,
				keyLocation: `${origin}/${INDEXNOW_KEY}.txt`,
				urlList: urls.slice(0, 10000),
			})
		);
	}
}
