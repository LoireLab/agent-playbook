#!/usr/bin/env node
// Review deck: turn review reports into a deck of one-at-a-time choices, and pack a deck into a standalone page.
//   node deck.mjs from-md --title "..." --out deck.json [--tag name=ID,ID] report.md[:prefix] ...
//   node deck.mjs check deck.json            one phrase = one item; exits 1 on duplicates
//   node deck.mjs build deck.json [out.html] [--rules rules.json]
// Deck: { id, title, rules: [{ id, title, text, status: "approved"|"proposed", match: ["word", "/regex/i"], examples[] }],
//         items: [{ id, source, group, tags[], rules[], where, current, problem, note, images[], options: [{ label, text }] }] }
// A collapsed item adds members: [{ id, where, old, options[], also[] }]: the same question asked of many strings;
// members[k].options line up with the item's options, and the owner can untick single members.
// images[] (and "Frame: path.png" lines in a note) are paths relative to deck.json; build packs them into the page.
// A rule shows on every item that names it in rules[] or whose current/option text hits one of its match patterns.
import { readFileSync, writeFileSync, realpathSync } from 'node:fs';
import { basename, dirname, join, relative, isAbsolute } from 'node:path';
import { fileURLToPath } from 'node:url';

const [cmd, ...args] = process.argv.slice(2);
const USAGE = 'usage: deck.mjs from-md --title T --out deck.json [--tag name=ID,ID] report.md[:prefix] ... | check deck.json | build deck.json [out.html] [--rules rules.json] | plan deck.json decisions.json';
const slug = s => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '');
const clean = s => s.replace(/`/g, '').trim();

// Split a table row on "|", but not inside {a|b} markup or `code`.
function cells(line) {
	const out = []; let depth = 0, tick = false, cell = '';
	for (const ch of line.trim().replace(/^\|/, '').replace(/\|$/, '')) {
		if (ch === '`') tick = !tick;
		else if (ch === '{') depth++;
		else if (ch === '}') depth = Math.max(0, depth - 1);
		if (ch === '|' && !depth && !tick) { out.push(cell.trim()); cell = ''; } else cell += ch;
	}
	out.push(cell.trim());
	return out;
}
const ROLE = [[/^#$|^id$|^код$/i, 'id'], [/location|where|file|где|файл/i, 'where'], [/current|variant|before|сейчас|было/i, 'current'],
	[/categor|tag|type|метка|категори/i, 'tags'], [/why|problem|reason|почему|проблем/i, 'problem'], [/suggest|rewrite|after|uses|fix|вариант|стало|предложени/i, 'option']];
const role = h => (ROLE.find(([re]) => re.test(h)) || [, 'note'])[1];

function fromMd(path, prefix) {
	const items = [], heads = {}, lines = readFileSync(path, 'utf8').split(/\r?\n/);
	const group = () => [heads[3] || heads[2], heads[4]].filter(Boolean).join(' / ');
	let header = null, item = null, field = null;
	const add = it => { it.source = prefix; it.group = group(); it.id = `${prefix}:${it.id}`; items.push(it); return it; };
	for (let i = 0; i < lines.length; i++) {
		const line = lines[i], h = /^(#{2,4}) (.+)$/.exec(line);
		if (h) {
			const level = h[1].length; heads[level] = h[2].replace(/\s*\(\d+\)$/, '');
			for (let l = level + 1; l <= 4; l++) delete heads[l];
			header = item = null; continue;
		}
		if (line.startsWith('|')) {
			item = null;
			if (/^\|\s*:?-{3,}/.test(lines[i + 1] || '')) { header = cells(line).map(role); i++; continue; }
			if (!header || !header.includes('current')) continue;
			let row = cells(line);
			// Unbalanced braces or backticks in a cell: fall back to a plain split.
			if (row.length !== header.length) { const plain = line.trim().replace(/^\||\|$/g, '').split('|').map(s => s.trim()); if (plain.length === header.length) row = plain; }
			if (row.length !== header.length) throw Error(`${basename(path)}:${i + 1}: ${row.length} cells, expected ${header.length}`);
			const it = { tags: [], options: [] }, notes = [];
			row.forEach((c, k) => {
				const r = header[k] || 'note';
				if (r === 'option') { if (c) it.options.push({ label: String.fromCharCode(65 + it.options.length), text: c }); }
				else if (r === 'tags') it.tags = c.split(/,\s*/).filter(Boolean);
				else if (r === 'note') { if (c) notes.push(c); }
				else if (r === 'where') it.where = clean(c);
				else it[r] = c;
			});
			if (!header.includes('id')) { it.id = slug(row[0]); it.where = it.where || row[0]; }
			if (notes.length) it.note = notes.join('\n');
			add(it); continue;
		}
		header = null;
		const b = /^\*\*([A-Z]+\d+)\. (.+?)\*\*\s*$/.exec(line);
		if (b) { item = add({ id: b[1], where: clean(b[2]), tags: [], options: [] }); field = null; continue; }
		if (!item || !line.trim()) continue;
		const kv = /^([A-Z][A-Za-z ()]{0,24}):\s*(.*)$/.exec(line);
		if (!kv) {
			if (field) field.obj[field.key] += '\n' + line;
			else { item.current = line; field = { obj: item, key: 'current' }; }
			continue;
		}
		const [, k, v] = kv;
		if (k === 'Current') { item.current = v; field = { obj: item, key: 'current' }; }
		else if (/^Problems?$/.test(k)) { item.problem = v; field = { obj: item, key: 'problem' }; }
		else if (/^[A-Z]( for .+| \(.+\))?$/.test(k)) { const o = { label: k, text: v }; item.options.push(o); field = { obj: o, key: 'text' }; }
		else { item.note = (item.note ? item.note + '\n' : '') + `${k}: ${v}`; field = { obj: item, key: 'note' }; }
	}
	return items;
}

// One phrase must be one item: no two items may share a code location or the same current text.
const validId = id => typeof id === 'string' && id.trim() && !id.endsWith(':') && !(id in Object.prototype);
function check(deck) {
	if (!deck || !deck.id || typeof deck.id !== 'string' || !Array.isArray(deck.items) || !deck.items.length)
        return ['A non-empty deck id and items are required'];
    const errs = [], ids = new Set(), byText = new Map(), byLine = new Map(), ruleIds = new Set((deck.rules || []).map(r => r.id));
	for (const it of deck.items) {
		if (!validId(it.id) || !Array.isArray(it.options) || it.options.some(o => !o || typeof o.text !== 'string' || !o.text.trim()))
            errs.push('invalid item or options: ' + it.id);
        if (it.members && (!it.members.length || !Array.isArray(it.members))) errs.push('empty group ' + it.id);
        if (ids.has(it.id)) errs.push('duplicate id ' + it.id); ids.add(it.id);
		for (const m of it.members || []) {
			if (!validId(m.id) || typeof m.old !== 'string' || !Array.isArray(m.options) || m.options.some(o => typeof o !== 'string' || !o.trim()))
                errs.push('invalid member: ' + m.id);
            if (ids.has(m.id)) errs.push('duplicate id ' + m.id); ids.add(m.id);
			if ((m.options || []).length !== (it.options || []).length) errs.push(`${it.id}: member ${m.id} has ${(m.options || []).length} texts for ${(it.options || []).length} options`);
		}
		if (!(it.options || []).length) errs.push(`${it.id}: no option to pick`);
		for (const r of it.rules || []) if (!ruleIds.has(r)) errs.push(`${it.id}: unknown rule ${r}`);
		const text = (it.current || '').replace(/^["'\s]+|["'\s]+$/g, '').replace(/\s+/g, ' ').toLowerCase();
		if (text) { if (byText.has(text)) errs.push(`same text: ${byText.get(text)} and ${it.id}`); else byText.set(text, it.id); }
		for (const m of String(it.where || '').matchAll(/([\w.\-]+\.[A-Za-z]{1,6}):([0-9][0-9,\-–\s]*)/g))
			for (const part of m[2].split(',')) {
				const [a, b = a] = part.trim().split(/[-–]/).map(Number);
				for (let n = a; a && n <= b && n - a < 500; n++) {
					const k = m[1] + ':' + n;
					if (byLine.has(k) && byLine.get(k) !== it.id) errs.push(`same place ${k}: ${byLine.get(k)} and ${it.id}`); else byLine.set(k, it.id);
				}
			}
	}
	return [...new Set(errs)];
}

// Produce data only. Never evaluate user text or edit project files.
function plan(deck, result) {
    if (deck.id !== result.deck?.id || !Array.isArray(result.decisions)) throw Error('Wrong deck');
    const items = new Map(deck.items.map(it => [it.id, it]));
    const changes = [], untouched = [];
    for (const r of result.decisions) {
        const it = items.get(r.id);
        if (!it || r.version !== JSON.stringify([it.where,it.current,it.options,it.members,it.images,it.problem,it.rules]) || it.where !== r.where || it.current !== r.current || !['accept','custom','keep','mine','undecided'].includes(r.verdict))
            throw Error('Missing, repeated or changed card: ' + r.id);
        items.delete(r.id);
        const pick = r.option - 1;
        if (r.verdict === 'accept' && (!Number.isInteger(r.option) || !it.options[pick] || it.options[pick].text !== r.replacement))
            throw Error('Changed option: ' + r.id);
        if (r.verdict === 'custom' && (typeof r.replacement !== 'string' || !r.replacement.trim()))
            throw Error('Empty custom text: ' + r.id);
        const detail = (id, where, current, verdict, replacement) => {
            if (['accept','custom'].includes(verdict) && replacement !== current) {
                changes.push({id, where, current, replacement, note:r.note});
            } else untouched.push({id, verdict});
        };
        if (!it.members) { detail(it.id, it.where, it.current, r.verdict, r.replacement); continue; }
        if (it.members.length !== r.members?.length || (r.exclude || []).some(id => !it.members.some(m => m.id === id)))
            throw Error('Changed group: ' + r.id);
        it.members.forEach((m,i) => {
            const member = r.members[i];
            const value = r.verdict === 'custom' ? r.replacement : m.options[pick];
            const verdict = r.verdict === 'undecided' ? 'undecided' : r.exclude?.includes(m.id) || (r.verdict === 'accept' && value === m.old) ? 'keep' : r.verdict;
            if (m.id !== member.id || m.old !== member.current || m.where !== member.where || member.verdict !== verdict ||
                (['accept','custom'].includes(verdict) && member.replacement !== value)) throw Error('Changed member: ' + m.id);
            detail(m.id, m.where, m.old, verdict, value);
        });
    }
    if (items.size) throw Error('Incomplete decision file. Export the whole deck again.');
    return {deck:deck.id, changes, untouched, rules:result.decisions.filter(r => r.rule).map(r => ({id:r.id, text:r.rule}))};
}
const readJson = name => JSON.parse(readFileSync(name, 'utf8').replace(/^\uFEFF/, ''));
if (cmd === '--help' || cmd === '-h') {
    console.log(USAGE);
} else if (cmd === 'plan') {
    const deck = readJson(args[0]), errors = check(deck);
    if (errors.length) throw Error(errors.join('\n'));
    console.log(JSON.stringify(plan(deck, readJson(args[1])), null, 2));
} else if (cmd === 'check') {
	const errs = check(readJson(args[0]));
	errs.forEach(e => console.error(e));
	console.log(errs.length ? `${errs.length} problems` : 'ok: every phrase appears once');
	process.exit(errs.length ? 1 : 0);
} else if (cmd === 'from-md') {
	const opt = { tags: [] }, files = [];
	for (let i = 0; i < args.length; i++) {
		if (args[i] === '--title') opt.title = args[++i];
		else if (args[i] === '--out') opt.out = args[++i];
		else if (args[i] === '--tag') opt.tags.push(args[++i]);
		else files.push(args[i]);
	}
	if (!files.length || !opt.out) { console.error(USAGE); process.exit(2); }
	const items = files.flatMap(f => {
		const m = /^(.*\.md)(?::(\w+))?$/.exec(f);
		return fromMd(m[1], m[2] || basename(m[1], '.md'));
	});
	for (const t of opt.tags) {
		const [name, ids] = t.split('=');
		for (const id of ids.split(',')) {
			const hit = items.filter(it => it.id.endsWith(':' + id));
			if (!hit.length) console.error(`--tag ${name}: no item ${id}`);
			hit.forEach(it => it.tags.push(name));
		}
	}
	const title = opt.title || basename(opt.out, '.json');
    const errors = check({ id: slug(title), items });
    if (errors.length) { errors.forEach(e => console.error(e)); process.exit(1); }
	writeFileSync(opt.out, JSON.stringify({ id: slug(title), title, items }, null, '\t'));
	const n = {}; for (const it of items) n[it.source] = (n[it.source] || 0) + 1;
	console.log(`${items.length} items -> ${opt.out}`, n);
} else if (cmd === 'build') {
	const ri = args.indexOf('--rules'), rulesPath = ri >= 0 ? args[ri + 1] : null;
	const [deckPath, out = deckPath.replace(/\.json$/, '') + '.html'] = args.filter((a, i) => !a.startsWith('--') && !(ri >= 0 && i === ri + 1));
	const deck = readJson(deckPath);
	if (rulesPath) { const rj = readJson(rulesPath); deck.rules = rj.rules || rj; }
	const errs = check(deck);
	if (errs.length) { errs.forEach(e => console.error(e)); process.exit(1); }
	const page = readFileSync(join(dirname(fileURLToPath(import.meta.url)), 'review.html'), 'utf8');
	const slot = '<script id="deck" type="application/json">null</script>';
	if (!page.includes(slot)) throw new Error('review.html has no deck slot');
	const mime = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp' };
	deck.media = {};
	for (const it of deck.items) {
		const srcs = [...(it.images || []), ...[...String(it.note || '').matchAll(/\b(?:Frames?|Image|Screenshot):\s*([^\s,;]+\.(?:png|jpe?g|gif|webp))/gi)].map(m => m[1])];
		for (const src of srcs) {
			if (Object.hasOwn(deck.media, src) || /^data:image\/(png|jpeg|webp|gif);base64,/i.test(src)) continue;
            const root = realpathSync(dirname(deckPath)), file = realpathSync(join(root, src));
            const rel = relative(root, file), ext = src.split('.').pop().toLowerCase();
            if (!Object.hasOwn(mime, ext) || isAbsolute(rel) || rel.startsWith('..'))
                throw Error('Use local pictures under the deck folder: ' + src);
            deck.media[src] = 'data:' + mime[ext] + ';base64,' + readFileSync(file).toString('base64');

		}
	}
	const json = JSON.stringify(deck).replace(/</g, '\\u003c');
	writeFileSync(out, page.replace(slot, () => `<script id="deck" type="application/json">${json}</script>`));
	console.log('page -> ' + out);
} else {
	console.error(USAGE); process.exit(2);
}
