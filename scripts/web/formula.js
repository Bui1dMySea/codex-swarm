// Render text nodes only. The original messages stay untouched for search and replay.
const token = /```[\s\S]*?(?:```|$)|`[^`\n]*`|\\\$|\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|\$(?![\s$])((?:\\.|[^`$\\\n])+?)(?<!\s)\$(?![\d$])/g;
import "./markdown-it.min.js";
// Only pass textContent into the parser. Never interpret HTML or load remote assets.
const markdown = globalThis.markdownit({html:false, linkify:false, breaks:true, maxNesting:32})
  .disable(['image','link','autolink','reference']);
markdown.renderer.rules.table_open = () => '<div class="report-table" tabindex="0" role="region" aria-label="表格"><table>';
markdown.renderer.rules.table_close = () => '</table></div>';

function formatReport(el) {
  if (!el.isConnected || el.closest('.prose') || el.childElementCount || el.hasAttribute('data-loading')) return;
  const text = el.textContent;
  if (!text || !/[\n*#|`>_]/.test(text)) return;
  // Preserve TeX backslashes, underscores and table delimiters through Markdown parsing.
  const slots = [];
  let key = 'MATHPLACEHOLDER';
  while (text.includes(key)) key += 'X';
  const protectedText = text.replace(token, (raw, block, display, inline, dollar) => {
    if ((block ?? display ?? inline ?? dollar) === undefined) return raw;
    return key + slots.push(raw) + 'END';
  });
  const box = document.createElement('div');
  box.className = el.className + ' prose';
  box.innerHTML = markdown.render(protectedText);
  if (slots.length) {
    const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    const pattern = new RegExp(key+'([0-9]+)END','g');
    while (walk.nextNode()) {
      const node = walk.currentNode;
      node.data = node.data.replace(pattern, (raw,n) => slots[n-1] ?? raw);
    }
  }
  el.replaceWith(box);
}

let library;
function loadMath() {
  if (!library) {
    const style = document.createElement('link');
    style.rel = 'stylesheet';
    style.href = '/katex/katex.min.css';
    document.head.append(style);
    library = import('./katex/katex.mjs');
  }
  return library;
}

async function typeset(node) {
  const text = node.data;
  if (!/[\\$]/.test(text)) return;
  const parts = [];
  let end = 0;
  for (const match of text.matchAll(token)) {
    const [, block, display, inline, dollar] = match;
    const tex = block ?? display ?? inline ?? dollar;
    if (!tex?.trim() || tex.length > 3000 || /\\(?:href|url|includegraphics|html\w+)\b/.test(tex)) continue;
    const { render } = await loadMath();
    if (!node.isConnected || node.data !== text) return;
    const span = document.createElement('span');
    const big = block !== undefined || display !== undefined;
    span.className = big ? 'math-block' : 'math-inline';
    try {
      render(tex, span, {displayMode: big, trust: false, throwOnError: true,
        strict: 'ignore', maxExpand: 250, maxSize: 12});
    } catch (err) {
      if (err.name !== 'ParseError') console.warn('Formula fallback', err.name);
      continue;
    }
    parts.push(text.slice(end, match.index), span);
    end = match.index + match[0].length;
    if (parts.length >= 120) break;
  }
  if (end) node.replaceWith(...parts, text.slice(end));
}

export function watchMath(...roots) {
  function scan(root) {
    if (!root.isConnected) return;
    const scope = root.nodeType === Node.TEXT_NODE ? root.parentElement : root;
    if (scope?.matches?.('#panel p')) formatReport(scope);
    if (!root.isConnected) return;
    if (!scope?.closest?.('.prose,.katex')) {
      root.querySelectorAll?.('#panel p').forEach(formatReport);
    }
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    function consider(node) {
      const p = node.parentElement;
      if (p?.closest('p, .prose, .excerpt, small') && !p.closest('.math-block,.math-inline,code,pre,svg,math')) {
        typeset(node).catch(err => console.warn('Formula loading failed', err.name));
      }
    }
    if (root.nodeType === Node.TEXT_NODE) consider(root);
    while (walk.nextNode()) consider(walk.currentNode);
  }
  const observer = new MutationObserver(records => {
    for (const r of records) for (const n of r.addedNodes) scan(n);
  });
  for (const root of roots) {
    observer.observe(root, {childList: true, subtree: true});
    scan(root);
  }
}
