// Tailwind 3 emitted all of its CSS unlayered, so a rule won by specificity
// first and by order second. Tailwind 4 uses cascade layers, where a later
// layer wins outright. Two changes here keep Tailwind 3's outcome:
//
// 1. Components (ours, and the typography plugin's `prose` classes, which
//    Tailwind 4 even puts after the utilities) move to the front of the
//    utilities layer, so a more specific component rule still beats a
//    utility and `m-0` / `pl-5` inside `prose` still beat its defaults.
//
// 2. `space-*` and `divide-*` moved to a zero-specificity selector that spaces
//    every child but the last. Tailwind 3 spaced every child but the first with
//    a selector that beat a child's own margin and border utilities, and the
//    many `space-y-*` stacks here were laid out against that.
const PROSE_CLASS = /^\.(?:[\w-]+\\:)?prose(?:-(?:sm|base|lg|xl|2xl|invert))?(?![\w-]|\\:)/;
const SPACED_CHILDREN = /:where\(\s*(.+?)\s*>\s*:not\(:last-child\)\s*\)/;
const SWAPPED_SIDES = [
  ['margin-block-start', 'margin-block-end'],
  ['margin-inline-start', 'margin-inline-end'],
  ['margin-top', 'margin-bottom'],
  ['border-top-width', 'border-bottom-width'],
  ['border-inline-start-width', 'border-inline-end-width'],
  ['border-left-width', 'border-right-width'],
];

function componentsBeforeUtilities(root) {
  const layers = (name) => {
    const found = [];
    root.walkAtRules('layer', (rule) => {
      if (rule.params === name && rule.nodes) found.push(rule);
    });
    return found;
  };
  const [utilities] = layers('utilities');
  if (!utilities) return;

  const moved = [];
  const takeProse = (node) => {
    if (node.type === 'rule') {
      if (!node.selectors.every((selector) => PROSE_CLASS.test(selector))) return null;
      node.remove();
      return node;
    }
    if (node.type !== 'atrule' || node.name !== 'media' || !node.nodes) return null;
    const wrapper = node.clone({ nodes: [] });
    node.each((child) => {
      const taken = takeProse(child);
      if (taken) wrapper.append(taken);
    });
    if (node.nodes.length === 0) node.remove();
    return wrapper.nodes.length > 0 ? wrapper : null;
  };
  for (const layer of layers('utilities')) {
    layer.each((node) => {
      const taken = takeProse(node);
      if (taken) moved.push(taken);
    });
  }
  for (const layer of layers('components')) {
    moved.push(...layer.nodes);
    layer.remove();
  }
  utilities.prepend(...moved.map((node) => node.remove()));
}

function spaceAfterFirstChild(root) {
  root.walkRules((rule) => {
    if (!SPACED_CHILDREN.test(rule.selector)) return;
    rule.selectors = rule.selectors.map((selector) =>
      selector.replace(SPACED_CHILDREN, '$1 > :not([hidden]) ~ :not([hidden])')
    );
    for (const [a, b] of SWAPPED_SIDES) {
      rule.walkDecls((decl) => {
        if (decl.prop === a) decl.prop = b;
        else if (decl.prop === b) decl.prop = a;
      });
    }
  });
}

module.exports = {
  plugins: [
    require('@tailwindcss/postcss'),
    {
      postcssPlugin: 'tailwind3-cascade',
      OnceExit(root) {
        componentsBeforeUtilities(root);
        spaceAfterFirstChild(root);
      },
    },
  ],
};
