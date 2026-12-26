# Suzent website

The website uses Next.js and Fumadocs and exports static HTML for GitHub Pages. The landing page and sovereignty protocol retain their existing designs. No server is required in production.

## Development

Use Node.js 22 or newer and npm:

```sh
npm ci
npm run dev
```

Open http://127.0.0.1:3101. Set `PORT` to choose another port. The development command watches documentation, translations, blog posts, standalone content, and static assets, regenerating content as they change. `npm start` is an alias for development.

## Content

- Documentation: `../docs/`. Numeric directory prefixes set source organization; the published URLs omit them. `README.md`, `index.md`, and a document named after its directory retain the directory URL.
- Chinese documentation: `i18n/zh-Hans/docusaurus-plugin-content-docs/current/`. This legacy directory name is retained to avoid moving translated content. Translation matching uses the published URL, including the older `providers.md` translation. Missing translations display the English content with a Chinese notice.
- Landing copy: the existing translation IDs in `i18n/zh-Hans/code.json`, with English defaults in the native React landing component.
- Navigation/UI copy: `src/lib/messages.ts`.
- Sovereignty protocol: `content/sovereignty.json`, shared by the rendered page and LLM corpus.
- Blog: `blog/*.md` and `blog/authors.yml`. Article, tag, archive, author, RSS, Atom, and JSON-feed URLs are generated automatically. Chinese blog routes currently show an explicit English fallback.
- Browser privacy policy: `content/browser-privacy.md`.
- Public source assets: `static/` and documentation images in `../docs/assets/`.

`npm run prepare:content` generates `.generated/content.json` and `public/`, including language-specific full-text search indexes, LLM indexes/corpora, feeds, and the sitemap. Do not edit those generated files. Markdown imports for the two existing Docusaurus tab components are adapted at build time; code examples are left intact. Tabs use native Fumadocs components with synchronized groups. No Docusaurus runtime or compatibility layer remains.

## Homepage recordings

The stills in `static/img/landing/preview-*.webp` are in git. The recordings that play over them are not: the page loads them from `https://dl.suzent.com/site/preview/<folder>/<screen>-<theme>.mp4`, and shows the still when one is missing. Screens up to 620px wide load `<screen>-<theme>-phone.mp4` instead, a steady 4:3 crop without the zoom. The Mobile screen plays `mobile-<tab>-<theme>.mp4` (720 × 1600) inside its phone frame; each starts on the home screen, whose still shows until the video plays.

To replace them:

1. On a branch you will not merge, add the files under `website/recordings/<folder>/`, with a new folder name such as `2027-03`. The directory is ignored, so use `git add -f`. Then push the branch.
2. Run the **Upload site recordings** workflow with that branch as `ref`.
3. Point `RECORDINGS` in `src/components/landing/ProductPreview.tsx` at the new folder, and delete the branch.

## Validation and build

```sh
npm test
npm run build
npm run typecheck
npm run serve
```

The build writes `out/` and validates every generated page against the legacy route fixture, checking local links, heading anchors, assets, canonical metadata, HTML language, search indexes, and feeds. The URL policy adds trailing slashes, which GitHub Pages supports through directory index files. Existing paths continue resolving to the same pages.

The site uses separate locale root layouts so Chinese HTML has the correct language before hydration. Next.js's experimental `globalNotFound` option supplies the shared static 404 page across those layouts.

## Deployment

The GitHub Pages workflow installs dependencies with Node.js 22, runs the content tests and production build, and publishes `website/out` to `suzent.com`. Changes to documentation or website files on `main` trigger deployment; the workflow also supports manual runs.

The old `npm run deploy` command has been removed. Deployment remains controlled by the GitHub Pages workflow.
