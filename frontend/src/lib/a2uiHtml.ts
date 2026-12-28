export type HtmlSurfaceTheme = 'light' | 'dark';

export const A2UI_HTML_CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; object-src 'none'";

const CSP_META = `<meta http-equiv="Content-Security-Policy" content="${A2UI_HTML_CSP}">`;

export function htmlContentHeight(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value > 0
    ? Math.max(40, Math.ceil(value))
    : null;
}

// Exposes Suzent's calm neo-brutalist design tokens as CSS variables, mirrors the
// app's scrollbar, and defaults root backgrounds to transparent so borderless
// surfaces blend seamlessly into the host canvas. Placed before agent markup with
// low-specificity :where() defaults so explicit agent styles still win.
const BASE_STYLE = `<style>
:root {
  color-scheme: light;
  --suzent-bg: #fafafa;
  --suzent-surface: #ffffff;
  --suzent-surface-subtle: #f5f5f5;
  --suzent-fg: #18181b;
  --suzent-fg-muted: #52525b;
  --suzent-border: #d4d4d8;
  --suzent-border-subtle: #e5e5e5;
  --suzent-accent: #18181b;
  --suzent-accent-fg: #ffffff;
  --suzent-success: #15803d;
  --suzent-warning: #a16207;
  --suzent-error: #b91c1c;
  --suzent-info: #1d4ed8;
  --suzent-font-sans: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  --suzent-font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  --suzent-radius: 2px;
  --suzent-scrollbar-thumb: #18181b;
  --suzent-scrollbar-hover: #3f3f46;
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --suzent-bg: #18181b;
  --suzent-surface: #27272a;
  --suzent-surface-subtle: #1f1f23;
  --suzent-fg: #f4f4f5;
  --suzent-fg-muted: #a1a1aa;
  --suzent-border: #3f3f46;
  --suzent-border-subtle: #27272a;
  --suzent-accent: #f4f4f5;
  --suzent-accent-fg: #18181b;
  --suzent-success: #86efac;
  --suzent-warning: #fde047;
  --suzent-error: #fca5a5;
  --suzent-info: #93c5fd;
  --suzent-scrollbar-thumb: #71717a;
  --suzent-scrollbar-hover: #a1a1aa;
}
html, body { background: transparent; }
:where(body) { color: var(--suzent-fg); font-family: var(--suzent-font-sans); line-height: 1.5; }
:where(a) { color: var(--suzent-info); }
:where(code, pre) { font-family: var(--suzent-font-mono); }
* { scrollbar-width: thin; scrollbar-color: var(--suzent-scrollbar-thumb) transparent; }
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background-color: transparent; }
::-webkit-scrollbar-thumb { background-color: var(--suzent-scrollbar-thumb); border-radius: 0; border: 2px solid transparent; background-clip: padding-box; }
::-webkit-scrollbar-thumb:hover { background-color: var(--suzent-scrollbar-hover); }
::-webkit-scrollbar-corner { background: transparent; }
</style>`;

function buildBootstrapScript(initialTheme: HtmlSurfaceTheme): string {
  const safeTheme = initialTheme === 'dark' ? 'dark' : 'light';
  return `<script>
(function () {
  function applyTheme(theme) {
    var docEl = document.documentElement;
    if (docEl && typeof docEl.setAttribute === 'function') {
      docEl.setAttribute('data-theme', theme === 'dark' ? 'dark' : 'light');
    }
  }
  applyTheme('${safeTheme}');
  function isDarkTheme() {
    var docEl = document.documentElement;
    return Boolean(docEl && typeof docEl.getAttribute === 'function' && docEl.getAttribute('data-theme') === 'dark');
  }
  function isPlainLightPaper(style) {
    if (!style || style.backgroundImage !== 'none') return false;
    var m = style.backgroundColor && style.backgroundColor.match(/^rgba?\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)(?:\\s*,\\s*([\\d.]+))?\\s*\\)$/);
    if (!m) return false;
    if (m[4] !== undefined && parseFloat(m[4]) === 0) return false;
    var r = +m[1], g = +m[2], b = +m[3];
    return r >= 244 && g >= 244 && b >= 244 && Math.max(r, g, b) - Math.min(r, g, b) <= 8;
  }
  function isUnframedWrapper(el, style) {
    return (
      (el.tagName === 'DIV' || el.tagName === 'MAIN' || el.tagName === 'SECTION') &&
      style.borderTopWidth === '0px' &&
      style.borderRightWidth === '0px' &&
      style.borderBottomWidth === '0px' &&
      style.borderLeftWidth === '0px' &&
      style.boxShadow === 'none' &&
      style.borderTopLeftRadius === '0px'
    );
  }
  function isTransparent(style) {
    if (!style || style.backgroundImage !== 'none') return false;
    var bg = style.backgroundColor;
    if (!bg || bg === 'transparent') return true;
    var m = bg.match(/^rgba\\(\\s*\\d+\\s*,\\s*\\d+\\s*,\\s*\\d+\\s*,\\s*([\\d.]+)\\s*\\)$/);
    return Boolean(m && parseFloat(m[1]) === 0);
  }
  function shouldPreserveBg(el) {
    return el.hasAttribute('data-keep-bg');
  }
  function blend() {
    if (isDarkTheme()) return;
    var docEl = document.documentElement;
    var body = document.body;
    if (docEl) {
      if (shouldPreserveBg(docEl)) return;
      var docCs = getComputedStyle(docEl);
      if (isPlainLightPaper(docCs)) {
        docEl.style.setProperty('background-color', 'transparent', 'important');
      } else if (!isTransparent(docCs)) {
        return;
      }
    }
    if (!body || shouldPreserveBg(body)) return;
    var bodyCs = getComputedStyle(body);
    if (isPlainLightPaper(bodyCs)) {
      body.style.setProperty('background-color', 'transparent', 'important');
    } else if (!isTransparent(bodyCs)) {
      return;
    }
    var visualChildren = Array.prototype.filter.call(body.children, function (el) {
      return !/^(SCRIPT|STYLE|LINK|META|TEMPLATE|NOSCRIPT)$/.test(el.tagName) && !el.hidden;
    });
    if (visualChildren.length === 1) {
      var child = visualChildren[0];
      var cs = child && getComputedStyle(child);
      if (child && !shouldPreserveBg(child) && cs && isPlainLightPaper(cs) && isUnframedWrapper(child, cs)) {
        child.style.setProperty('background-color', 'transparent', 'important');
      }
    }
  }
  window.addEventListener('message', function (event) {
    var data = event && event.data;
    if (data && data.type === 'a2ui:theme' && (data.theme === 'dark' || data.theme === 'light')) {
      applyTheme(data.theme);
      blend();
    }
  });
  if (document.readyState !== 'loading') blend();
  window.addEventListener('DOMContentLoaded', blend);
  window.addEventListener('load', blend);
})();
</script>`;
}

const DOCTYPE = /^\s*<!doctype[^>]*>/i;

function withBaseStyle(html: string, theme: HtmlSurfaceTheme): string {
  const head = `${CSP_META}\n${BASE_STYLE}\n${buildBootstrapScript(theme)}`;
  const doctype = html.match(DOCTYPE);
  if (!doctype) return `${head}\n${html}`;
  return `${doctype[0]}\n${head}${html.slice(doctype[0].length)}`;
}

export function buildHtmlDocument(
  html: string,
  autoSize: boolean,
  theme: HtmlSurfaceTheme = 'light'
): string {
  if (!autoSize) return withBaseStyle(html, theme);
  // Standards mode prevents a fragment's body height from inheriting the iframe viewport.
  const document = withBaseStyle(DOCTYPE.test(html) ? html : `<!DOCTYPE html>\n${html}`, theme);
  return `${document}
<style>html, body { height: auto !important; min-height: 0 !important; }</style>
<script>
(function () {
  var pending = false;
  var previous = 0;
  function measure() {
    pending = false;
    var body = document.body;
    if (!body || !document.documentElement.clientWidth) return;
    var style = getComputedStyle(body);
    var marginTop = parseFloat(style.marginTop) || 0;
    var marginBottom = parseFloat(style.marginBottom) || 0;
    var height = Math.ceil(Math.max(body.scrollHeight, body.getBoundingClientRect().height) + marginTop + marginBottom);
    if (height > 0 && height !== previous) {
      previous = height;
      window.parent.postMessage({ type: 'a2ui:resize', height: height }, '*');
    }
  }
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(measure);
  }
  window.addEventListener('load', schedule);
  window.addEventListener('resize', schedule);
  document.addEventListener('load', schedule, true);
  if (window.ResizeObserver) {
    var observer = new ResizeObserver(schedule);
    observer.observe(document.documentElement);
    observer.observe(document.body);
  }
  new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true, attributes: true, characterData: true });
  if (document.fonts) document.fonts.ready.then(schedule);
  schedule();
})();
</script>`;
}
