'use strict';
const path = require('node:path');

// Only the controller's private worker directories. Never match titles, JSON
// message contents, the user's project or sibling desktop conversations.
function internal(thread) {
  if (!thread || typeof thread.cwd !== 'string' || !path.isAbsolute(thread.cwd)) return false;
  const dir = path.relative(__dirname, thread.cwd);
  return /^(?:tal-swarm-runs\/[a-f0-9]{32}|tmp\/swarm-session-[\w-]+\/live)\/(?:\.owner|\.team\/[\w-]+(?:@repair)?)$/.test(dir)
    || /^tmp\/tal-swarm\/[a-f0-9]{32}\/\d+$/.test(dir);
}

async function visiblePage(load, cursor, tag) {
  const seen = new Set();
  while (true) {
    const page = await load(cursor);
    for (const thread of page.data) tag(thread);
    page.data = page.data.filter(thread => !internal(thread));
    if (page.data.length || !page.nextCursor || seen.has(page.nextCursor)) return page;
    seen.add(page.nextCursor);
    cursor = page.nextCursor;
  }
}

module.exports = { internal, visiblePage };
