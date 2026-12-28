// Guard web and launcher HTML against leftover rebase conflict markers,
// broken container nesting, duplicate IDs, and duplicate form field names.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

const root = path.resolve(__dirname, '../../..');
const HTML_FILES = [
  'src/web/index.html',
  'src/desktop/launcher/index.html',
];

const PAIRED_TAGS = new Set([
  'form', 'fieldset', 'details', 'dialog', 'section', 'div',
  'select', 'optgroup', 'option', 'table', 'thead', 'tbody',
  'tr', 'th', 'td', 'nav', 'label', 'summary', 'button',
  'ul', 'ol', 'li', 'dl', 'dt', 'dd', 'p', 'span', 'legend',
  'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
]);

const CONTAINER_ONLY_TAGS = new Set([
  'form', 'fieldset', 'nav', 'table', 'thead', 'tbody', 'tr', 'ul', 'ol', 'dl', 'select', 'optgroup',
]);

function stripNonHtmlBlocks(source) {
  return source
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '<script></script>')
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, '<style></style>');
}

function parseAttributes(raw) {
  const attrs = new Map();
  const re = /([a-zA-Z_:][-a-zA-Z0-9_:.]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
  let match;
  while ((match = re.exec(raw)) !== null) {
    const key = match[1].toLowerCase();
    const val = match[2] ?? match[3] ?? match[4] ?? '';
    attrs.set(key, val);
  }
  return attrs;
}

function inspectHtmlSource(raw, relPath) {
  assert.ok(!raw.startsWith('\uFEFF'), `${relPath}: must not start with UTF-8 BOM`);
  assert.equal(/^(<{7} |={7}$|>{7} )/m.test(raw), false, `${relPath}: contains git conflict markers`);

  const cleaned = stripNonHtmlBlocks(raw);
  const stack = [];
  const ids = new Map();
  const formNames = [];
  const tokenRe = /<\/?([a-zA-Z][a-zA-Z0-9-]*)(\s[^>]*?)?\/?>|([^<]+)/g;
  let match;

  while ((match = tokenRe.exec(cleaned)) !== null) {
    if (match[3] !== undefined) {
      const text = match[3].trim();
      const parent = stack[stack.length - 1];
      if (text && parent && CONTAINER_ONLY_TAGS.has(parent)) {
        assert.fail(`${relPath}: unexpected bare text ${JSON.stringify(text)} directly inside <${parent}>`);
      }
      continue;
    }

    const token = match[0];
    const tag = match[1].toLowerCase();
    const isClose = token.startsWith('</');
    const isSelfClosing = token.endsWith('/>');

    if (isClose) {
      if (tag === 'form') formNames.pop();
      if (PAIRED_TAGS.has(tag)) {
        const expected = stack.pop();
        assert.equal(expected, tag, `${relPath}: mismatched closing </${tag}> (expected </${expected}>)`);
      }
      continue;
    }

    const attrs = parseAttributes(match[2] || '');
    const id = attrs.get('id');
    if (id) {
      assert.equal(ids.has(id), false, `${relPath}: duplicate element id "${id}"`);
      ids.set(id, tag);
    }

    if (tag === 'form') {
      formNames.push(new Map());
    } else if ((tag === 'input' || tag === 'select' || tag === 'textarea') && formNames.length > 0) {
      const name = attrs.get('name');
      const type = (attrs.get('type') || '').toLowerCase();
      if (name && type !== 'radio') {
        const activeForm = formNames[formNames.length - 1];
        assert.equal(
          activeForm.has(name),
          false,
          `${relPath}: duplicate non-radio form field name "${name}" inside <form>`,
        );
        activeForm.set(name, tag);
      }
    }

    if (PAIRED_TAGS.has(tag) && !isSelfClosing) {
      stack.push(tag);
    }
  }

  assert.deepEqual(stack, [], `${relPath}: unclosed HTML tags remaining: ${stack.join(', ')}`);
}

test('HTML files have no conflict markers, balanced tags, unique IDs, and unique form field names', () => {
  for (const relPath of HTML_FILES) {
    inspectHtmlSource(fs.readFileSync(path.join(root, relPath), 'utf8'), relPath);
  }
});

test('HTML structural validator rejects conflict markers, duplicate names, and unclosed containers', () => {
  assert.throws(
    () => inspectHtmlSource('<form><fieldset>\n<<<<<<< HEAD\n</fieldset></form>', 'fixture.html'),
    /conflict markers/,
  );
  assert.throws(
    () => inspectHtmlSource('<form><input name="language"><select name="language"></select></form>', 'fixture.html'),
    /duplicate non-radio form field name "language"/,
  );
  assert.throws(
    () => inspectHtmlSource('<form><fieldset><p>ok</p></form>', 'fixture.html'),
    /mismatched closing <\/form>/,
  );
});
