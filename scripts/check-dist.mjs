// Acceptance checks on the built site in dist/. Run with `pnpm check` after `pnpm build`.
// Fails (exit 1) when an agent would get a worse page than a human does.
//
//  1. Pairing: every HTML page has a Markdown twin, an alternate link, a visible
//     link to the twin, and entries in llms.txt and index.json.
//  2. Clean Markdown: no JSX, no MDX imports, no `:::` directives.
//  3. First 5,000 characters: the answer, scope and caveat appear within the first
//     5,000 characters of the Markdown twin and of the text extracted from the HTML.
//  4. Equivalence: headings and code blocks extracted from the HTML match the twin, and so do
//     the headings a readability-style extractor keeps.
//  5. No decoration leak: marks the skin draws with CSS must not appear in the
//     text extracted from the HTML.
//  6. Index coverage: the home page links every index page within its
//     first 5,000 extracted characters, and every contest page is linked from an index page.
//  7. Bundles: each language's llms-full.txt and llms-small.txt carry every page's
//     answer and caveat; a hidden pointer to the Markdown twin survives extraction.
//  8. llms.txt: notes, bundles and other languages within the first 5,000 characters.
//  9. The 404 page links each language's home page and page list.
// 10. robots.txt names the sitemap and carries a Content-Signal line.
// 11. Data files: data/contests.json lists every contest page, each with its own JSON file.
// 12. Prose ledger: every unit of the site's own prose is in reviews/prose-ledger.json.
// 13. Old addresses (data/moved.json): each is no page of its own and sends the reader to a page
//     that exists, in HTML and in its Markdown twin.
// Contest pages: no word that states whether the deadline has passed (DATE_STATE); dates only.
// Header and page text: the header links the first page of each sidebar group (deadlines,
//     subjects, archive) in order; the page notes link the Markdown twin, llms.txt and
//     index.json; no text in <main> is about the site or the page; every footnote links a listed source (scripts/check-page-text.mjs).
// Being found: title, description, canonical, hreflang and sitemap (scripts/check-found.mjs).
//
// Speed (scripts/check-pool.mjs): the checks that parse a page's HTML run in worker threads, and
// their result is kept under a hash of the page's files, its frontmatter and these scripts, so an
// unchanged page is not parsed again. The checks that compare a page with the rest of the site
// (llms.txt, index.json, bundles, the index pages' links) run on every page every time.

import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { SITE, LOCALES, LLMS_NOTES, DATA_PATH, localeOf, htmlPath, mdPath, llmsPath, withBase } from '../src/lib/site.mjs';
import { bundlePath } from '../src/lib/llms.mjs';
import { readPages, readMoved } from '../src/lib/content-index.mjs';
import { checkFound, headFacts } from './check-found.mjs';
import { checkHeaderAndOutputs, checkSelfReference, checkOpening, checkFootnotes } from './check-page-text.mjs';
import { checkProse } from './prose-review.mjs';
import { runPool, servePool, poolTask, PageCache, hash, fileHash, codeHash } from './check-pool.mjs';

const ROOT = fileURLToPath(new URL('../', import.meta.url));
const DIST = fileURLToPath(new URL('../dist/', import.meta.url));
const LIMIT = 5000;

const read = (path) => readFileSync(join(DIST, path), 'utf8');
const normalize = (text) => text.replace(/\s+/g, ' ').trim();
const fileOf = (id) => (htmlPath(id) + 'index.html').slice(1);
const kindOf = (page) => page.data.kind ?? 'page';
/** Words that state whether a deadline has passed (open, closed, closing soon). */
const DATE_STATE = /已截止|尚未截止|未截止|報名中(?!心)|即將截止|仍可報名|已結束|已過期/;

/** Fenced code blocks of a Markdown string, as trimmed strings. */
function codeBlocks(markdown) {
	return [...markdown.matchAll(/^```[^\n]*\n([\s\S]*?)^```/gm)].map((m) => m[1].trim());
}
/** ATX headings of a Markdown string outside code blocks, as `level text`. */
function headings(markdown) {
	const withoutCode = markdown.replace(/^```[^\n]*\n[\s\S]*?^```/gm, '');
	return [...withoutCode.matchAll(/^(#{1,6}) (.+)$/gm)].map((m) => `${m[1].length} ${m[2].trim()}`);
}

// jsdom, Readability and Turndown load only where a page is parsed: a run whose pages are all
// cached does without them.
const require = createRequire(import.meta.url);
let parser;
const loadParser = () => {
	if (!parser) {
		const TurndownService = require('turndown');
		parser = {
			JSDOM: require('jsdom').JSDOM,
			Readability: require('@mozilla/readability').Readability,
			turndown: new TurndownService({ headingStyle: 'atx', codeBlockStyle: 'fenced' }),
		};
	}
	return parser;
};
// A JSDOM window holds its whole document until it is closed and the event loop has turned, so
// each page's windows are closed before the next page (scripts/check-pool.mjs yields).
const openWindows = [];
const jsdom = (html, options) => {
	const dom = new (loadParser().JSDOM)(html, options);
	openWindows.push(dom.window);
	return dom;
};
const closeWindows = () => {
	while (openWindows.length) openWindows.pop().close();
};

/**
 * The checks of one page that parse its HTML. They read the page's HTML and Markdown twin, its
 * frontmatter, the sidebar's sections and, on the home page, the ids of the pages it must link:
 * the cache key covers exactly these. Returns the problems, the <head> facts for check-found
 * and, on an index page, the links in <main>.
 */
function checkPageHtml({ id, data, sections, others }) {
	const out = [];
	const fail = (page, message) => out.push(`${page}: ${message}`);
	const { Readability, turndown } = loadParser();
	const md = read(mdPath(id).slice(1));
	const html = read(fileOf(id));
	const dom = jsdom(html, { url: SITE + htmlPath(id) });
	const doc = dom.window.document;
	const head = headFacts(doc.head);

	// 1. Pairing
	const alternate = doc.querySelector('link[rel="alternate"][type="text/markdown"]');
	if (alternate?.getAttribute('href') !== SITE + mdPath(id)) fail(id, 'missing or wrong <link rel="alternate" type="text/markdown">');
	if (!doc.querySelector(`main a[href="${withBase(mdPath(id))}"]`)) fail(id, 'no visible link to the Markdown twin inside <main>');
	if (!doc.querySelector('script[type="application/ld+json"]')) fail(id, 'missing JSON-LD');

	// 7. The pointer for agents
	const note = doc.querySelector('main .agent-note');
	if (!note?.textContent.includes(SITE + mdPath(id)) || !note.textContent.includes(SITE + llmsPath(localeOf(id)))) fail(id, 'missing hidden pointer to the Markdown twin and the page list');
	if (note && (note.hasAttribute('hidden') || note.getAttribute('aria-hidden') === 'true' || note.getAttribute('style'))) {
		fail(id, 'the pointer for agents must be hidden by CSS class only, or extractors drop it');
	}

	// A contest page gives dates and never the state a date decides; the Markdown twin is
	// checked in the main thread, the text of <main> as parsed here, before anything is removed.
	if (kindOf({ data }) === 'contest') {
		const state = (doc.querySelector('main')?.textContent ?? '').match(DATE_STATE);
		if (state) fail(id, `contest page states a date-decided state "${state[0]}" (HTML); give the date only`);
	}

	// 3. First 5,000 characters of the HTML.
	const required = [
		['answer', data.description],
		['scope', data.appliesTo],
		['caveat', data.caveat],
	];
	// Readability changes the document it reads: it reads a copy made before anything is removed.
	const pristine = doc.cloneNode(true);
	// Worst case for HTML: a fetch tool that keeps the whole body, navigation included.
	for (const el of doc.querySelectorAll('script, style, template, svg')) el.remove();
	const bodyHead = normalize(doc.body.textContent).slice(0, LIMIT);
	for (const [name, text] of required) {
		if (!bodyHead.includes(normalize(String(text)))) fail(id, `${name} not within the first ${LIMIT} characters of the full HTML text`);
	}

	// 4. Equivalence, on the article that a readability-style extractor keeps.
	const article = new Readability(pristine).parse();
	const mainEl = doc.querySelector('main');
	const extracted = turndown.turndown(mainEl.innerHTML);
	const mdBody = md.slice(md.indexOf('\n---\n') + 5);
	const wantHeadings = headings(mdBody).map((h) => normalize(h.replace(/`/g, '')));
	const gotHeadings = headings(extracted)
		.filter((h) => !h.startsWith('1 '))
		.map((h) => normalize(h.replace(/\\/g, '').replace(/`/g, '')));
	if (JSON.stringify(wantHeadings) !== JSON.stringify(gotHeadings)) {
		fail(id, `headings differ between HTML and Markdown twin\n    md:   ${wantHeadings.join(' | ')}\n    html: ${gotHeadings.join(' | ')}`);
	}
	// The same headings on the article a readability-style extractor keeps: a heading it
	// drops leaves the rows below it under the previous heading (Starlight's anchor label as
	// link text did this to short headings; src/lib/anchor-label.mjs moves it to aria-label).
	const keptHeadings = article ? headings(turndown.turndown(article.content))
		.filter((h) => !h.startsWith('1 '))
		.map((h) => normalize(h.replace(/\\/g, '').replace(/`/g, ''))) : [];
	if (JSON.stringify(wantHeadings) !== JSON.stringify(keptHeadings)) {
		fail(id, `a readability-style extractor drops headings\n    md:   ${wantHeadings.join(' | ')}\n    kept: ${keptHeadings.join(' | ')}`);
	}
	const wantCode = codeBlocks(mdBody).map(normalize);
	const gotCode = [...mainEl.querySelectorAll('pre')].map((pre) => {
		const lines = [...pre.querySelectorAll('.ec-line')];
		const text = lines.length ? lines.map((l) => l.textContent).join('\n') : pre.textContent;
		return normalize(text);
	});
	if (JSON.stringify(wantCode) !== JSON.stringify(gotCode)) {
		fail(id, `code blocks differ between HTML (${gotCode.length}) and Markdown twin (${wantCode.length})`);
		for (let i = 0; i < Math.max(wantCode.length, gotCode.length); i++) {
			if (wantCode[i] !== gotCode[i]) {
				out.push(`    block ${i + 1}\n      md:   ${wantCode[i]}\n      html: ${gotCode[i]}`);
				break;
			}
		}
	}
	if (!article || !normalize(article.textContent).includes(normalize(String(data.description)))) {
		fail(id, 'a readability-style extractor does not keep the answer');
	}
	if (article && !article.textContent.includes(SITE + mdPath(id))) {
		fail(id, 'a readability-style extractor does not keep the pointer to the Markdown twin');
	}

	// 6. The home page links every index page within the first 5,000
	// characters an extractor returns. Contest pages are too many for that: each must be
	// linked from at least one index page instead (checked in the main thread).
	if (id === 'index') {
		const head = turndown.turndown(article?.content ?? '').slice(0, LIMIT);
		for (const other of others) {
			if (!head.includes(htmlPath(other))) fail(id, `link to ${htmlPath(other)} is not within the first ${LIMIT} extracted characters of the home page`);
		}
	}
	const links = kindOf({ data }) === 'index' ? [...mainEl.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')) : [];

	// Header, page notes and page text (scripts/check-page-text.mjs): the header links the
	// sections in the sidebar's order, the page notes link the twin, llms.txt and index.json,
	// and no text in <main> is about the site or the page.
	checkHeaderAndOutputs(doc, id, fail, {
		sections: sections.map((s) => withBase(htmlPath(s))),
		outputs: [withBase(mdPath(id)), withBase(llmsPath(localeOf(id))), withBase('/index.json')],
	});
	checkSelfReference(doc, id, fail);
	checkOpening(doc, id, fail);
	checkFootnotes(doc, id, fail, (data.sources || []).map((s) => s.url.replace(/\/$/, '')));

	// 5. No decoration leak into extracted text.
	const visible = normalize(doc.body.textContent);
	for (const [name, pattern] of [
		['footnote back-link glyph', /↩/],
		// Add a pattern here for every piece of text the skin draws with CSS `content`.
		['heading mark', /(^|\s)#{1,3} \S/],
		['list or table marker drawn by the skin', /[◆▶■█▮]\s/],
	]) {
		if (pattern.test(visible)) fail(id, `decoration leaked into page text: ${name}`);
	}
	// The skin draws a prompt before the page title and a two-digit counter before each
	// section heading. Neither may be typed into a heading.
	for (const h of doc.querySelectorAll('main h1, main h2, main h3')) {
		if (/^(>|\$|\d\d\s)/.test(h.textContent.trim())) fail(id, `decoration typed into a heading: ${h.textContent.trim().slice(0, 40)}`);
	}

	closeWindows();
	return { failures: out, head, links };
}

// 9. A wrong URL is not a dead end: the 404 page links each language's home and page list.
function checkNotFound() {
	const out = [];
	const notFound = jsdom(read('404.html')).window.document;
	for (const locale of LOCALES) {
		for (const href of [locale.dir ? `/${locale.dir}/` : '/', llmsPath(locale)].map(withBase)) {
			if (!notFound.querySelector(`main a[href="${href}"]`)) out.push(`404.html: no link to ${href}`);
		}
	}
	closeWindows();
	return { failures: out };
}

// 13. The HTML at an old address sends the reader to the page's address now.
function checkMoved({ id, to }) {
	const out = [];
	const where = `/${id}/`;
	const toUrl = SITE + htmlPath(to);
	const twin = SITE + mdPath(to);
	const doc = jsdom(read(fileOf(id))).window.document;
	if (doc.querySelector('link[rel="canonical"]')?.getAttribute('href') !== toUrl) out.push(`${where}: canonical is not the new address`);
	if (doc.querySelector('meta[http-equiv="refresh"]')?.getAttribute('content') !== `0; url=${toUrl}`) out.push(`${where}: does not send a browser to the new address`);
	if (!doc.querySelector(`body a[href="${toUrl}"]`) || !doc.querySelector(`body a[href="${twin}"]`)) out.push(`${where}: no link to the new address and its twin`);
	closeWindows();
	return { failures: out };
}

const TASKS = { page: checkPageHtml, notFound: checkNotFound, moved: checkMoved };

if (poolTask('check-dist')) {
	await servePool((item) => TASKS[item.task](item));
} else {
	await main();
}

async function main() {
	const failures = [];
	const fail = (page, message) => failures.push(`${page}: ${message}`);

	if (!existsSync(DIST)) {
		console.error('dist/ not found. Run `pnpm build` first.');
		process.exit(1);
	}

	const cache = new PageCache(ROOT, 'check-dist');
	const code = codeHash(ROOT);
	const pages = readPages({ cache, key: (text) => hash(code, text) });

	// The prose ledger reads every page in threads of its own; it runs alongside the checks below.
	const prose = [];
	const proseDone = checkProse((page, message) => prose.push(`${page}: ${message}`), DIST).catch((error) => error);

	// The top-level sidebar groups, in order, by the id of their first page (astro.config.mjs).
	// Each group is an autogenerated directory, sorted as Starlight sorts it; the daily run
	// moves months into the archive, so the first page is looked up, not written here.
	const collator = new Intl.Collator('zh-TW', { numeric: true });
	const SECTIONS = ['deadlines', 'subjects', 'archive'].map(
		(dir) => pages.map((p) => p.id).filter((id) => id.startsWith(`${dir}/`)).sort(collator.compare)[0],
	).filter(Boolean);
	/** Each language's llms.txt, by locale. */
	const llmsTxt = new Map(LOCALES.map((l) => [l, read(llmsPath(l).slice(1))]));
	const indexJson = JSON.parse(read('index.json'));
	const listedTwins = new Set(indexJson.pages.map((p) => p.markdown));
	/**
	 * Whether a bundle, whitespace collapsed, holds a text (whitespace collapsed). The bundle is read
	 * once. A text found in the bundle as written is found in it collapsed too, since the text has
	 * no runs of whitespace and neither starts nor ends with any; the bundle is collapsed only for a
	 * text it does not hold as written. Each search starts where the last one matched, as the
	 * bundle lists the pages in about the order they are checked; then it searches from the start.
	 */
	const bundles = new Map();
	const inBundle = (locale, set, text) => {
		const path = bundlePath(locale, set);
		if (!bundles.has(path)) bundles.set(path, { raw: read(path.slice(1)), collapsed: null, at: 0 });
		const b = bundles.get(path);
		let i = b.raw.indexOf(text, b.at);
		if (i < 0) i = b.raw.indexOf(text);
		if (i >= 0) {
			b.at = i;
			return true;
		}
		b.collapsed ??= normalize(b.raw);
		return b.collapsed.includes(text);
	};

	// Every HTML file in dist must belong to a known page (or be the 404 page).
	function htmlFiles(dir) {
		return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
			e.isDirectory()
				? e.name.startsWith('_') || e.name === 'pagefind'
					? []
					: htmlFiles(join(dir, e.name))
				: e.name.endsWith('.html')
					? [relative(DIST, join(dir, e.name)).replace(/\\/g, '/')]
					: []
		);
	}
	const moved = readMoved();
	const expectedHtml = new Set([...pages, ...moved].map((p) => fileOf(p.id)));
	for (const file of htmlFiles(DIST)) {
		if (file !== '404.html' && !expectedHtml.has(file)) fail(file, 'HTML page without a content entry');
	}

	// Per page: the checks against the rest of the site here, every time; the checks that parse
	// the page's HTML in the threads, unless the cache holds their result.
	/** Page id -> problems found here; the threads' problems follow each page's. */
	const own = new Map();
	/** Work for the threads: each item with the key of its cached result. */
	const work = [];
	/** The pages the home page must link: every page but itself and the contest pages. */
	const homeLinks = pages.filter((p) => p.id !== 'index' && kindOf(p) !== 'contest').map((p) => p.id);
	for (const { id, data } of pages) {
		const mdFile = mdPath(id).slice(1);
		const htmlFile = fileOf(id);
		if (!existsSync(join(DIST, htmlFile))) {
			fail(id, `missing HTML page ${htmlFile}`);
			continue;
		}
		if (!existsSync(join(DIST, mdFile))) {
			fail(id, `missing Markdown twin ${mdFile}`);
			continue;
		}
		const out = [];
		own.set(id, out);
		const failHere = (page, message) => out.push(`${page}: ${message}`);
		const md = read(mdFile);

		// 1. Pairing
		if (!llmsTxt.get(localeOf(id)).includes(SITE + mdPath(id))) failHere(id, `Markdown twin not listed in ${llmsPath(localeOf(id))}`);
		if (!listedTwins.has(SITE + mdPath(id))) failHere(id, 'page not listed in index.json');

		// 7. Bundles
		for (const set of ['full', 'small']) {
			for (const text of [data.description, data.caveat]) {
				if (!inBundle(localeOf(id), set, normalize(String(text)))) failHere(id, `answer or caveat missing from ${bundlePath(localeOf(id), set)}`);
			}
		}

		// 2. Clean Markdown
		const mdProse = md.replace(/^```[^\n]*\n[\s\S]*?^```/gm, '').replace(/`[^`\n]*`/g, '');
		if (/<[A-Z][A-Za-z]*[\s/>]/.test(mdProse)) failHere(id, 'JSX component tag in Markdown twin');
		if (/^import\s.+from\s/m.test(mdProse)) failHere(id, 'MDX import in Markdown twin');
		if (/^:::/m.test(mdProse)) failHere(id, '`:::` directive in Markdown twin');

		// A built page does not change when a deadline passes, so a contest page gives dates and never the
		// state a date decides (../AGENTS.md, Research and provenance). The caveat's "報名已於 <date> 截止"
		// names the date; the words below state the state and are refused anywhere on the page
		// (the HTML in checkPageHtml).
		if (kindOf({ data }) === 'contest') {
			const state = md.match(DATE_STATE);
			if (state) failHere(id, `contest page states a date-decided state "${state[0]}" (Markdown twin); give the date only`);
		}

		// The answer under the title is one short sentence.
		const maxAnswer = 70;
		if (String(data.description).length > maxAnswer) failHere(id, `description is ${String(data.description).length} characters; the limit is ${maxAnswer}`);

		// 3. First 5,000 characters of the Markdown twin.
		const mdHead = normalize(md.slice(0, LIMIT));
		for (const [name, text] of [
			['answer', data.description],
			['scope', data.appliesTo],
			['caveat', data.caveat],
		]) {
			if (!mdHead.includes(normalize(String(text)))) failHere(id, `${name} not within the first ${LIMIT} characters of the Markdown twin`);
		}

		const others = id === 'index' ? homeLinks : [];
		work.push({
			item: { task: 'page', id, data, sections: SECTIONS, others },
			key: hash(code, 'page', id, data, fileHash(join(DIST, htmlFile)), md, SECTIONS, others),
		});
	}
	work.push({ item: { task: 'notFound' }, key: hash(code, 'notFound', readFileSync(join(DIST, '404.html'))) });

	// 13. Old addresses of pages that now live elsewhere: what needs the list of pages here, the
	// HTML at the old address in the threads.
	const pageIds = new Set(pages.map((p) => p.id));
	/** Problems with old addresses found here, reported after the threads' ones. */
	const movedHere = [];
	for (const { id, to } of moved) {
		const where = `/${id}/`;
		const toUrl = SITE + htmlPath(to);
		if (pageIds.has(id)) movedHere.push(`${where}: is in data/moved.json and is a page as well`);
		if (!pageIds.has(to)) movedHere.push(`${where}: sends the reader to ${htmlPath(to)}, which is not a page`);
		const file = fileOf(id);
		if (!existsSync(join(DIST, file)) || !existsSync(join(DIST, mdPath(id).slice(1)))) {
			movedHere.push(`${where}: old address has no page or no Markdown twin`);
			continue;
		}
		work.push({ item: { task: 'moved', id, to }, key: hash(code, 'moved', id, to, readFileSync(join(DIST, file))) });
		if (!read(mdPath(id).slice(1)).includes(`<${toUrl}>`)) movedHere.push(`${mdPath(id)}: does not name the new address`);
	}

	const todo = work.filter((w) => !cache.has(w.key));
	const results = await runPool(new URL(import.meta.url), 'check-dist', todo.map((w) => w.item));
	todo.forEach((w, n) => cache.set(w.key, results[n]));
	const fresh = new Map(todo.map((w, n) => [w, results[n]]));
	const resultOf = (w) => (fresh.has(w) ? fresh.get(w) : cache.get(w.key));
	const heads = new Map();
	/** Contest page paths linked from the index pages. */
	const linkedContests = new Set();
	for (const w of work) {
		const result = resultOf(w);
		if (w.item.task === 'page') {
			failures.push(...own.get(w.item.id), ...result.failures);
			heads.set(w.item.id, result.head);
			for (const href of result.links) linkedContests.add(href);
		} else failures.push(...result.failures);
	}
	failures.push(...movedHere);

	for (const page of pages) {
		if (kindOf(page) === 'contest' && !linkedContests.has(withBase(htmlPath(page.id)))) fail(page.id, 'contest page is not linked from any index page');
	}

	// 8. llms.txt: what an agent must know before it answers, the bundles and the other
	// languages all come within the first 5,000 characters, ahead of the page list.
	for (const locale of LOCALES) {
		const name = llmsPath(locale);
		const head = llmsTxt.get(locale).slice(0, LIMIT);
		for (const note of LLMS_NOTES[locale.lang].notes) {
			if (!head.includes(note)) fail(name, `a note is not within the first ${LIMIT} characters`);
		}
		const links = [
			...['full', 'small'].map((set) => bundlePath(locale, set)),
			'/index.json',
			DATA_PATH,
		];
		for (const link of links) {
			if (!head.includes(`${SITE}${link}`)) fail(name, `link to ${link} is not within the first ${LIMIT} characters`);
		}
		const listed = pages.filter((p) => localeOf(p.id) === locale);
		const beyond = listed.filter((p) => !head.includes(SITE + mdPath(p.id))).length;
		if (beyond) console.warn(`note: ${name} lists ${beyond} of ${listed.length} pages beyond its first ${LIMIT} characters`);
	}

	// 10. robots.txt names the sitemap and states how the content may be used.
	const robots = existsSync(join(DIST, 'robots.txt')) ? read('robots.txt') : '';
	if (!robots.includes(`Sitemap: ${SITE}/sitemap-index.xml`)) fail('robots.txt', 'missing or without the sitemap');
	if (!/^Content-Signal: /m.test(robots)) fail('robots.txt', 'no Content-Signal line');

	// 11. Data files.
	const dataFile = DATA_PATH.slice(1);
	if (!existsSync(join(DIST, dataFile))) fail(dataFile, 'missing');
	else {
		const data = JSON.parse(read(dataFile));
		const listed = new Set(data.contests.map((c) => c.id));
		for (const page of pages) {
			if (kindOf(page) !== 'contest') continue;
			const cid = page.id.replace(/^contests\//, '');
			if (!listed.has(cid)) fail(page.id, `not listed in ${DATA_PATH}`);
			if (!existsSync(join(DIST, 'data/contests', `${cid}.json`))) fail(page.id, 'no JSON file of its own under /data/contests/');
		}
		if (data.count !== data.contests.length) fail(dataFile, 'count does not match the number of contests');
	}

	// Two editions of one contest may carry the same summary; their titles differ, because
	// pipeline/build_pages.py adds the edition to a name that two pages share.

	checkFound(DIST, pages, fail, { mayShareDescription: (page) => kindOf(page) === 'contest', heads });

	// 12. Prose ledger: every unit of the site's own prose has been read against
	//     scripts/prose-rubric.md and is recorded in reviews/prose-ledger.json (scripts/prose-review.mjs).
	const proseError = await proseDone;
	if (proseError) throw proseError;
	failures.push(...prose);

	cache.save();
	console.log(`note: ${work.length - todo.length} of ${work.length} page checks came from the cache (node_modules/.cache/check-dist/; CHECK_CACHE=0 runs them all)`);

	if (failures.length) {
		console.error(`FAIL: ${failures.filter((f) => !f.startsWith('    ')).length} problem(s) in ${pages.length} pages\n`);
		for (const f of failures) console.error('- ' + f);
		process.exit(1);
	}
	console.log(`PASS: ${pages.length} pages, each with a Markdown twin; all checks passed.`);
}
