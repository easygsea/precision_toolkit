import { createHash } from 'node:crypto';
import { appendFileSync, readFileSync } from 'node:fs'; import { pathToFileURL } from 'node:url';
const read = file => readFileSync(file, 'utf8'), env = process.env;
const fields = Object.entries(JSON.parse(read('.agents/skills/grill-me/agent-work.json')));
const requested = fields.filter(([, f]) => !f.issueNumber);
const review = 'needs maintainer review', active = i => i.labels.some(l => l.name === 'interview'), ended = ['confirmed', 'manual', 'failed'];
const open = i => !i.pull_request && i.state === 'open' && i.user.type === 'User', reviewed = i => i.labels.some(l => l.name === review);
const folded = '<!-- interview:original -->', eligible = i => open(i) && !reviewed(i), command = body => body.trim().toLowerCase(), retryHelp = 'Once the problem is fixed, the reporter or a user with write access can reply `/retry` alone to resume here, up to three times.';
export const guide = opening => JSON.stringify({ skill: read('.agents/skills/grill-me/SKILL.md'),
  project: read('README.md').split('## Continuous Integration')[0], fields: opening ? null : Object.fromEntries(requested) });
export function safeReply({ items }) {
  const replies = items.filter(item => item.type === 'interview_reply');
  if (replies.length !== 1) throw Error('Expected one reply'); return JSON.parse(replies[0].response);
}
function prose(text) {
  return text.split(/\r\n?|\n/).map(line => line.trim().replaceAll('@', '＠')
    .replace(/[!-/:-@\x5b-\x60{-~]/g, '\\$&')).join('  \n');
}
function assistantText(body) {
  const legacy = body.match(/\n~~~text\n([\s\S]*?)\n~~~\n/);
  if (legacy) return legacy[1];
  return body.split('\n\n').slice(1, -1).join('\n\n')
    .replace(/^\*\*(.+)\*\*  $/gm, '$1').replace(/  \n/g, '\n').replace(/\\(.)/g, '$1');
}
function draftMarkdown(body) {
  const legacy = body.match(/\n~~~text\n([\s\S]*?)\n~~~\n/);
  return legacy ? prose(legacy[1]) : body.split('\n\n').slice(1, -1).join('\n\n');
}
const shortened = '_Shortened. The full report is in this description\'s edit history._';
const foldedSection = new RegExp(String.raw`\n\n---\n\n_Reporter confirmed \[this draft\]\(\S+#issuecomment-\d+\)\._\n\n(${folded}\n<details><summary>Original report</summary>\n\n(\`{3,})text\n([\s\S]*)\n\2(?:\n\n${shortened.replace(/[.()]/g, '\\$&')})?\n\n</details>)$`);
function receipt(body) {
  return '<!-- interview:body-sha256:' + createHash('sha256').update(body.trimEnd()).digest('hex') + ' -->';
}
function foldedReport(body, comments) {
  const match = body?.trimEnd().match(foldedSection), runs = match?.[3].match(/`+/g) ?? [];
  if (!match || match[2].length !== Math.max(3, ...runs.map(run => run.length + 1))) return;
  // An editable description alone cannot establish that the interview wrote it.
  const proof = '\n' + receipt(body);
  if (!comments.some(c => c.user.login === 'github-actions[bot]' &&
    /^<!-- interview:confirmed:\d+ -->\n/.test(c.body) && c.body.endsWith(proof))) return;
  return { start: match.index + match[0].length - match[1].length, section: match[1], text: match[3] };
}
function confirmedBody(spec, link, report) {
  const head = `${spec}\n\n---\n\n_Reporter confirmed ${link}._`, limit = 65000, full = report?.trim() ?? '';
  if (!full) return head;
  let kept = Array.from(full).slice(0, Math.max(limit - head.length - shortened.length - 200, 0)).join('');
  while (true) {
    const fence = '`'.repeat(Math.max(3, ...(kept.match(/`+/g) ?? []).map(run => run.length + 1)));
    const body = `${head}\n\n${folded}\n<details><summary>Original report</summary>\n\n${fence}text\n${kept}\n${fence}${kept.length < full.length ? '\n\n' + shortened : ''}\n\n</details>`;
    if (body.length <= limit || !kept) return body;
    const chars = Array.from(kept);
    kept = chars.slice(0, Math.max(0, chars.length - (body.length - limit))).join('');
  }
}
function render({ kind, fields: values, text }, number, last) {
  if (kind === 'questions' && typeof text === 'string') {
    if (!text.trim() || text.length > 12000) throw Error('Invalid questions');
    return prose(text.replace(/\?\s+(?=\d+[.)]\s)/g, '?\n'));
  }
  if (!last || kind !== 'draft' || Object.keys(values).length !== requested.length) throw Error('Invalid draft');
  const sections = fields.map(([key, field]) => {
    const value = field.issueNumber ? `#${number}` : field.interviewValue ?? values[key];
    if (typeof value !== 'string' || !value.trim() || (field.options && !field.options.includes(value))) throw Error(key);
    return [field.label, value.trim()];
  });
  if (sections.map(section => section.join('\n')).join('\n\n').length > 12000) throw Error('Draft too long');
  return sections.map(([label, value]) => `**${label}**  \n${prose(value)}`).join('\n\n');
}
export async function interview({ issue, comment }, api, ask, expected, retryMarker) {
  const retry = comment && command(comment.body) === '/retry';
  if (!open(issue) || (!retry && (reviewed(issue) || (comment && (comment.user.id !== issue.user.id || !active(issue)))))) return;
  const path = `/issues/${issue.number}`, labels = path + '/labels';
  const [current, listedComments] = await Promise.all([api(path), api(path + '/comments?per_page=100')]);
  if (!open(current) || current.id !== issue.id) return;
  // The comments listing can lag behind the successful marker POST.
  const comments = retryMarker && !listedComments.some(c => c.id === retryMarker.id)
    ? [...listedComments, retryMarker].sort((a, b) => a.id - b.id) : listedComments;
  async function label(name, url = '/labels/' + encodeURIComponent(name)) {
    try { await api(url); } catch (error) {
      if (error.status !== 404) throw error;
      try { await api('/labels', { name, color: name === review ? 'fbca04' : '1d76db' }); }
      catch (race) { if (race.status !== 422) throw race; await api(url); }
    }
    await api(labels, { labels: [name] });
  }
  let turns = [], rounds = []; const replies = [], segments = [], handled = new Set(), earlier = [];
  for (const { user, body, id } of comments) {
    const mark = user.login === 'github-actions[bot]' && body.match(/^<!-- interview:(questions|draft|confirmed|manual|failed|retry|rejected):(\d+) -->\n/);
    if (mark) { const round = { id, kind: mark[1], source: Number(mark[2]) }; if (round.kind === 'rejected') { handled.add(round.source); continue; }
      if (round.kind === 'retry') { handled.add(round.source); segments.push(round);
        const carried = new Set(comments.filter(c => c.id > round.source && c.id < round.id && c.user.id === issue.user.id && command(c.body) !== '/retry').map(c => c.id));
        earlier.push(...turns.filter(t => !carried.has(t.id))); turns = turns.filter(t => carried.has(t.id)); rounds = []; }
      else { turns.push({ id, turn: { assistant: assistantText(body) } }); if (segments.length) segments.at(-1).end = round.kind; } rounds.push(round);
    } else if (user.id === issue.user.id && command(body) !== '/retry') { turns.push({ id, turn: { reporter: body } }); replies.push({ id, command: command(body) }); }
  }
  turns = turns.map(t => t.turn);
  const last = rounds.at(-1), resumed = last?.kind === 'retry', pending = replies.filter(r => r.id > (last?.source ?? 0)), source = pending.at(-1)?.id ?? (resumed ? last.source : 0);
  const listed = retry && comments.some(c => c.id === comment.id);
  if (retry && !retryMarker && !handled.has(comment.id) && !ask && expected === undefined && (listed || comments.length >= 100)) {
    const counted = segments.filter(s => s.end !== 'failed').length, say = (kind, text) => api(path + '/comments', { body: `<!-- interview:${kind}:${comment.id} -->\n${text}` });
    const refusal = !(comment.user.id === issue.user.id || await api(`/collaborators/${encodeURIComponent(comment.user.login)}/permission`)
      .then(p => ['admin', 'maintain', 'write'].includes(p.permission), e => { if (e.status === 404) return false; throw e; })) ? 'Only the reporter or a user with write access can use `/retry`.'
      : !listed ? 'Too many comments to resume. Please continue with a maintainer.'
      : !ended.includes(last?.kind) ? (active(current) ? 'An interview is already in progress.' : 'There is no failed, stopped or confirmed interview to retry.') + ' `/retry` was ignored.'
      : counted >= 3 ? 'The limit of three retries was reached. Please continue with a maintainer.' : comments.length >= 99 ? 'Too many comments to resume. Please continue with a maintainer.' : null; if (refusal) return void await say('rejected', refusal);
    const marker = await say('retry', `Interview resumed (retry ${counted + 1} of 3). Earlier history stays above.`);
       try {
         if (reviewed(current)) await api(labels + '/' + encodeURIComponent(review), undefined, 'DELETE');
         if (!active(current)) await label('interview');
         return await interview({ issue: current, comment }, api, undefined, undefined, marker);
       } catch {
        await say('failed', `The interview could not resume. Please continue with a maintainer. ${retryHelp}`);
        await label(review);
        try { await api(labels + '/interview', undefined, 'DELETE'); }
        catch (error) { if (error.status !== 404) throw error; }
      }
      return;
    }
  if ((retry && !(resumed && last.source === comment.id)) || !eligible(current)) return;
  const post = (kind, text) => api(path + '/comments', { body: `<!-- interview:${kind}:${source} -->\n${text}` });
  async function finish(text, kind = 'manual') { if (text) await post(kind, text);
    await label(review); if (active(current)) await api(labels + '/interview', undefined, 'DELETE');
  }
  if (ended.includes(last?.kind)) return finish();
  if (((comment || last || expected) && !active(current)) || (last && !resumed && !pending.length)) return;
  const prior = foldedReport(current.body, comments);
  const input = { number: issue.number, title: current.title, report: prior ? current.body.slice(0, prior.start).trimEnd() : current.body, turns };
  const previous = last?.id;
  if (expected !== undefined) {
    const saved = JSON.parse(expected);
    if (saved.number !== issue.number || saved.source !== source || saved.previous !== previous) return;
  }
  if (comments.length >= 100 || pending.some(r => r.command === '/stop')) return finish(`Interview stopped. Please continue with a maintainer. ${retryHelp}`);
  if (last?.kind === 'draft' && source > last.id && pending.length === 1 && pending[0].command === '/confirm') {
    const link = `[this draft](${current.html_url}#issuecomment-${last.id})`, spec = draftMarkdown(comments.find(c => c.id === last.id).body);
    if (comments.some(c => c.user.login === 'github-actions[bot]' && /^<!-- interview:confirmed:\d+ -->\n/.test(c.body) && c.body.endsWith('\n' + receipt(current.body))))
      return finish(`Reporter confirmed ${link}. The issue description keeps the specification confirmed earlier; a maintainer can adopt this draft by editing it. Maintainer review is required before implementation.`, 'confirmed');
    const body = confirmedBody(spec, link, current.body);
    const updated = await api(path, { body }, 'PATCH')
      .then(() => true, error => void console.error(`Issue description update failed (${error.status})`));
    return finish(`Reporter confirmed ${link}. ${updated ? 'The issue description now holds the confirmed draft.' : 'The issue description could not be updated; copy the draft manually.'} Maintainer review is required before implementation.${updated ? '\n' + receipt(body) : ''}`, 'confirmed');
  }
  const fallback = `Thanks for your report. A maintainer will need to continue this interview. Avoid sensitive information. ${retryHelp}`;
  // Size the snapshot as emitted, which also carries source and previous.
  if (rounds.filter(r => r.kind !== 'retry').length >= 8 || JSON.stringify({ ...input, source, previous }).length > 32000) return finish(fallback, 'failed');
  // Earlier turns from before the latest retry, newest first while they fit, so Copilot need not repeat answered questions.
  const history = [];
  for (const { turn } of earlier.filter(t => t.turn.assistant !== '').reverse()) {
    if (JSON.stringify({ ...input, history: [turn, ...history], source, previous }).length > 32000) break;
    history.unshift(turn);
  }
  if (history.length) input.history = history;
  if (!ask) {
    if (!active(current)) await label('interview');
    return { snapshot: JSON.stringify({ ...input, source, previous }), guide: guide(!last) };
  }
  try {
    const answer = await ask(input), value = render(answer, issue.number, last);
    const next = answer.kind === 'draft' ? 'Reply with `/confirm` alone or describe corrections.' : 'Reply here. “I don’t know” is fine.';
    return post(answer.kind, `**GitHub Copilot · ${answer.kind}**\n\n${value}\n\n${next} Reporter only. Avoid sensitive data. Use \`/stop\` for manual review.`);
  } catch { return finish(fallback, 'failed'); }
}
async function github(path, body, method = body ? 'POST' : 'GET') {
  const response = await fetch(`https://api.github.com/repos/${env.GITHUB_REPOSITORY}${path}`, {
    headers: { Authorization: `Bearer ${env.GH_TOKEN}`, 'Content-Type': 'application/json' },
    method, body: JSON.stringify(body), redirect: 'error', signal: AbortSignal.timeout(45000) });
  if (!response.ok) throw Object.assign(Error(`GitHub request failed (${response.status})`), { status: response.status });
  return response.json();
}
if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const answer = () => process.argv[2] === 'reply' ? safeReply(JSON.parse(read(env.GH_AW_AGENT_OUTPUT))) : null;
  const turn = await interview(JSON.parse(read(env.GITHUB_EVENT_PATH)), github, env.EXPECTED ? answer : null, env.EXPECTED);
  if (turn?.snapshot) appendFileSync(env.GITHUB_OUTPUT, `conversation=${turn.snapshot}\nguide=${turn.guide}\n`);
}
