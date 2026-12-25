// Options for @astrojs/sitemap. Starlight adds that integration itself when the config
// has none; astro.config.mjs adds it with these options, so that every page in the
// sitemap carries `lastmod`.

import { SITE, htmlPath, isoDate } from './site.mjs';
import { readPages, readMoved } from './content-index.mjs';

export function sitemapOptions() {
	/** `lastmod` of each page by its full URL: the day its facts were last verified. */
	const lastmod = new Map(
		readPages()
			.filter(({ data }) => data.lastVerified)
			.map(({ id, data }) => [SITE + htmlPath(id), isoDate(data.lastVerified)])
	);
	/** Old addresses that send the reader on (src/pages/[folder]/[old].astro) are not pages to index. */
	const moved = new Set(readMoved().map(({ id }) => SITE + htmlPath(id)));
	return {
		filter: (url) => !moved.has(url),
		serialize: (item) => ({ ...item, lastmod: lastmod.get(item.url) }),
	};
}
