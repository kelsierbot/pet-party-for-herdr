const fs = require('node:fs');

function reports(root) {
  if (!fs.existsSync(root)) return [];
  const result = [];
  for (const entry of fs.readdirSync(root, {withFileTypes: true})) {
    const path = `${root}/${entry.name}`;
    if (entry.isDirectory()) result.push(...reports(path));
    if (entry.isFile() && entry.name === 'compat-result.json') {
      result.push(JSON.parse(fs.readFileSync(path, 'utf8')));
    }
  }
  return result;
}

function missingMethods(before, after) {
  const now = new Set(after || []);
  return (before || []).filter(method => !now.has(method));
}

async function file(github, repo, path, ref) {
  const {data} = await github.rest.repos.getContent({...repo, path, ref});
  return Buffer.from(data.content, 'base64').toString('utf8');
}

async function propose(github, context, core, repo, latest, stable) {
  const base = context.payload.repository.default_branch;
  const [raw, readme, ref] = await Promise.all([
    file(github, repo, 'compatibility.json', base),
    file(github, repo, 'README.md', base),
    github.rest.git.getRef({...repo, ref: `heads/${base}`}),
  ]);
  const range = JSON.parse(raw);
  const wanted = latest.replace(/^v/, '');
  if (range.maximum_tested === wanted) return;
  const current = range.maximum_tested.split('.').map(Number);
  const next = wanted.split('.').map(Number);
  const difference = next.map((part, i) => part - current[i]).find(value => value !== 0);
  if (!(difference > 0) || !/^\d+\.\d+\.\d+$/.test(wanted)) return;
  range.maximum_tested = wanted;
  const updated = JSON.stringify(range, null, 2) + '\n';
  const title = `Verify Herdr ${latest} compatibility`;
  const branch = `compat/herdr-${latest}`;
  const prs = await github.rest.pulls.list({...repo, head: `${repo.owner}:${branch}`, state: 'open'});
  if (prs.data.length) return;
  const marker = /<!-- compatibility-range -->[^\n]*/;
  if (!marker.test(readme)) throw new Error('README compatibility marker missing');
  const schema = Object.fromEntries(stable.map(row => [row.platform, row.methods]));
  const changes = {
    'compatibility.json': updated,
    'src/pet_party/compatibility.json': updated,
    'compatibility-schema.json': JSON.stringify({herdr: wanted, platforms: schema}, null, 2) + '\n',
    'README.md': readme.replace(marker,
      `<!-- compatibility-range --> Tested Herdr range: **${range.minimum}–${wanted}**.`),
  };
  try {
    await github.rest.git.getRef({...repo, ref: `heads/${branch}`});
  } catch (error) {
    if (error.status !== 404) throw error;
    const head = ref.data.object.sha;
    const commit = await github.rest.git.getCommit({...repo, commit_sha: head});
    const tree = await github.rest.git.createTree({...repo, base_tree: commit.data.tree.sha,
      tree: Object.entries(changes).map(([path, content]) => ({path, mode: '100644', type: 'blob', content})),
    });
    const newCommit = await github.rest.git.createCommit({...repo, message: title,
      tree: tree.data.sha, parents: [head]});
    await github.rest.git.createRef({...repo, ref: `refs/heads/${branch}`, sha: newCommit.data.sha});
  }
  const run = `${context.serverUrl}/${repo.owner}/${repo.repo}/actions/runs/${context.runId}`;
  await github.rest.pulls.create({...repo, title, head: branch, base,
    body: `All latest-stable lanes passed. [Compatibility run](${run})\n\n[Herdr release](https://github.com/herdrdev/herdr/releases/tag/${latest})`});
  core.info('Opened the tested compatibility update for review.');
}

module.exports = async function ({github, context, core}) {
  const repo = context.repo;
  const label = 'upstream-compatibility';
  const run = `${context.serverUrl}/${repo.owner}/${repo.repo}/actions/runs/${context.runId}`;
  const expected = [...JSON.parse(process.env.EXPECTED).include, ...JSON.parse(process.env.WSL_LANES).include];
  const values = reports('reports');
  const previous = reports('previous');
  const groups = new Map();
  for (const lane of expected) {
    const key = [lane.channel === 'preview' ? 'preview' : 'stable', lane.tag, lane.platform].join(' / ');
    const row = values.find(result =>
      ['tag', 'channel', 'platform'].every(field => result[field] === lane[field]));
    const list = groups.get(key) || [];
    list.push(row || {...lane, result: 'failed', stage: 'runner did not provide a smoke result'});
    groups.set(key, list);
  }
  await github.rest.issues.getLabel({...repo, name: label}).catch(async error => {
    if (error.status !== 404) throw error;
    await github.rest.issues.createLabel({...repo, name: label, color: 'b60205',
      description: 'Compatibility checks for a Herdr TUI release'});
  });
  const open = await github.paginate(github.rest.issues.listForRepo, {...repo, state: 'all', labels: label});
  let stableFailure = false;
  for (const [key, lanes] of groups) {
    const title = `Herdr compatibility: ${key}`;
    const issue = open.find(item => !item.pull_request && item.title === title);
    const failures = lanes.filter(row => row.result !== 'passed');
    if (failures.length === 0) {
      if (issue?.state === 'open') {
        await github.rest.issues.createComment({...repo, issue_number: issue.number,
          body: `This lane passed again. [Compatibility run](${run})`});
        await github.rest.issues.update({...repo, issue_number: issue.number, state: 'closed'});
      }
      continue;
    }
    stableFailure ||= !key.startsWith('preview /');
    if (issue?.state === 'open') continue;
    const bullets = failures.map(row => {
      const prior = previous.find(item => item.channel === row.channel && item.platform === row.platform);
      const removed = row.methods ? missingMethods(prior?.methods, row.methods) : [];
      const notes = [...new Set([...(row.missing || []), ...removed])].slice(0, 50);
      const diff = notes.length ? `\n  Missing from the schema: ${notes.map(x => '`' + x + '`').join(', ')}` : '';
      return `- ${row.channel}: ${row.stage || 'smoke failed'}. ${row.error || ''}${diff}`;
    });
    const body = [key.startsWith('preview /') ? 'Informational preview check.' : 'Required compatibility check.',
      ...bullets, `[Herdr release](https://github.com/herdrdev/herdr/releases/tag/${lanes[0].tag})`,
      `[Sanitized compatibility reports](${run}#artifacts)`,
    ].join('\n\n');
    if (issue) {
      await github.rest.issues.update({...repo, issue_number: issue.number, state: 'open'});
      await github.rest.issues.createComment({...repo, issue_number: issue.number, body});
    } else {
      await github.rest.issues.create({...repo, title, labels: [label], body});
    }
  }
  if (stableFailure) {
    core.setFailed('One or more required Herdr compatibility lanes failed.');
    return;
  }
  await propose(github, context, core, repo, process.env.LATEST_STABLE,
    values.filter(row => row.channel === 'stable' && row.result === 'passed'));
};
