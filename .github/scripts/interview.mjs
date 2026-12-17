import { appendFileSync, readFileSync } from 'node:fs'; import { pathToFileURL } from 'node:url';
const read = file => readFileSync(file, 'utf8'), env = process.env;
const fields = Object.entries(JSON.parse(read('.agents/skills/grill-me/agent-work.json')));
const requested = fields.filter(([, f]) => !f.issueNumber && !f.interviewValue);
const review = 'needs maintainer review', active = i => i.labels.some(l => l.name === 'interview');
const eligible = i => !i.pull_request && i.state === 'open' && i.user.type === 'User' && !i.labels.some(l => l.name === review);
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
export async function interview({ issue, comment }, api, ask, expected) {
  if (!eligible(issue) || (comment && (comment.user.id !== issue.user.id || !active(issue)))) return;
  const path = `/issues/${issue.number}`, labels = path + '/labels';
  const [current, comments] = await Promise.all([api(path), api(path + '/comments?per_page=100')]);
  if (!eligible(current) || current.id !== issue.id) return;
  async function label(name, url = '/labels/' + encodeURIComponent(name)) {
    try { await api(url); } catch (error) {
      if (error.status !== 404) throw error;
      try { await api('/labels', { name, color: name === review ? 'fbca04' : '1d76db' }); }
      catch (race) { if (race.status !== 422) throw race; await api(url); }
    }
    await api(labels, { labels: [name] });
  }
  const turns = [], replies = [], rounds = [];
  for (const { user, body, id } of comments) {
    const mark = user.login === 'github-actions[bot]' && body.match(/^<!-- interview:(questions|draft|confirmed|manual):(\d+) -->\n/);
    if (mark) { rounds.push({ id, kind: mark[1], source: Number(mark[2]) });
      turns.push({ assistant: assistantText(body) });
    } else if (user.id === issue.user.id) { turns.push({ reporter: body }); replies.push({ id, command: body.trim().toLowerCase() }); }
  }
  const last = rounds.at(-1), pending = replies.filter(r => r.id > (last?.source ?? 0)), source = pending.at(-1)?.id ?? 0;
  const post = (kind, text) => api(path + '/comments', { body: `<!-- interview:${kind}:${source} -->\n${text}` });
  async function finish(text, kind = 'manual') { if (text) await post(kind, text);
    await label(review); if (active(current)) await api(labels + '/interview', undefined, 'DELETE');
  }
  if (['confirmed', 'manual'].includes(last?.kind)) return finish();
  if (((comment || last || expected) && !active(current)) || (last && !pending.length)) return;
  const input = { number: issue.number, title: current.title, report: current.body, turns };
  const previous = last?.id;
  if (expected !== undefined) {
    const saved = JSON.parse(expected);
    if (saved.number !== issue.number || saved.source !== source || saved.previous !== previous) return;
  }
  if (comments.length >= 100 || pending.some(r => r.command === '/stop')) return finish('Interview stopped. Please continue with a maintainer.');
  if (last?.kind === 'draft' && source > last.id && pending.length === 1 && pending[0].command === '/confirm')
    return finish(`Reporter confirmed [this draft](${current.html_url}#issuecomment-${last.id}). Maintainer review is required before implementation.`, 'confirmed');
  const fallback = 'Thanks for your report. A maintainer will need to continue this interview. Avoid sensitive information.';
  if (rounds.length >= 8 || JSON.stringify(input).length > 32000) return finish(fallback);
  if (!ask) {
    if (!active(current)) await label('interview');
    return { snapshot: JSON.stringify({ ...input, source, previous }), guide: guide(!last) };
  }
  try {
    const answer = await ask(input), value = render(answer, issue.number, last);
    const next = answer.kind === 'draft' ? 'Reply with `/confirm` alone or describe corrections.' : 'Reply here. “I don’t know” is fine.';
    return post(answer.kind, `**GitHub Copilot · ${answer.kind}**\n\n${value}\n\n${next} Reporter only. Avoid sensitive data. Use \`/stop\` for manual review.`);
  } catch { return finish(fallback); }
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
