import assert from 'node:assert/strict'; import { readFileSync, readdirSync } from 'node:fs'; import test from 'node:test';
import { guide, interview, safeReply } from '../../.github/scripts/interview.mjs';
const read = file => readFileSync(file, 'utf8'), review = 'needs maintainer review', reporter = { type: 'User', id: 1 };
const fields = Object.fromEntries(Object.keys(JSON.parse(guide(false)).fields).map(k => [k, 'Unknown']));
const question = { kind: 'questions', text: '~~~ @team <img>' }, draft = { kind: 'draft', fields }, edit = { body: 'revise' };
const item = value => ({ type: 'interview_reply', response: JSON.stringify(value) });
async function simulate(events, patch = {}, labels = new Map()) {
  const issue = { id: 5, number: 7, state: 'open', user: reporter, labels: [], html_url: 'https://github.com/o/r/issues/7', ...patch }, comments = [], inputs = [];
  const add = (body, user = reporter) => comments[comments.length] = { body, user, id: comments.length + 1 };
  async function api(path, data, method) { if (path === '/issues/7') return method === 'PATCH' ? Object.assign(issue, data) : issue;
    if (path === '/issues/7/comments?per_page=100') return comments;
    if (path === '/issues/7/comments') return add(data.body, { login: 'github-actions[bot]' });
    if (path.startsWith('/labels/')) return labels.get(decodeURIComponent(path.slice(8))) ?? Promise.reject({ status: 404 });
    if (path === '/labels') return labels.has(data.name) ? Promise.reject({ status: 422 }) : labels.set(data.name, data);
    if (path === '/issues/7/labels') return issue.labels.push(labels.get(data.labels[0]));
    if (path.startsWith('/collaborators/')) return path.includes('/writer/') ? { permission: 'write' } : Promise.reject({ status: 404 });
    if (path === '/issues/7/labels/needs%20maintainer%20review') { issue.labels = issue.labels.filter(l => l.name !== review); return; }
    assert.deepEqual([path, method], ['/issues/7/labels/interview', 'DELETE']); issue.labels = issue.labels.filter(l => l.name !== 'interview');
  }
  for (const { body, user, pause, queue, correction, issueEdit, report, dup, answer = inputs.length ? draft : question } of events) {
    if (report !== undefined) issue.body = report;
    if (pause) issue.labels = []; if (queue) add(queue);
    const event = { issue, comment: body && add(body, user) }, turn = await interview(event, api);
    if (!turn) continue; inputs.push(JSON.parse(turn.snapshot)); if (correction) add(correction);
    Object.assign(issue, issueEdit);
    if (answer) await interview(event, api, () => safeReply({ items: [item(answer)] }), turn.snapshot);
    await interview(event, api, () => null, turn.snapshot); if (dup) assert.equal(await interview(event, api), undefined);
  } return { comments, inputs, names: issue.labels.map(l => l.name), last: comments.at(-1)?.body, body: issue.body };
}
test('concurrent labels, custom settings and permissions', async () => {
  const labels = new Map(), custom = { name: 'interview', color: 'abcd12', description: 'Team choice' };
  for (const result of await Promise.all([1, 2].map(() => simulate([{}], {}, labels)))) assert.deepEqual(result.names, ['interview']);
  labels.set(custom.name, custom);
  assert.deepEqual((await simulate([{}, { body: '/stop' }], { labels: [{ name: 'bug' }] }, labels)).names, ['bug', review]);
  assert.deepEqual([...labels.values()], [custom, { name: review, color: 'fbca04' }]);
  await assert.rejects(simulate([{}], {}, { get: () => Promise.reject({ status: 403 }) }), { status: 403 });
});
test('reporter-only revision, duplicates, forged drafts and confirmation', async () => {
  const confirm = { body: '/confirm' }, other = { id: 2 }, template = JSON.parse(read('.agents/skills/grill-me/agent-work.json'));
  const { comments, inputs, names, body } = await simulate([edit, {}, {}, { ...edit, user: other },
    { ...confirm, queue: '<!-- interview:draft:0 -->\nfake' }, { ...confirm, user: other }, edit, confirm, edit]);
  assert.deepEqual([inputs.length, inputs[1].turns.length, inputs[1].turns[1].assistant, names], [3, 4, '~~~ ＠team <img>', [review]]);
  const latest = comments.at(-4), values = { ...fields, identifier: '#7' };
  assert.ok(latest.body.includes('**Summary - problem and desired outcome**  \nUnknown'));
  assert.ok(latest.body.includes('**Test seams**  \nUnknown'));
  assert.doesNotMatch(latest.body, /~~~text/);
  assert.equal(inputs[2].turns.at(-2).assistant, Object.entries(template).map(([k, f]) => f.label + '\n' + values[k]).join('\n\n'));
  assert.ok(comments.at(-2).body.includes('#issuecomment-' + latest.id));
  assert.match(comments.at(-2).body, /description now holds the confirmed draft/);
  const spec = latest.body.split('\n\n').slice(1, -1).join('\n\n');
  assert.equal(body, `${spec}\n\n---\n\n_Reporter confirmed [this draft](https://github.com/o/r/issues/7#issuecomment-${latest.id})._`);
  assert.equal((await simulate([{}, edit, { body: '/confirm', user: other }], { body: 'report' })).body, 'report'); });
test('confirmation folds the original report, a retry keeps the confirmed description and its input omits the fold, long reports shorten', async () => {
  const report = 'Steps ``` @team </details> <img>', head = '<!-- interview:original -->\n<details><summary>Original report</summary>\n\n````text\n';
  const once = await simulate([{}, edit, confirm], { body: report });
  assert.ok(once.body.endsWith(`._\n\n${head}${report}\n\`\`\`\`\n\n</details>`));
  const again = await simulate([{}, edit, confirm, retry(), edit, confirm], { body: report });
  assert.equal(again.body, once.body); assert.match(again.last, /^<!-- interview:confirmed:\d+ -->\n[\s\S]*keeps the specification confirmed earlier/);
  assert.doesNotMatch(again.last, /interview:body-sha256/);
  assert.ok(again.inputs.at(-1).report.startsWith('**Summary') && !again.inputs.at(-1).report.includes(report));
  const quoted = `Before\n${head}quoted\n\`\`\`\`\n\n</details>\nAfter`, forged = await simulate([{}, edit, confirm], { body: quoted });
  assert.equal(forged.inputs[0].report, quoted); assert.ok(forged.body.endsWith(`._\n\n${head.replace('````', '`````')}${quoted}\n\`\`\`\`\`\n\n</details>`));
  const long = retried(['<!-- interview:draft:0 -->\n**GitHub Copilot · draft**\n\n**Summary**  \nx\n\nReply.', '/confirm']);
  Object.assign(long.issue, { labels: [{ name: 'interview' }], body: 'x'.repeat(70000) }); const patch = long.api;
  await interview({ issue: long.issue, comment: long.comments[1] }, async (path, data, method) => method === 'PATCH' ? Object.assign(long.issue, data) : patch(path, data, method));
  assert.ok(long.issue.body.length <= 65000 && /x\n```\n\n_Shortened\. The full report is in this description's edit history\._\n\n<\/details>$/.test(long.issue.body));
});
test('copied or edited confirmation sections remain part of the full report, which a new confirmation replaces', async () => {
  const once = await simulate([{}, edit, confirm], { body: 'original' });
  const copied = await simulate([{}, edit, confirm], { body: once.body });
  assert.equal(copied.inputs[0].report, once.body);
  assert.ok(copied.body.includes(once.body));
  const report = 'Additional steps\n' + once.body;
  const edited = await simulate([{}, edit, confirm, retry(reporter, { report }), confirm], { body: 'original' });
  assert.equal(edited.inputs.at(-1).report, report);
  const spec = once.body.slice(0, once.body.indexOf('\n\n---\n\n'));
  assert.equal(edited.body, `${spec}\n\n---\n\n_Reporter confirmed [this draft](https://github.com/o/r/issues/7#issuecomment-8)._\n\n` +
    `<!-- interview:original -->\n<details><summary>Original report</summary>\n\n\`\`\`\`text\n${report}\n\`\`\`\`\n\n</details>`);
});
test('a confirmed description survives a retry with a longer draft and stays out of the next retry input', async () => {
  const report = 'Original steps ``` ' + 'x'.repeat(64000), marker = '<!-- interview:original -->';
  const problem = 'Longer draft ' + 'y'.repeat(9000);
  const longer = { ...draft, fields: { ...fields, problem } };
  const first = await simulate([{}, edit, { ...confirm, report }]);
  assert.ok(first.body.length <= 65000 && first.body.includes(report));
  const { body, inputs, comments } = await simulate([{}, edit, { ...confirm, report }, retry(reporter, { answer: longer }), confirm, retry()]);
  assert.equal(body, first.body);
  assert.ok(!body.includes(problem) && comments.some(c => c.body.startsWith('<!-- interview:draft:') && c.body.includes(problem)));
  assert.equal(inputs.length, 4);
  assert.equal(inputs.at(-1).report, body.slice(0, body.indexOf(marker)).trimEnd());
});
test('confirmation still hands off when the issue description update fails', async () => {
  const draftBody = '<!-- interview:draft:0 -->\n**GitHub Copilot · draft**\n\n**Summary**  \nx\n\nReply with `/confirm` alone.';
  const { issue, comments, api } = retried([draftBody, '/confirm'], (path, calls) => path === '/issues/7' && calls.filter(p => p === path).length === 2);
  issue.labels = [{ name: 'interview' }]; issue.body = 'report';
  await interview({ issue, comment: comments[1] }, api);
  assert.match(comments.at(-1).body, /^<!-- interview:confirmed:2 -->\n[\s\S]*could not be updated/);
  assert.deepEqual([issue.body, issue.labels.map(l => l.name)], ['report', [review]]);
  const after = retried([draftBody, '/confirm', comments.at(-1).body, ' /retry', '<!-- interview:retry:4 -->\nResumed.', draftBody.replace(':0', ':4').replace('x', 'y'), '/confirm']);
  Object.assign(after.issue, { labels: [{ name: 'interview' }], body: 'report' }); const patch = after.api;
  await interview({ issue: after.issue, comment: after.comments[6] }, async (path, data, method) => method === 'PATCH' ? Object.assign(after.issue, data) : patch(path, data, method));
  assert.match(after.comments.at(-1).body, /^<!-- interview:confirmed:7 -->\n[\s\S]*now holds the confirmed draft[\s\S]*\n<!-- interview:body-sha256:[0-9a-f]{64} -->$/);
  assert.ok(after.issue.body.startsWith('**Summary**  \ny\n') && after.issue.body.includes('#issuecomment-6'));
});
test('questions wrap as literal prose with separate lines for numbered questions', async () => {
  const text = '1. Same rules? 2. Block it? 3. Test both?\n    @team <img> ![x](url) ~~~';
  const { comments, inputs } = await simulate([{ answer: { kind: 'questions', text } }, edit]);
  assert.ok(comments[0].body.includes('1\\. Same rules\\?  \n2\\. Block it\\?  \n3\\. Test both\\?'));
  assert.doesNotMatch(comments[0].body, /~~~|@team|<img>|!\[|^    /m);
  assert.equal(inputs[1].turns[0].assistant, '1. Same rules?\n2. Block it?\n3. Test both?\n＠team <img> ![x](url) ~~~');
});
test('follow-ups still read questions from legacy fenced comments', async () => {
  const issue = { number: 7, state: 'open', user: reporter, labels: [{ name: 'interview' }] };
  const comment = { id: 2, user: reporter, body: 'Yes' };
  const old = { id: 1, user: { login: 'github-actions[bot]' },
    body: '<!-- interview:questions:0 -->\n**GitHub Copilot · questions**\n\n~~~text\nSame rules?\n~~~\n\nReply here.' };
  const turn = await interview({ issue, comment }, async path => path === '/issues/7' ? issue : [old, comment]);
  assert.equal(JSON.parse(turn.snapshot).turns[0].assistant, 'Same rules?');
});
test('issue edits keep opening replies, follow-ups and fallback eligible', async () => {
  const opening = { issueEdit: { body: 'corrected report' } }, followUp = { ...edit, issueEdit: { title: 'corrected title' } };
  const { comments, inputs, names } = await simulate([opening, followUp], { title: 'title', body: 'report' });
  assert.match(comments[0].body, /interview:questions:0/);
  assert.match(comments[2].body, /interview:draft:2/);
  assert.deepEqual(names, ['interview']);
  assert.deepEqual(inputs.map(i => [i.title, i.report]), [['title', 'report'], ['title', 'corrected report']]);
  const fallback = await simulate([{}, { ...followUp, answer: null }]);
  assert.match(fallback.last, /interview:failed:2/);
  assert.deepEqual(fallback.names, [review]);
});
test('eligibility, stale replies, limits and manual handoff', async () => {
  for (const patch of [{ pull_request: {} }, { state: 'closed' }, { user: { type: 'Bot' } }, { labels: [{ name: review }] }])
    assert.equal((await simulate([{}], patch)).comments.length, 0);
  assert.equal((await simulate([{}, { ...edit, pause: true }])).inputs.length, 1);
  assert.equal((await simulate([{}, { ...edit, correction: 'new' }])).last, 'new');
  assert.match((await simulate([{ correction: 'new' }, { ...edit, answer: question }])).last, /interview:questions/);
  assert.equal((await simulate([{}], { title: 'x'.repeat(33000) })).inputs.length, 0);
  const opening = (await simulate([{}], { title: '' })).inputs[0], room = 32000 - JSON.stringify({ ...opening, title: '' }).length;
  assert.equal((await simulate([{}], { title: 'x'.repeat(room) })).inputs.length, 1);
  const over = await simulate([{}], { title: 'x'.repeat(room + 1) });
  assert.deepEqual([over.inputs.length, over.names], [0, [review]]); assert.match(over.last, /interview:failed:0/);
  const invalid = [{ risk: 'safe' }, { acceptance: '' }, { validation: undefined }, { identifier: '#900' }, { test_seams: ' ' }];
  const cases = invalid.map(patch => [{}, { ...edit, answer: { ...draft, fields: { ...fields, ...patch } } }]);
  for (const events of [...cases, [{}, { ...edit, queue: '/stop' }], [{}, ...Array(8).fill(edit)], [{ answer: draft }],
    [{ answer: null }], [{ answer: { ...question, text: 'x'.repeat(12001) } }]]) {
    const { last, names, inputs } = await simulate(events);
    assert.deepEqual(names, [review]); assert.ok(inputs.length <= 8 && /interview:(manual|failed)/.test(last) && !last.includes('/confirm'));
  } });
const retry = (user = reporter, extra) => ({ body: ' /Retry\n', user, ...extra }), stop = { body: '/stop' }, confirm = { body: '/confirm' }, writer = { id: 3, login: 'writer' }, kinds = comments => comments.map(c => c.body.match(/^<!-- interview:(\w+)/)?.[1] ?? 'user');
test('retry resumes failed, stopped and confirmed interviews, refuses running ones, other users and a fourth counted retry', async () => {
  const failed = await simulate([{ answer: null }, retry(reporter, { dup: true })]), stopped = await simulate([{}, edit, stop, retry(writer), edit]);
  assert.deepEqual([/failed:0 -->[\s\S]*reply `\/retry` alone/.test(failed.comments[0].body), kinds(failed.comments), failed.names, failed.inputs.at(-1), stopped.names, stopped.inputs.at(-1).turns.map(t => Object.keys(t)[0])],
    [true, ['failed', 'user', 'retry', 'draft'], ['interview'], { number: 7, turns: [], source: 2, previous: 3 }, ['interview'], ['assistant', 'reporter']]);
  const before = (await simulate([{}, edit, confirm])).comments.map(c => c.body), resumed = await simulate([{}, edit, confirm, retry(), edit, confirm]);
  assert.deepEqual([resumed.comments.slice(0, 5).map(c => c.body), kinds(resumed.comments).slice(5), resumed.names],
    [before, ['user', 'retry', 'draft', 'user', 'draft', 'user', 'confirmed'], [review]]);
  const running = await simulate([{}, retry(writer), retry({ id: 4, login: 'stranger' })]);
  assert.deepEqual([kinds(running.comments), running.inputs.length, /in progress[\s\S]*write access/.test(running.comments[2].body + running.last)],
    [['questions', 'user', 'rejected', 'user', 'rejected'], 1, true]);
  const fail = { answer: null }, limited = await simulate([fail, retry(reporter, fail), retry(writer, fail), retry(), retry(), stop, retry(), stop, retry(), stop, retry()]);
  assert.deepEqual([kinds(limited.comments).filter(k => k === 'retry').length, limited.names, /\nThe limit of three retries/.test(limited.last)], [5, [review], true]);
});
function retried(bodies, fail = () => false) {
  const issue = { id: 5, number: 7, state: 'open', user: reporter, labels: [], html_url: 'https://github.com/o/r/issues/7' }, bot = { login: 'github-actions[bot]' };
  const comments = bodies.map((body, i) => ({ body, user: body.startsWith('<!--') ? bot : reporter, id: i + 1 })), calls = [];
  const add = (body, user = reporter) => comments[comments.length] = { body, user, id: comments.length + 1 };
  async function api(path, data, method) { calls.push(path); if (fail(path, calls)) throw { status: 502 };
    if (path === '/issues/7') return issue; if (path === '/issues/7/comments?per_page=100') return [...comments];
    if (path === '/issues/7/comments') return add(data.body, bot); if (path.startsWith('/labels/')) return {};
    if (path === '/issues/7/labels') return issue.labels.push({ name: data.labels[0] });
    assert.equal(method, 'DELETE'); const name = decodeURIComponent(path.split('/').at(-1)); issue.labels = issue.labels.filter(l => l.name !== name);
  } return { issue, comments, add, api };
}
const failedRound = ['<!-- interview:questions:0 -->\n**GitHub Copilot · questions**\n\nWhy?\n\nReply here.', 'early', '<!-- interview:failed:2 -->\nfailed'];
test('a stale comments listing after /retry consumes only one retry slot', async () => {
  const { issue, comments, api, add } = retried([...failedRound, '/retry']);
  let listings = 0;
  const stale = async (path, ...args) => {
    const result = await api(path, ...args);
    return path === '/issues/7/comments?per_page=100' && ++listings === 2 ? result.slice(0, 4) : result;
  };
  const turn = await interview({ issue, comment: comments[3] }, stale);
  assert.deepEqual(kinds(comments.slice(4)), ['retry']);
  assert.equal(JSON.parse(turn.snapshot).previous, comments[4].id);
  await interview({ issue, comment: add('/stop') }, api);
  await interview({ issue, comment: add('/retry') }, api);
  assert.match(comments.at(-1).body, /Interview resumed \(retry 2 of 3\)/);
});
test('retry keeps reporter replies posted between /retry and its marker', async () => {
  const { issue, comments, add, api } = retried([...failedRound, 'before retry', '/retry']), slow = async (path, ...rest) => {
    if (path === '/issues/7/comments' && rest[0].body.includes(':retry:')) add('during retry'); return api(path, ...rest); };
  const turn = await interview({ issue, comment: comments[4] }, slow);
  assert.match(comments.at(-1).body, /^<!-- interview:retry:5 -->\nInterview resumed \(retry 1 of 3\)/);
  assert.deepEqual(JSON.parse(turn.snapshot).turns, [{ reporter: 'during retry' }]);
});
test('retry hands off to a maintainer when the resumed interview throws, and can be retried again', async () => {
  const broken = retried([...failedRound, '/retry'], (path, calls) => path === '/issues/7' && calls.filter(p => p === path).length === 2);
  assert.equal(await interview({ issue: broken.issue, comment: broken.comments[3] }, broken.api), undefined);
  assert.deepEqual(broken.comments.slice(4).map(c => c.body.split('\n')[0]), ['<!-- interview:retry:4 -->', '<!-- interview:failed:4 -->']);
  assert.match(broken.comments.at(-1).body, /could not resume[\s\S]+`\/retry`/);
  assert.deepEqual(broken.issue.labels.map(l => l.name), [review]);
  const again = broken.add('/retry'), turn = await interview({ issue: broken.issue, comment: again }, broken.api);
  assert.match(broken.comments.at(-1).body, /^<!-- interview:retry:7 -->\nInterview resumed \(retry 1 of 3\)/);
  assert.deepEqual(broken.issue.labels.map(l => l.name), ['interview']); assert.ok(turn.snapshot);
});
test('retry beyond the first comment page is refused instead of ignored', async () => {
  const segment = n => [`/retry`, `<!-- interview:retry:${n} -->\nresumed`, `<!-- interview:failed:${n} -->\nfailed`];
  const bodies = [...failedRound, ...segment(4), ...segment(7), ...segment(10)];
  while (bodies.length < 100) bodies.push('more');
  const { issue, comments, add, api } = retried(bodies), paged = async (path, ...rest) => {
    const result = await api(path, ...rest); return path === '/issues/7/comments?per_page=100' ? result.slice(0, 100) : result; };
  const fourth = add('/retry'); assert.equal(comments.length, 101);
  await interview({ issue, comment: fourth }, paged);
  assert.match(comments.at(-1).body, /^<!-- interview:rejected:101 -->\nToo many comments to resume/);
  const stranger = add('/retry', { id: 4, login: 'stranger' }), denied = async (path, ...rest) =>
    path.startsWith('/collaborators/') ? Promise.reject({ status: 404 }) : paged(path, ...rest);
  await interview({ issue, comment: stranger }, denied);
  assert.match(comments.at(-1).body, /^<!-- interview:rejected:103 -->\nOnly the reporter or a user with write access/);
});
test('safe outputs, permissions, triggers and disclosure', () => {
  for (const items of [[], [item(draft), item(draft)], [{ type: 'add_comment' }], [{ ...item(draft), response: 'invalid' }]])
    assert.throws(() => safeReply({ items }));
  assert.ok(JSON.parse(guide(true)).fields === null && guide(false).includes('# Grill Me'));
  const [lock, workflow] = ['interview.lock.yml', 'interview.yml'].map(file => read('.github/workflows/' + file));
  assert.match(lock, /workflow_call:[\s\S]*interview_reply:\n[\s\S]*needs.detection.result == 'success'[\s\S]*interview.mjs reply/);
  const agent = lock.split('\n  agent:\n')[1].split('\n  conclusion:')[0];
  assert.doesNotMatch(agent, /issues: write/);
  assert.doesNotMatch(agent, /github-mcp-server|issue_read/);
  assert.doesNotMatch(lock, /mcp-scripts|mcpscripts|interview_history/);
  const commands = [...agent.matchAll(/^\s*-- \/bin\/bash -c .*\/copilot_harness\.cjs" "[^"]+\/bin\/copilot" (.+)$/gm)];
  assert.equal(commands.length, 1, 'Expected one Copilot harness command in the agent job');
  const args = commands[0][1].replaceAll("'\\''", "'");
  assert.deepEqual(args.match(/--allow-tool\s+\S+|--allow\S*/g), [
    '--allow-tool safeoutputs', '--allow-tool write', '--allow-all-paths',
  ]);
  assert.match(workflow, /issues: \{types: \[opened\]\}[\s\S]+uses: .\/.github\/workflows\/interview.lock.yml[\s\S]+secrets.INTERVIEW_COPILOT_TOKEN/);
  assert.doesNotMatch(workflow, /npm install|github.event.issue.body/);
  assert.match(workflow, /\|\| contains\(github.event.comment.body, '\/retry'\)\)/);
  assert.deepEqual(readdirSync('.github/ISSUE_TEMPLATE').sort(), ['01-report.yml', 'config.yml']);
  assert.match(read('.github/ISSUE_TEMPLATE/config.yml'), /blank_issues_enabled: false/);
  assert.match(read('.github/ISSUE_TEMPLATE/01-report.yml'), /^(?![\s\S]*checkboxes)[\s\S]*GitHub Copilot automatically receives/);
});

test('retry input carries earlier turns as history, newest kept within the input limit', async () => {
  const { issue, comments, api } = retried([...failedRound, '/retry']);
  const turn = await interview({ issue, comment: comments[3] }, api), input = JSON.parse(turn.snapshot);
  assert.deepEqual([input.turns, input.history], [[], [{ assistant: 'Why?' }, { reporter: 'early' }]]);
  const long = retried([...failedRound, 'x'.repeat(20000), 'y'.repeat(20000), '<!-- interview:failed:5 -->\nfailed', '/retry']);
  const bounded = JSON.parse((await interview({ issue: long.issue, comment: long.comments[6] }, long.api)).snapshot);
  assert.deepEqual(bounded.history, [{ reporter: 'y'.repeat(20000) }]);
  assert.ok(JSON.stringify(bounded).length <= 32000);
  const sizes = [];
  for (let n = 31850; n <= 31950; n++) {
    const edge = retried([failedRound[0], 'y'.repeat(n), '<!-- interview:failed:2 -->\nfailed', '/retry']);
    const { snapshot } = await interview({ issue: edge.issue, comment: edge.comments[3] }, edge.api);
    assert.ok(snapshot.length <= 32000, `${n}: ${snapshot.length}`); sizes.push([n, snapshot.length, 'history' in JSON.parse(snapshot)]);
  }
  const fits = sizes.filter(s => s[2]);
  assert.ok(fits.length && fits.length < sizes.length && Math.max(...fits.map(s => s[1])) > 31990);
  const fresh = retried([failedRound[0], 'early']);
  fresh.issue.labels = [{ name: 'interview' }];
  assert.equal(JSON.parse((await interview({ issue: fresh.issue, comment: fresh.comments[1] }, fresh.api)).snapshot).history, undefined);
});
