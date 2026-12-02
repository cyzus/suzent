/**
 * Read a selection in the conversation as text to quote.
 *
 * KaTeX renders each formula twice, as hidden MathML and as visible HTML, so
 * `Selection.toString()` returns both, one glyph per line. Formulas are read
 * back from the TeX source KaTeX keeps in an annotation instead, and a
 * selection that starts or ends inside a formula takes the whole formula.
 */

const FORMULA = '.katex-display, .katex';

function outerFormula(node: Node): Element | null {
  const element = node instanceof Element ? node : node.parentElement;
  const formula = element?.closest('.katex');
  return formula ? (formula.closest('.katex-display') ?? formula) : null;
}

export function quoteTextFromRange(source: Range): string {
  const range = source.cloneRange();
  const startFormula = outerFormula(range.startContainer);
  if (startFormula) range.setStartBefore(startFormula);
  const endFormula = outerFormula(range.endContainer);
  if (endFormula) range.setEndAfter(endFormula);

  const fragment = range.cloneContents();
  if (!fragment.querySelector(FORMULA)) return source.toString();

  // Outer formulas first: a display block holds a .katex that goes with it.
  for (const formula of Array.from(fragment.querySelectorAll(FORMULA))) {
    if (!fragment.contains(formula)) continue;
    const tex = formula.querySelector('annotation[encoding="application/x-tex"]')?.textContent;
    if (tex == null) continue;
    const display = formula.classList.contains('katex-display');
    const replacement = document.createElement(display ? 'div' : 'span');
    replacement.textContent = display ? `$$${tex.trim()}$$` : `$${tex.trim()}$`;
    formula.replaceWith(replacement);
  }

  // innerText keeps the paragraph and line breaks the reader saw, but only
  // for a rendered element, so lay the fragment out off screen briefly.
  // The fragment loses the element it came from, so carry over its whitespace
  // handling: replies keep newlines with pre-wrap, and innerText follows it.
  const common = range.commonAncestorContainer;
  const parent = common instanceof Element ? common : common.parentElement;
  const whiteSpace = parent ? getComputedStyle(parent).whiteSpace : 'normal';
  const host = document.createElement('div');
  host.style.cssText = 'position:fixed;left:-10000px;top:0;width:800px;';
  host.style.whiteSpace = whiteSpace;
  host.appendChild(fragment);
  document.body.appendChild(host);
  try {
    return host.innerText;
  } finally {
    host.remove();
  }
}
