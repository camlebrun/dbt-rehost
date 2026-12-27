// Writes the pages from README.md and docs/, the only place where the text is edited.
import { readFileSync, writeFileSync, mkdirSync, rmSync, readdirSync } from 'node:fs';
import { dirname, join, posix } from 'node:path';

const root = join(import.meta.dirname, '../..');
const out = join(import.meta.dirname, '../src/content/docs');
const github = 'https://github.com/camlebrun/dbt-rehost/blob/main/';
const read = (path) => readFileSync(join(root, path), 'utf8');

const readme = new Map(
  read('README.md').split(/^(?=## )/m).slice(1).map((s) => [s.match(/^## (.*)/)[1], s.trim()]),
);

// Page -> the README sections it shows.
const fromReadme = {
  'start/getting-started': ['Getting started', ['Install', 'Quickstart', 'What you get']],
  'start/how-it-works': ['How it works', ['How it works', '`coexist` or `migrate`?', 'Types of the columns']],
  'guides/configuration': ['Configuration', ['Configuration', 'Add your own rules']],
  'guides/reports': ['Reading the report', ['Reading the report']],
  'reference/commands': ['Commands', ['Commands']],
};
const fromDocs = {
  'docs/promise-95.md': 'reference/promise-95',
  'docs/limits.md': 'reference/limits',
  'docs/arbitration.md': 'reference/arbitration',
  'docs/architecture.md': 'reference/architecture',
  'docs/custom-macros.md': 'reference/custom-macros',
  'docs/verification.md': 'reference/verification',
};
for (const name of readdirSync(join(root, 'docs/adr'))) {
  fromDocs[`docs/adr/${name}`] = `decisions/${name.replace(/\.md$/, '')}`;
}

const slug = (heading) => heading.toLowerCase().replace(/[^\w\- ]/g, '').replace(/ /g, '-');
const anchors = new Map(); // README anchor -> page
for (const [page, [, sections]] of Object.entries(fromReadme)) {
  for (const s of sections) anchors.set(slug(s), page);
}

// Links of a file of the repository become links of the site, or of GitHub.
function links(text, file) {
  return text.replace(/\]\(([^)\s]+)\)/g, (all, href) => {
    if (href.startsWith(github)) href = posix.relative(posix.dirname(file), href.slice(github.length)) || '.';
    else if (/^https?:/.test(href)) return all;
    const [path, hash] = href.split('#');
    const target = path ? posix.normalize(posix.join(posix.dirname(file), path)) : file;
    // A page with one README section has no heading for it: the link goes to the page.
    const alone = target === 'README.md' && fromReadme[anchors.get(hash)]?.[1].length === 1;
    const tail = hash && !alone ? `#${hash}` : '';
    if (target === 'README.md') return `](/${anchors.get(hash) ?? 'start/getting-started'}/${tail})`;
    if (fromDocs[target]) return `](/${fromDocs[target]}/${tail})`;
    return `](${github}${target}${tail})`;
  });
}

function write(page, title, body) {
  const path = join(out, `${page}.md`);
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, `---\ntitle: ${JSON.stringify(title)}\neditUrl: false\n---\n\n${body.trim()}\n`);
}

for (const dir of ['start', 'guides', 'reference', 'decisions']) rmSync(join(out, dir), { recursive: true, force: true });

for (const [page, [title, sections]] of Object.entries(fromReadme)) {
  const body = sections.map((name) => {
    const section = readme.get(name);
    if (!section) throw new Error(`README.md has no section "${name}"`);
    // A page with one section already has its title.
    return sections.length === 1 ? section.replace(/^## .*\n/, '') : section;
  });
  write(page, title, links(body.join('\n\n'), 'README.md'));
}
for (const [file, page] of Object.entries(fromDocs)) {
  const text = read(file);
  const title = text.match(/^# (.*)/)[1].replace(/`/g, '');
  write(page, title, links(text.replace(/^# .*\n/, ''), file));
}
