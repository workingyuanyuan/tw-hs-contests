import type { APIRoute, GetStaticPaths } from 'astro';
import { readMoved } from '../../lib/content-index.mjs';
import { SITE, htmlPath, mdPath } from '../../lib/site.mjs';

export const prerender = true;

/** The Markdown twin of an old address (`/contests/x.md`) names where the page is now. */
export const getStaticPaths: GetStaticPaths = () =>
	readMoved().map((page) => ({
		params: { folder: page.id.split('/')[0], old: page.id.split('/')[1] },
		props: { text: `本頁已搬到 <${SITE + htmlPath(page.to)}>\n\nMarkdown：<${SITE + mdPath(page.to)}>\n` },
	}));

export const GET: APIRoute = ({ props }) =>
	new Response(props.text, { headers: { 'Content-Type': 'text/markdown; charset=utf-8' } });
