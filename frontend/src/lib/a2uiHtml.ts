export function htmlContentHeight(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value > 0
    ? Math.max(40, Math.ceil(value))
    : null;
}

// Mirrors the app's light scrollbar in styles.css and defaults root backgrounds to
// transparent so borderless surfaces blend seamlessly into the host canvas (#fafafa / #fff).
// Injected ahead of the agent's markup so explicit dark/colored themes still win.
const BASE_STYLE = `<style>
html, body { background: transparent; }
* { scrollbar-width: thin; scrollbar-color: #000 transparent; }
::-webkit-scrollbar { width: 14px; height: 14px; }
::-webkit-scrollbar-track { background-color: transparent; box-shadow: inset 0 0 0 3px #000; margin: 3px 0; }
::-webkit-scrollbar-thumb { background-color: #000; border-radius: 0; border: 3px solid #000; background-clip: padding-box; }
::-webkit-scrollbar-thumb:hover { background-color: #333; }
::-webkit-scrollbar-corner { background: transparent; }
</style>`;

const BLEND_BACKGROUND_SCRIPT = `<script>
(function () {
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
  if (document.readyState !== 'loading') blend();
  window.addEventListener('DOMContentLoaded', blend);
  window.addEventListener('load', blend);
})();
</script>`;

const DOCTYPE = /^\s*<!doctype[^>]*>/i;

function withBaseStyle(html: string): string {
  const head = `${BASE_STYLE}\n${BLEND_BACKGROUND_SCRIPT}`;
  const doctype = html.match(DOCTYPE);
  if (!doctype) return `${head}\n${html}`;
  return `${doctype[0]}\n${head}${html.slice(doctype[0].length)}`;
}

export function buildHtmlDocument(html: string, autoSize: boolean): string {
  if (!autoSize) return withBaseStyle(html);
  // Standards mode prevents a fragment's body height from inheriting the iframe viewport.
  const document = withBaseStyle(DOCTYPE.test(html) ? html : `<!DOCTYPE html>\n${html}`);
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
