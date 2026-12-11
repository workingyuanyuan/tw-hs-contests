// Astro integration: Starlight's heading anchor link carries its label as visually hidden
// text ("Section titled …"). Readability counts that text as link text, so a short
// heading's wrapper looks like a block of links and is dropped with its heading, and the
// rows below it read as the previous section's. After the build this moves the label to
// the link's aria-label, so screen readers still hear it, and puts the heading's text in a
// span: Readability drops a block whose text is in no span, paragraph or cell. It also
// drops a heading whose id has a word such as "promo" ("stats-by-promotion"), "related",
// "community" or "extra" ("extract-…"); the class `heading-content` keeps it, as "content"
// both counts for the article and exempts an element from the list of unlikely ones.
// A heading whose id has "author" ("authority-level") passes for the page's byline and is
// dropped as well, unless the page names its author: each page gets a meta author, the site
// name from its own og:site_name, so Readability stops looking for a byline in the text.
// Starlight's own Markdown plugin adds the link after the site's plugins run, so this
// works on the built HTML. scripts/check-dist.mjs fails a page whose extracted headings
// differ from its Markdown twin.

import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HEADING = /(<div class="sl-heading-wrapper level-h\d"><h(\d)) (id="[^"]*">)(.*?)(<\/h\2>)/g;
const SITE_NAME = /<meta property="og:site_name" content="([^"]*)"\/?>/;
const LINK = /<a class="sl-anchor-link" href="([^"]*)">(<span aria-hidden="true" class="sl-anchor-icon">.*?<\/span>)<span class="sr-only" data-pagefind-ignore>([^<]*)<\/span><\/a>/g;

function* htmlFiles(dir) {
	for (const e of readdirSync(dir, { withFileTypes: true })) {
		const p = join(dir, e.name);
		if (e.isDirectory()) yield* htmlFiles(p);
		else if (e.name.endsWith('.html')) yield p;
	}
}

export function anchorLabel() {
	return {
		name: 'anchor-label',
		hooks: {
			'astro:build:done': ({ dir }) => {
				for (const file of htmlFiles(fileURLToPath(dir))) {
					const html = readFileSync(file, 'utf8');
					const out = html.replace(HEADING, (_, open, _n, id, inner, close) => `${open} class="heading-content" ${id}<span>${inner}</span>${close}`).replace(LINK, (_, href, icon, label) => `<a class="sl-anchor-link" href="${href}" aria-label="${label.replace(/"/g, '&quot;')}">${icon}</a>`);
					const site = SITE_NAME.exec(out);
					const authored = site && !/<meta name="author"/.test(out) ? out.replace(site[0], () => `${site[0]}<meta name="author" content="${site[1]}"/>`) : out;
					if (authored !== html) writeFileSync(file, authored);
				}
			},
		},
	};
}
