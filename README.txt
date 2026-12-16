Junsung Park Academic Website v0.6

FREE DEPLOYMENT
1. Create a PUBLIC GitHub repository named YOUR-USERNAME.github.io, default branch main.
2. Unzip this package. Upload all files and folders from its root, including the hidden .github/workflows/website.yml and .nojekyll. Git command line is recommended to preserve hidden files.
3. Settings > Pages > Build and deployment > Source: GitHub Actions.
4. Actions > Refresh research metrics and deploy website > Run workflow (main). If requested, enable Actions and allow the deployment environment. The workflow needs permission to write its own metrics.js cache.
5. After deployment, visit https://YOUR-USERNAME.github.io. Subsequent scheduled runs refresh citations daily. No paid API or server is required.

OPENALEX: No API key required for basic single-DOI lookups. If rate-limited, obtain a free key at https://openalex.org/settings/api and add it in repository Settings > Secrets and variables > Actions > New repository secret, name OPENALEX_API_KEY. Never put the key in the HTML or JS. No paid usage is required; do not enable paid billing. All displayed citations use OpenAlex only, so counts are comparable. Missing records show a dash, not zero. All metrics are scoped to the listed articles, and partial totals show +. Last successful retrieval date is displayed; each known count has a retrieval date. Failed requests preserve the previous cache. The standalone preview is a frozen snapshot, not a live updater.

JIF: metrics.js stores one journal-level metric per journal; both selected and all lists use the same data. A conservative annual check for Communications Earth & Environment uses the publisher's explicit year-labelled JIF, and leaves it unchanged on failure. Other journals require an annual manual check against their linked publisher/JCR sources. To update, edit the journals object in metrics.js (value, label, url), then commit. Existing v0.5 JIF values and source labels are retained; review them before public deployment. Missing JIFs are omitted. Do not substitute CiteScore or OpenAlex 2-year mean citedness for JIF.

The workflow runs daily at 09:23 UTC, subject to GitHub scheduling. In inactive public repos scheduled workflows can be disabled after 60 days; re-enable in Actions or run manually. New papers should be added to index.html with the correct data-doi and data-journal attributes; their metrics will be fetched on subsequent runs. No automatic authorship-based publication insertion is performed.

Local preview: open index.html in a browser (or use the supplied self-contained preview). To refresh locally: python3 update_metrics.py (network required). To force a publisher JIF check: python3 update_metrics.py --check-if. Python standard library only.
