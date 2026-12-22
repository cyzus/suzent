// Applies saved theme and appearance before first paint. A file rather than an
// inline script so the Electron shell's CSP (no 'unsafe-inline') runs it.
(function () {
  var t = localStorage.getItem('suzent-theme');
  var isDark = t === 'dark' || (!t && window.matchMedia('(prefers-color-scheme: dark)').matches);
  if (isDark) document.documentElement.classList.add('dark');

  var validSchemes = ['warm', 'cold', 'green', 'ember'];
  var scheme = localStorage.getItem('suzent-scheme');
  if (!validSchemes.includes(scheme)) scheme = 'warm';
  document.documentElement.dataset.scheme = scheme;

  var colors = {
    warm:  { light: '#FFE666', dark: '#E8C200' },
    cold:  { light: '#7DD3FC', dark: '#38BDF8' },
    green: { light: '#86EFAC', dark: '#4ADE80' },
    ember: { light: '#FFA64D', dark: '#FF6600' },
  };
  var c = colors[scheme] || colors.warm;
  document.documentElement.style.setProperty('--brutal-yellow', isDark ? c.dark : c.light);

  try {
    var rawApp = localStorage.getItem('suzent-appearance-preferences');
    var parsedApp = rawApp ? JSON.parse(rawApp) : {};
    var app = parsedApp && typeof parsedApp === 'object' ? parsedApp : {};
    var hasOwn = Object.prototype.hasOwnProperty;
    var uiStacks = {
      system: '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif',
      sans: 'Inter, "Helvetica Neue", Arial, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Source Han Sans SC", "Noto Sans CJK SC", sans-serif',
      mono: 'Consolas, "JetBrains Mono", "Fira Code", "SFMono-Regular", Menlo, Monaco, "Liberation Mono", "Ubuntu Mono", "DejaVu Sans Mono", "PingFang SC", "Microsoft YaHei", monospace',
    };
    var uiFont = hasOwn.call(uiStacks, app.uiFont) ? app.uiFont : 'system';
    var customFont = typeof app.customUiFontFamily === 'string'
      ? app.customUiFontFamily.replace(/["'\\;\n\r]/g, '').trim()
      : '';
    if (customFont.startsWith('@')) customFont = '';
    var uiStack = customFont ? '"' + customFont + '", ' + uiStacks[uiFont] : uiStacks[uiFont];
    var replyFont = app.replyFont === 'serif' || app.replyFont === 'mono' ? app.replyFont : 'match-ui';
    var replyStack = replyFont === 'serif'
      ? 'Georgia, "Songti SC", "SimSun", "Source Han Serif SC", "Noto Serif CJK SC", "Times New Roman", serif'
      : replyFont === 'mono'
        ? uiStacks.mono
        : uiStack;
    var textScales = { '100': '1', '108': '1.08', '116': '1.16' };
    var legacyChatScales = { small: '100', medium: '108', large: '116' };
    var textScale = hasOwn.call(textScales, app.textScale)
      ? app.textScale
      : hasOwn.call(legacyChatScales, app.chatFontSize)
        ? legacyChatScales[app.chatFontSize]
        : '108';
    var chatWidth = app.chatWidth === 'narrow' || app.chatWidth === 'wide' ? app.chatWidth : 'medium';
    var replySpacing =
      app.replySpacing === 'compact' || app.replySpacing === 'relaxed'
        ? app.replySpacing
        : 'comfortable';
    var motionPref = app.motion === 'reduced' ? 'reduced' : 'system';
    var sysReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var motion = motionPref === 'reduced' || sysReduced ? 'reduced' : 'system';
    var root = document.documentElement;
    root.dataset.uiFont = uiFont;
    if (customFont) root.dataset.customUiFont = customFont;
    root.dataset.replyFont = replyFont;
    root.dataset.replySpacing = replySpacing;
    root.dataset.textScale = textScale;
    root.dataset.chatWidth = chatWidth;
    root.dataset.motionPreference = motionPref;
    root.dataset.motion = motion;
    root.style.setProperty('--suzent-font-ui', uiStack);
    root.style.setProperty('--suzent-font-reply', replyStack);
    root.style.setProperty('--suzent-text-scale', textScales[textScale]);
  } catch (e) {}
})();
