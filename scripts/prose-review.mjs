// The prose ledger, shared by every site (see ../AGENTS.md, "Acceptance"). Copy this file and
// scripts/prose-rubric.md unchanged between sites; site settings go in scripts/prose-site.mjs.
//
// Rules about page text that need judgment (text about the page or the site, a sentence that
// restates another, prose that names its source as the speaker) have no fixed wording, so a
// pattern catches only the phrasings already seen. A reader reads each unit of
// the site's own prose once; the units it passes are recorded, hashed, in reviews/prose-ledger.json,
// and so are the units it flags, which `run` does not send again: a flagged unit passes only when its
// wording changes or it is accepted, never by asking again until a reader lets it through.
// `pnpm verify` fails for a unit that is not in the ledger, so new or changed wording cannot go
// live unread. The deploy needs no model: it only compares hashes.
//
// A unit is the title, the answer line, the caveat, a heading, a table's header row,
// a long table cell, or a sentence of a paragraph or list item. Quotations, code, text the site
// shows as its source gives it (prose-site.mjs) and locales a script writes from another are not
// the site's prose and are left out. Before hashing, link texts that lead to the site's pages, the
// page's own names, quoted names and numbers are masked, so one template sentence is one unit on
// however many pages it appears. The rubric's hash is stored in the ledger: a changed rubric
// means every unit is read again.
//
//   node scripts/prose-review.mjs status                      unread units (after `pnpm build`)
//   node scripts/prose-review.mjs run [--jobs 4] [--limit N]   a reader reads them; passes are recorded
//   node scripts/prose-review.mjs accept <hash> <reason>       record a unit the reader flagged wrongly
//
// Each save merges with the ledger as it is on disk at that moment, so runs and accepts of other
// sessions on the same checkout are kept.
//
// `run` prints each flagged unit with its page and the rule; fix the page, build, and run again.
// The reader is the shell command in PROSE_READER: it gets the prompt on stdin and prints its
// answer on stdout. Which model reads is the choice of the agent that runs it. A batch whose reader
// fails (a quota, a timeout) stays unread; run again later and only the unread units are read.

import { readFileSync, writeFileSync, existsSync, mkdirSync, renameSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { runPool, servePool, poolTask, PageCache, hash, fileHash, codeHash } from './check-pool.mjs';
import site from './prose-site.mjs';

const ROOT = fileURLToPath(new URL('../', import.meta.url));
const DIST = join(ROOT, 'dist');
const LEDGER = join(ROOT, 'reviews', 'prose-ledger.json');
const RUBRIC = fileURLToPath(new URL('./prose-rubric.md', import.meta.url));
const sha = (text) => createHash('sha256').update(text).digest('hex').slice(0, 16);
const squash = (text) => text.replace(/\s+/g, ' ').trim();
const CJK = /[぀-ヿ㐀-鿿가-힯]/;

/** Words of a text: a CJK character counts as one, a run of Latin letters or digits as one. */
const size = (text) => (text.match(/[぀-ヿ㐀-鿿가-힯]|[\p{L}\p{N}]+/gu) || []).length;

/** The pages of the built site, from dist/index.json: path below the base, language and contract fields. */
export function sitePages(dist = DIST) {
	const entries = JSON.parse(readFileSync(join(dist, 'index.json'), 'utf8'));
	const list = Array.isArray(entries) ? entries : entries.pages;
	const base = list.map((e) => new URL(e.url).pathname).filter((p) => p.endsWith('/')).sort((a, b) => a.length - b.length)[0];
	return list.map((e) => ({ ...e, path: new URL(e.url).pathname.slice(base.length), base }));
}

const derived = (path) => (site.derived || []).some((dir) => path === `${dir}/` || path.startsWith(`${dir}/`));

/**
 * A masker for names: every title and alias in dist/index.json, in any language. Names are
 * looked up by their first two characters, so a site with thousands of pages stays fast.
 */
export function nameMasker(pages) {
	const buckets = new Map();
	for (const p of pages) {
		for (const name of [p.title, ...(p.aliases || [])]) {
			if (!name || name.length < 2) continue;
			const key = name.slice(0, 2);
			if (!buckets.has(key)) buckets.set(key, new Set());
			buckets.get(key).add(name);
		}
	}
	const sorted = new Map([...buckets].map(([k, set]) => [k, [...set].sort((a, b) => b.length - a.length)]));
	return (text) => {
		let out = '';
		for (let i = 0; i < text.length; ) {
			const hit = (sorted.get(text.slice(i, i + 2)) || []).find((n) => text.startsWith(n, i));
			if (hit) {
				out += '⟨名⟩';
				i += hit.length;
			} else out += text[i++];
		}
		return out;
	};
}

/** Masks what varies between pages written from one template, so the unit hashes the same. */
export function mask(text, names = (t) => t) {
	return names(squash(text))
		.replace(/「[^」]*」|『[^』]*』|“[^”]*”|《[^》]*》|"[^"]*"/g, '⟨引⟩')
		.replace(/\d[\d.,:/\-–]*/g, '#');
}

function sentences(text) {
	return text
		.split(/(?<=[。！？])\s*|(?<=[.!?])\s+(?=\S)/)
		.map(squash)
		.filter(Boolean);
}

/** The units of the site's own prose on one built page, in reading order. */
export function unitsOf(doc, page, names = nameMasker([page])) {
	const skip = (site.skip?.(page.path, page.lang) || []).map(squash).filter((s) => s.length > 1).sort((a, b) => b.length - a.length);
	const out = [];
	const push = (kind, raw, head) => {
		let text = squash(raw || '');
		for (const s of skip) if (text.includes(s)) text = squash(text.split(s).join(' '));
		const masked = mask(text, names);
		if (size(masked.replace(/⟨[名引]⟩/g, '')) < (kind === 'cell' ? 8 : 3)) return;
		out.push(head ? { kind, text, key: sha(masked), head } : { kind, text, key: sha(masked) });
	};
	push('title', page.title);
	push('answer', page.answer);
	push('caveat', page.caveat);
	const content = doc.querySelector('main .sl-markdown-content');
	if (!content) return out;
	const copy = content.cloneNode(true);
	const drop = ['pre', 'script', 'style', 'blockquote', '.agent-note', '.answer', '.facts', '.not-found', '.sl-anchor-link', '.sr-only', ...(site.skipSelectors || [])];
	for (const el of copy.querySelectorAll(drop.join(','))) el.remove();
	// A link to one of the site's pages names that page; its text varies from page to page.
	for (const a of copy.querySelectorAll('a[href]')) {
		const href = a.getAttribute('href');
		if (href.startsWith(page.base) || href.startsWith('/') || href.startsWith('#')) a.textContent = '⟨名⟩';
	}
	for (const el of copy.querySelectorAll('h2, h3, h4, h5, h6, thead tr, td, p, li, dt, dd, figcaption')) {
		const tag = el.tagName.toLowerCase();
		if (/^h\d$/.test(tag)) push('heading', el.textContent);
		else if (tag === 'tr') push('table head', [...el.children].map((c) => squash(c.textContent)).join(' | '));
		else if (tag === 'td') {
			// a cell is read with its table's header row, which can name whose words the cells hold
			const head = el.closest('table')?.querySelector('thead tr');
			push('cell', el.textContent, head ? [...head.children].map((c) => squash(c.textContent)).join(' | ') : undefined);
		}
		else {
			if (el.closest('li') && el.closest('li') !== el) continue;
			const own = el.cloneNode(true);
			for (const nested of own.querySelectorAll('ul, ol, table')) nested.remove();
			let text = squash(own.textContent);
			for (const s of skip) if (text.includes(s)) text = text.split(s).join(' ');
			for (const s of sentences(text)) push('sentence', s);
		}
	}
	return out;
}

// jsdom takes a quarter of a second to load; a run whose pages are all cached does without it.
function jsdom(html) {
	const { JSDOM, VirtualConsole } = createRequire(import.meta.url)('jsdom');
	return new JSDOM(html, { virtualConsole: new VirtualConsole() });
}

/** The ledger's entries under the current rubric: every one is dropped when the rubric changed. */
function current(rubric) {
	const ledger = existsSync(LEDGER) ? JSON.parse(readFileSync(LEDGER, 'utf8')) : {};
	if (ledger.rubric !== rubric) return { read: [], accepted: {}, flagged: {} };
	return { read: ledger.read || [], accepted: ledger.accepted || {}, flagged: ledger.flagged || {} };
}

function loadLedger() {
	const rubric = sha(readFileSync(RUBRIC, 'utf8'));
	const ledger = current(rubric);
	return { rubric, ledger, known: new Set([...ledger.read, ...Object.keys(ledger.accepted)]) };
}

/**
 * Adds to the ledger on disk: units read, accepted and flagged. A unit read or accepted is no longer
 * flagged; `live`, when given, drops the flags of units no page has any more.
 */
function saveLedger(rubric, add, live) {
	mkdirSync(join(ROOT, 'reviews'), { recursive: true });
	const now = current(rubric);
	const read = [...new Set([...now.read, ...(add.read || [])])].sort();
	const accepted = { ...now.accepted, ...(add.accepted || {}) };
	const passed = new Set([...read, ...Object.keys(accepted)]);
	const flagged = Object.fromEntries(Object.entries({ ...now.flagged, ...(add.flagged || {}) })
		.filter(([k]) => !passed.has(k) && (!live || live.has(k))).sort());
	const body = { rubric, read, accepted: Object.fromEntries(Object.entries(accepted).sort()) };
	if (Object.keys(flagged).length) body.flagged = flagged;
	// Beside the ledger, so the rename never crosses file systems; removed when the save fails.
	const tmp = `${LEDGER}.${process.pid}.tmp`;
	try {
		writeFileSync(tmp, JSON.stringify(body, null, '\t') + '\n');
		renameSync(tmp, LEDGER);
	} finally {
		rmSync(tmp, { force: true });
	}
}

/** One page's units: the page's file in dist/, read with the names of every page masked. */
let unitContext;
function unitsOfPage(dist, i) {
	if (unitContext?.dist !== dist) {
		const all = sitePages(dist);
		unitContext = { dist, names: nameMasker(all), pages: all.filter((p) => !derived(p.path)) };
	}
	const page = unitContext.pages[i];
	const dom = jsdom(readFileSync(join(dist, page.path, 'index.html'), 'utf8'));
	const units = unitsOf(dom.window.document, page, unitContext.names);
	dom.window.close();
	return units;
}

/**
 * Every page's units, with the page they first appear on. Pages are read in worker threads
 * (scripts/check-pool.mjs); a page's units are kept in a cache under a hash of its HTML, its
 * index.json entry, the text it shows as given, the names of every page and these scripts.
 */
async function allUnits(dist = DIST) {
	const all = sitePages(dist);
	const pages = all.filter((p) => !derived(p.path));
	const cache = new PageCache(ROOT, 'prose-units');
	const common = hash(
		codeHash(ROOT),
		all.map((p) => [p.title, p.aliases || []])
	);
	const lists = new Array(pages.length);
	const skipHashes = new Map();
	const todo = [];
	pages.forEach((page, i) => {
		const file = join(dist, page.path, 'index.html');
		if (!existsSync(file)) return;
		// A site whose skip() is slow (it parses the page) names what skip() reads in skipKey() instead.
		const skipped = site.skipKey ? site.skipKey(page.path, page.lang) : (site.skip?.(page.path, page.lang) ?? null);
		// skip() often returns one large list for every page of a language: hash each list once.
		if (skipped && typeof skipped === 'object' && !skipHashes.has(skipped)) skipHashes.set(skipped, hash(skipped));
		const key = hash(common, page, skipHashes.get(skipped) ?? skipped, fileHash(file));
		if (cache.has(key)) lists[i] = cache.get(key);
		else todo.push({ i, key });
	});
	const done = await runPool(new URL(import.meta.url), 'prose-units', todo.map(({ i }) => ({ dist, i })));
	todo.forEach(({ i, key }, n) => {
		lists[i] = done[n];
		cache.set(key, done[n]);
	});
	cache.save();
	const units = new Map();
	lists.forEach((list, i) => {
		if (!list) return;
		const page = pages[i];
		let prev = '';
		for (const u of list) {
			if (!units.has(u.key)) units.set(u.key, { ...u, page: page.path || '/', title: page.title, answer: page.answer, prev, pages: 0 });
			units.get(u.key).pages++;
			prev = u.text;
		}
	});
	return units;
}

/** For check-dist: fails for each page whose prose has units the ledger lacks. */
export async function checkProse(fail, dist = DIST) {
	const { known } = loadLedger();
	const units = await allUnits(dist);
	const unread = [...units.values()].filter((u) => !known.has(u.key));
	const byPage = new Map();
	for (const u of unread) byPage.set(u.page, [...(byPage.get(u.page) || []), u]);
	for (const [page, list] of byPage) {
		fail(page, `${list.length} unit(s) of prose not read (node scripts/prose-review.mjs run): “${list[0].text.slice(0, 70)}”`);
	}
}

function readerCommand(prompt) {
	return new Promise((resolve, reject) => {
		const child = spawn(process.env.PROSE_READER, { shell: true, cwd: ROOT, stdio: ['pipe', 'pipe', 'pipe'] });
		let stdout = '';
		let stderr = '';
		child.stdout.on('data', (d) => (stdout += d));
		child.stderr.on('data', (d) => (stderr = (stderr + d).slice(-400)));
		child.on('error', reject);
		child.on('close', (code) => {
			code === 0 && stdout.trim() ? resolve(stdout) : reject(new Error(`reader exited ${code}: ${squash(stderr).slice(-200)}`));
		});
		child.stdin.end(prompt);
	});
}

function parseAnswer(text, count) {
	const m = text.match(/\[[\s\S]*\]/);
	if (!m) throw new Error('no JSON array in the reader’s answer');
	const list = JSON.parse(m[0]);
	const byI = new Map(list.map((r) => [r.i, r]));
	return Array.from({ length: count }, (_, i) => byI.get(i));
}

async function run(args) {
	if (!process.env.PROSE_READER) {
		console.error('PROSE_READER is not set: a shell command that gets the prompt on stdin and prints the answer on stdout.');
		process.exit(2);
	}
	const jobs = Number(args[args.indexOf('--jobs') + 1]) || 4;
	const limit = args.includes('--limit') ? Number(args[args.indexOf('--limit') + 1]) : Infinity;
	const { rubric, ledger, known } = loadLedger();
	const units = await allUnits();
	const unread = [...units.values()].filter((u) => !known.has(u.key));
	// Flagged by an earlier run: listed again, not read again.
	const earlier = unread.filter((u) => ledger.flagged[u.key]).map((u) => ({ ...u, ...ledger.flagged[u.key], earlier: true }));
	const pending = unread.filter((u) => !ledger.flagged[u.key]).slice(0, limit);
	console.log(`${pending.length} unit(s) to read${earlier.length ? `, ${earlier.length} flagged earlier (fix the page, or accept)` : ''}`);
	const rules = readFileSync(RUBRIC, 'utf8');
	const batches = [];
	for (let i = 0; i < pending.length; i += 80) batches.push(pending.slice(i, i + 80));
	const flags = [];
	let done = 0;
	let failed = 0;
	const work = async (batch) => {
		const items = batch.map((u, i) => ({ i, page: u.page, title: u.title, answer: u.answer, before: u.prev, ...(u.head ? { table_head: u.head } : {}), kind: u.kind, text: u.text }));
		const prompt = `${rules}\n\n## Units\n\n${JSON.stringify(items, null, 1)}\n`;
		let answers;
		for (let attempt = 0; attempt < 2 && !answers; attempt++) {
			try {
				answers = parseAnswer(await readerCommand(prompt), batch.length);
			} catch (e) {
				if (attempt) {
					failed += batch.length;
					console.error(`a batch failed twice; its units stay unread. ${e.message}`);
				}
			}
		}
		const read = [];
		const flagged = {};
		if (answers) {
			batch.forEach((u, i) => {
				const a = answers[i];
				if (a?.ok === true) read.push(u.key);
				else if (a) {
					flags.push({ ...u, rule: a.rule, why: a.why });
					flagged[u.key] = { rule: a.rule, why: a.why };
				}
			});
		}
		done += batch.length;
		saveLedger(rubric, { read, flagged });
		console.log(`${done}/${pending.length} done: ${done - failed - flags.length} passed, ${flags.length} flagged, ${failed} failed`);
	};
	const queue = [...batches];
	await Promise.all(Array.from({ length: jobs }, async () => {
		while (queue.length) await work(queue.shift());
	}));
	saveLedger(rubric, {}, new Set(units.keys()));
	flags.push(...earlier);
	mkdirSync(DIST, { recursive: true });
	writeFileSync(join(DIST, 'prose-flags.json'), JSON.stringify(flags, null, 1));
	for (const f of flags) console.log(`- ${f.page} [${f.rule}]${f.earlier ? ' (flagged earlier)' : ''} ${f.text}\n  ${f.why} (${f.key}, on ${f.pages} page(s))`);
	console.log(`${flags.length} flagged, ${failed} not read (reader failed); the list is in dist/prose-flags.json`);
	if (failed) process.exitCode = 1;
}

if (poolTask('prose-units')) {
	await servePool(({ dist, i }) => unitsOfPage(dist, i));
} else if (process.argv[1] === fileURLToPath(import.meta.url)) {
	const [cmd, ...args] = process.argv.slice(2);
	if (cmd === 'status') {
		const { ledger, known } = loadLedger();
		const units = [...(await allUnits()).values()];
		const unread = units.filter((u) => !known.has(u.key));
		const flagged = unread.filter((u) => ledger.flagged[u.key]);
		console.log(`${units.length} units, ${unread.length} unread, ${flagged.length} of them flagged (fix the page, or accept)`);
		for (const u of [...flagged, ...unread.filter((u) => !ledger.flagged[u.key])].slice(0, 20)) console.log(`- ${u.page} [${ledger.flagged[u.key] ? `flagged: ${ledger.flagged[u.key].rule}` : u.kind}] ${u.text.slice(0, 100)}`);
	} else if (cmd === 'run') {
		await run(args);
	} else if (cmd === 'accept' && args.length >= 2) {
		const { rubric } = loadLedger();
		saveLedger(rubric, { accepted: { [args[0]]: args.slice(1).join(' ') } });
		console.log(`accepted ${args[0]}`);
	} else {
		console.error('usage: node scripts/prose-review.mjs status | run [--jobs N] [--limit N] | accept <hash> <reason>');
		process.exit(2);
	}
}
