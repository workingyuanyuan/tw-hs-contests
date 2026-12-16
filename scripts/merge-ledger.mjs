// The git merge driver of reviews/prose-ledger.json, shared by every site: copy it unchanged.
// .gitattributes names it (`merge=prose-ledger`; `reviews/work-log.md` takes git's own `union`).
// git runs it only where the clone's config defines the driver, once per clone; this form runs
// main's copy, so a branch that predates the driver or changed it merges with main's:
//
//   git config merge.prose-ledger.driver 'src=$(git show origin/main:scripts/merge-ledger.mjs) && printf "%s\n" "$src" | node --input-type=module - %O %A %B'
//
// Without that config, or on GitHub, the ledger merges as text, as before. git reads
// .gitattributes from the checked-out branch: on a branch older than the file, add
// `-c core.attributesFile=<a copy of main's .gitattributes>` to the merge.
//
// The ledger is a set of hashes (scripts/prose-review.mjs): two branches that each read units
// insert lines next to each other in one sorted list, and a text merge stops there. This driver
// merges the three versions as sets: an entry one side added is kept, an entry one side removed is
// dropped. It writes the result as prose-review.mjs saves the ledger. It decides nothing that
// needs a judgment: where the rubrics differ, an `accepted` or `flagged` entry was changed on both
// sides, or a version is not a ledger, it leaves git's text merge with conflict markers (exit 1).
// An `accepted` entry a branch added stays in the result, where the diff with main shows it.
//
//   node scripts/merge-ledger.mjs <base> <ours> <theirs>   the driver (%O %A %B); writes <ours>
//   node scripts/merge-ledger.mjs --self-test              merges in throwaway repositories

import { readFileSync, writeFileSync, mkdtempSync, rmSync, mkdirSync, appendFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const EMPTY = { read: [], accepted: {}, flagged: {} };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

function load(file, side) {
	const text = readFileSync(file, 'utf8');
	if (!text.trim()) return EMPTY;
	let ledger;
	try {
		ledger = JSON.parse(text);
	} catch (e) {
		throw new Error(`${side}: not JSON (${e.message})`);
	}
	const isMap = (v) => v === undefined || (v && typeof v === 'object' && !Array.isArray(v));
	if (!isMap(ledger) || !Array.isArray(ledger.read ?? []) || !isMap(ledger.accepted) || !isMap(ledger.flagged)) throw new Error(`${side}: not a prose ledger`);
	return { rubric: ledger.rubric, read: ledger.read ?? [], accepted: ledger.accepted ?? {}, flagged: ledger.flagged ?? {} };
}

/** Three-way merge of a set: kept where both sides kept it, added where either side added it. */
function mergeSet(o, a, b) {
	const [O, A, B] = [new Set(o), new Set(a), new Set(b)];
	return [...new Set([...a, ...b])].filter((k) => !O.has(k) || (A.has(k) && B.has(k))).sort();
}

/** Three-way merge of a map: a key changed on one side takes that side's value. */
function mergeMap(o, a, b, name, conflicts) {
	const out = {};
	for (const k of new Set([...Object.keys(o), ...Object.keys(a), ...Object.keys(b)])) {
		const [vo, va, vb] = [o[k], a[k], b[k]];
		if (!same(va, vb) && !same(va, vo) && !same(vb, vo)) conflicts.push(`${name} ${k} changed on both sides`);
		const v = same(va, vo) ? vb : va;
		if (v !== undefined) out[k] = v;
	}
	return out;
}

/** The merged ledger's text, or a list of conflicts. */
export function mergeLedgers(o, a, b) {
	const conflicts = [];
	if (a.rubric !== b.rubric) conflicts.push(`the rubrics differ (${a.rubric}, ${b.rubric}): units read under one do not count under the other`);
	// A base under another rubric shares no entry with the sides: each side's entries are additions.
	const base = o.rubric === a.rubric ? o : EMPTY;
	const read = mergeSet(base.read, a.read, b.read);
	const accepted = mergeMap(base.accepted, a.accepted, b.accepted, 'accepted', conflicts);
	const flaggedAll = mergeMap(base.flagged, a.flagged, b.flagged, 'flagged', conflicts);
	if (conflicts.length) return { conflicts };
	// As prose-review.mjs saves it: a unit read or accepted is no longer flagged.
	const passed = new Set([...read, ...Object.keys(accepted)]);
	const flagged = Object.fromEntries(Object.entries(flaggedAll).filter(([k]) => !passed.has(k)).sort());
	const body = { rubric: a.rubric, read, accepted: Object.fromEntries(Object.entries(accepted).sort()) };
	if (Object.keys(flagged).length) body.flagged = flagged;
	return { text: JSON.stringify(body, null, '\t') + '\n' };
}

function driver([base, ours, theirs]) {
	let result;
	try {
		result = mergeLedgers(load(base, 'base'), load(ours, 'ours'), load(theirs, 'theirs'));
	} catch (e) {
		result = { conflicts: [e.message] };
	}
	if (result.text) {
		writeFileSync(ours, result.text);
		return 0;
	}
	for (const c of result.conflicts) console.error(`prose ledger: ${c}`);
	// The conflict as a text merge shows it: git's own markers in <ours>.
	spawnSync('git', ['merge-file', '-L', 'ours', '-L', 'base', '-L', 'theirs', ours, base, theirs], { stdio: 'ignore' });
	return 1;
}

function selfTest() {
	const dir = mkdtempSync(join(tmpdir(), 'merge-ledger-'));
	const self = fileURLToPath(import.meta.url);
	const attrs = join(dir, 'attributes');
	writeFileSync(attrs, 'reviews/prose-ledger.json merge=prose-ledger\nreviews/work-log.md merge=union\n');
	const LEDGER = 'reviews/prose-ledger.json';
	const LOG = 'reviews/work-log.md';
	let failed = 0;
	const git = (repo, args, driverOn = true) => {
		const cfg = ['-c', 'core.hooksPath=/dev/null', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', `core.attributesFile=${attrs}`];
		if (driverOn) cfg.push('-c', `merge.prose-ledger.driver=node "${self}" %O %A %B`);
		const r = spawnSync('git', [...cfg, '-C', repo, ...args], { encoding: 'utf8' });
		return { code: r.status, out: (r.stdout || '') + (r.stderr || '') };
	};
	const ledger = (rubric, read, accepted = {}, flagged) =>
		JSON.stringify({ rubric, read: [...read].sort(), accepted, ...(flagged ? { flagged } : {}) }, null, '\t') + '\n';
	const commit = (repo, files, msg) => {
		for (const [f, text] of Object.entries(files)) {
			if (f === LOG) appendFileSync(join(repo, f), text);
			else writeFileSync(join(repo, f), text);
		}
		git(repo, ['add', ...Object.keys(files)]);
		git(repo, ['commit', '-q', '-m', msg]);
	};
	// One case: base, then main and branch each commit their files; main is merged into branch.
	const scenario = (name, base, onMain, onBranch, expect, driverOn = true) => {
		const repo = join(dir, name.replace(/\W+/g, '-'));
		mkdirSync(join(repo, 'reviews'), { recursive: true });
		git(repo, ['init', '-q', '-b', 'main']);
		writeFileSync(join(repo, LOG), '# Work log\n\n## 2026-12-01\n\nFirst entry.\n');
		commit(repo, { [LEDGER]: base }, 'base');
		git(repo, ['branch', 'branch']);
		commit(repo, onMain, 'main');
		git(repo, ['checkout', '-q', 'branch']);
		commit(repo, onBranch, 'branch');
		const r = git(repo, ['merge', '-q', '--no-edit', 'main'], driverOn);
		const read = (f) => readFileSync(join(repo, f), 'utf8');
		const problem = expect({ code: r.code, ledger: read(LEDGER), log: read(LOG), diff: git(repo, ['diff', 'main', 'HEAD', '--', LEDGER]).out });
		console.log(`${problem ? 'FAIL' : 'ok  '} ${name}${problem ? `: ${problem}\n${r.out}` : ''}`);
		if (problem) failed++;
	};
	const base = ledger('r1', ['10', '30', '50', '70']);
	const both = {
		main: { [LEDGER]: ledger('r1', ['10', '20', '30', '50', '70', '90']), [LOG]: '\n## 2026-12-02 (main)\n\nA unit read on main.\n' },
		branch: { [LEDGER]: ledger('r1', ['10', '25', '30', '50', '70', '80']), [LOG]: '\n## 2026-12-02 (branch)\n\nA unit read on the branch.\n' },
	};
	scenario('adjacent additions on both sides merge as a union', base, both.main, both.branch, ({ code, ledger: l, log }) => {
		if (code !== 0) return `exit ${code}`;
		if (l !== ledger('r1', ['10', '20', '25', '30', '50', '70', '80', '90'])) return `ledger ${l}`;
		if (!log.includes('read on main') || !log.includes('read on the branch') || log.includes('<<<<<<<')) return `work log ${log}`;
	});
	scenario('without the driver the ledger still conflicts as text', base, both.main, both.branch, ({ code, ledger: l }) => (code === 0 || !l.includes('<<<<<<<') ? `exit ${code}` : undefined), false);
	scenario('an accepted entry from the branch is kept and shows in the diff with main', base, both.main,
		{ [LEDGER]: ledger('r1', ['10', '25', '30', '50', '70'], { ab: 'reader wrong' }) },
		({ code, ledger: l, diff }) => (code !== 0 ? `exit ${code}` : !JSON.parse(l).accepted.ab ? 'accepted entry lost' : !/^\+.*"ab": "reader wrong"/m.test(diff) ? 'accepted entry missing from the diff' : undefined));
	scenario('different rubrics conflict', base, both.main, { [LEDGER]: ledger('r2', ['25']) },
		({ code, ledger: l }) => (code === 0 ? 'merged silently' : !l.includes('<<<<<<<') ? 'no conflict markers' : undefined));
	scenario('one accepted entry changed on both sides conflicts', base,
		{ [LEDGER]: ledger('r1', ['10', '30', '50', '70'], { ab: 'one reason' }) },
		{ [LEDGER]: ledger('r1', ['10', '30', '50', '70'], { ab: 'another reason' }) },
		({ code }) => (code === 0 ? 'merged silently' : undefined));
	scenario('a removal on one side and a flag read on the other are kept', ledger('r1', ['10', '30', '50'], {}, { ff: { rule: 'x', why: 'y' } }),
		{ [LEDGER]: ledger('r1', ['10', '50', 'ff']) },
		{ [LEDGER]: ledger('r1', ['10', '30', '50', '60'], {}, { ff: { rule: 'x', why: 'y' }, gg: { rule: 'x', why: 'z' } }) },
		({ code, ledger: l }) => (code !== 0 ? `exit ${code}` : l !== ledger('r1', ['10', '50', '60', 'ff'], {}, { gg: { rule: 'x', why: 'z' } }) ? `ledger ${l}` : undefined));
	scenario('a version that is not a ledger conflicts', base, both.main, { [LEDGER]: '{"rubric": "r1", "read": [\n' }, ({ code }) => (code === 0 ? 'merged silently' : undefined));
	rmSync(dir, { recursive: true, force: true });
	console.log(failed ? `${failed} failed` : 'all passed');
	return failed ? 1 : 0;
}

if (process.argv[2] === '--self-test') process.exit(selfTest());
const args = process.argv.slice(2);
if (args.length !== 3) {
	console.error('usage: node scripts/merge-ledger.mjs <base> <ours> <theirs> | --self-test');
	process.exit(2);
}
process.exit(driver(args));
