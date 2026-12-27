# SEO plan for CollegeCopilot

Prepared 2026-12-27 from the code on main (e97beba) and the live site. **No code was changed.** Section 9 is the exact list
of changes for an engineer. Official references: Google JavaScript SEO basics
(https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics), sitemaps
(https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap and
https://developers.google.com/search/docs/crawling-indexing/sitemaps/large-sitemaps), Organization structured data
(https://developers.google.com/search/docs/appearance/structured-data/organization).

## 1. What exists today (checked live)

- `/robots.txt` (backend/main.py `robots()`): disallows `/admin`, `/me/`, `/api/`, `/report/`; points to the sitemap.
- `/sitemap.xml` (`sitemap()`): 6 static pages + 3,060 school pages (`copilot_scores`), 3,066 URLs, no `<lastmod>`.
- `/school/{unitid}` (`school_page()` + `school_meta()`): server inserts a per-school `<title>`, meta description and og tags.
  **All visible school content is drawn in the browser** from `fetch('/api/school/{id}')` (frontend/school.html ~line 686).
- Titles/descriptions exist on most pages; **no canonical tags, no `og:url`, no twitter card, no structured data** anywhere.
- `/lists` and `/workspace` are `noindex`; `/report` noindex + `X-Robots-Tag`; 404 noindex. Good for report/404.
- Speed: HTML first byte ~0.43 s (landing 55 KB, school 64 KB); text is compressed by Cloudflare; `/static` files have ETag
  but **no Cache-Control**, so browsers re-check every file on every page; supabase-js (CDN) + human-check.js + auth.js (61 KB)
  load in `<head>` on every page without `defer`.

## 2. The biggest problem: Google can't see school page content

Google renders JavaScript, but "Google Search won't render JavaScript from blocked files or on blocked pages" and it
checks robots.txt before every fetch. School pages get their content from `/api/school/{id}`, which robots.txt blocks
(`Disallow: /api/`). So Google likely indexes 3,060 near-empty pages that differ only in title, which risks "thin/duplicate
content" and wastes our best SEO asset.

**Fix (two steps):**
1. Now (5 minutes): allow the read-only public school endpoints in robots.txt (`Allow: /api/school/`). Google uses the most
   specific matching rule, so `Allow: /api/school/` beats `Disallow: /api/`.
2. Better (1-2 days): **server-render a facts block** into the HTML of `/school/{id}` (name, city/state, type, acceptance rate,
   SAT/ACT middle 50%, average net price and net price by income, graduation rate, median earnings, deadlines, financial-risk
   warnings, each with source + year, and "Not reported" when missing), plus internal links (similar schools, same state). The
   JavaScript then enhances the page as today. Fast for users, readable by every crawler and AI search engine.

## 3. Title and meta description per page

Keep titles under ~60 characters and descriptions under ~155. Never claim "best" or "#1".

| Page | Index? | Title | Meta description |
|---|---|---|---|
| `/` | yes | CollegeCopilot · College answers you can check | (keep current; shorten to <=155) "Ask about 6,273 U.S. colleges in plain English: cost at your income, admissions, outcomes and deadlines, with the official source on every number." |
| `/school/{id}` | yes | `{Name}: cost, net price by income, admissions · CollegeCopilot` (fall back to current format if too long) | current `school_meta()` text is good: "{Name} in {City, ST}: graduation rate X%, acceptance rate Y%, average net price $Z... from official data." Add data year: "(U.S. Dept. of Education, 2023-24)" |
| `/compare` | yes | Compare colleges side by side: cost, admissions, outcomes · CollegeCopilot | keep current; fix "up to 3" if Pro allows more |
| `/lists` | **yes** (remove noindex) | Build a reach, match and safety college list · CollegeCopilot | keep current |
| `/chat` | yes | Ask any question about U.S. colleges · CollegeCopilot | keep current |
| `/pricing` | yes | Pricing: Free, Pro and Professional · CollegeCopilot | keep current |
| `/for-consultants` (new, section 6) | yes | College research tool for independent consultants · CollegeCopilot | "A folder per student, every deadline and list warning on one dashboard, and family reports with official sources. 14 days free." |
| `/workspace` | no (app screen) | keep | keep |
| `/privacy`, `/terms` | yes | keep | keep |
| `/report/{token}`, `/admin`, 404 | no | keep | keep |

Every indexable page also gets: `<link rel="canonical" href="{APP_URL}{path}">`, `og:url`, `og:title`, `og:description`,
`og:image` (absolute URL), `<meta name="twitter:card" content="summary_large_image">`.

## 4. Sitemap and robots plan

**robots.txt (exact):**
```
User-agent: *
Allow: /api/school/
Disallow: /admin
Disallow: /me/
Disallow: /api/
Disallow: /report/
Sitemap: {APP_URL}/sitemap.xml
```
(`/report/` stays blocked and noindexed: family reports are private links.)

**Sitemap:** limits are 50,000 URLs / 50 MB per file; use a sitemap index so schools can grow.
- `/sitemap.xml` → index listing `/sitemaps/pages.xml` and `/sitemaps/schools-1.xml`.
- `pages.xml`: `/`, `/chat`, `/compare`, `/lists`, `/pricing`, `/for-families`, `/for-consultants`, `/help`, `/privacy`, `/terms`.
- `schools-1.xml`: the 3,060 scored schools (keep excluding closed schools), each with `<lastmod>` = date of the last data refresh
  (`data_sources` latest load date). Don't add the other ~3,200 tiny/non-degree schools until their pages have enough data.
- Always build URLs from `APP_URL` (custom domain), never the request host.

**Domain:** after the custom domain is live, 301-redirect every `collegecopilot.onrender.com` request to the same path on the
custom domain (middleware on Host header), so Google keeps one copy. Verify the domain in **Google Search Console** and **Bing
Webmaster Tools** (owner, DNS record), submit the sitemap in both.

## 5. School profile pages as landing pages

These match what families search: "{college} net price", "{college} acceptance rate", "{college} cost for family income",
"{college} SAT range", "{college} application deadline", "is {college} financially stable".
- H1 = school name; H2 sections named after those searches ("What families pay by income", "Admissions and test scores",
  "Graduation and earnings", "Deadlines", "Federal financial-health checks", "Sources").
- A one-sentence plain-English summary at top, generated by **code from data** (no AI text), e.g. "In 2023-24, families earning
  $48,001-$75,000 paid an average of $X after grants."
- Sources section with links to College Scorecard / IPEDS / the college's CDS file and data years (our trust advantage).
- Internal links: "Similar schools" (already in data), "Other colleges in {State}", "Compare {A} with {B}" buttons (link to
  `/compare?ids=...`, which stays `noindex` for combinations to avoid endless near-duplicate pages).
- Later (after month 2, if Search Console shows demand): state hub pages `/colleges/{state}` listing schools with net price and
  graduation rate. Only build hubs with real, distinct content.

## 6. New marketing page

`/for-consultants`: the Professional pitch (workspace screenshots with demo data, pricing, trial, privacy points, FAQ). Today
the only consultant page is `/workspace`, which is an app screen and `noindex`. Link it from header/footer and landing.

## 7. Structured data (JSON-LD)

Google has no special rich result for colleges; structured data mainly helps Google understand the entities. Note: Google
shows FAQ rich results only for a few authoritative government/health sites, so don't add FAQPage expecting stars or dropdowns.
- Landing: `Organization` (name, url, logo, description, email = support email, sameAs when social profiles exist) and
  `WebSite` (name, url).
- School pages: `CollegeOrUniversity` (subtype of EducationalOrganization) with name, url (the college's own website from
  `school_basics()['website']`), address (addressLocality, addressRegion, addressCountry "US"), and `BreadcrumbList`
  (Home › {State} › {School}). Mark it as describing the college, not as the college's own page. Don't add review/rating markup.
- Pricing: no Product markup at launch (offers for software subscriptions don't produce a useful result; keep it simple).
All values must be HTML-escaped and come from the same data as the page; JSON-LD must sit in a `<script type="application/ld+json">`
(already permitted by the CSP's inline script setting, but if CSP tightens, use a nonce).

## 8. Page speed (Core Web Vitals)

- Add `Cache-Control: public, max-age=31536000, immutable` to `/static/*` and add a version query to asset URLs (e.g.
  `/static/common.css?v={git sha}`) so deploys still bust caches.
- `defer` on supabase-js, human-check.js, auth.js on content pages (landing, school, compare, pricing); load human-check.js only
  where a question box exists. Add SRI to supabase-js (already an open security item).
- `<link rel="preconnect" href="https://cdn.jsdelivr.net">` and to the Supabase host.
- School hero photos from Wikimedia: `loading="lazy"` below the fold, width/height attributes to avoid layout shift,
  `fetchpriority="high"` only for the hero.
- Chat page is 65 KB of HTML with inline scripts: move scripts to a cached /static file (also helps the CSP).
- Measure: PageSpeed Insights (https://pagespeed.web.dev/) on `/` and two school pages before and after; target LCP < 2.5 s on
  mobile.

## 9. Exact code changes for an engineer (do in this order)

| # | File / function | Change | Priority |
|---|---|---|---|
| 1 | backend/main.py `robots()` | Add `Allow: /api/school/` before `Disallow: /api/` (text in section 4) | must, before public launch |
| 2 | backend/main.py `_page()` / `_page_html()` | Inject `<link rel="canonical">` and `og:url` using `_app_url` + path for every indexable page; absolute og:image; twitter:card | must |
| 3 | backend/main.py | Middleware: if `APP_URL` is set and Host ≠ its host (e.g. collegecopilot.onrender.com), 301 to `APP_URL + path + query` (skip `/health*` and `/api/webhook`, `/stripe/webhook` so monitors and Stripe keep working) | must, when domain is live |
| 4 | backend/main.py `school_page()` + frontend/school.html | Server-render a facts block (section 2) into a placeholder like `<!--school-facts-->`; keep JS enhancement; all values escaped; "Not reported" for missing | must (biggest SEO win) |
| 5 | backend/main.py `school_page()` | Add JSON-LD `CollegeOrUniversity` + `BreadcrumbList` (section 7); add data year to `school_meta()` description | should |
| 6 | backend/main.py `sitemap()` | Sitemap index + `/sitemaps/pages.xml` + `/sitemaps/schools-1.xml` with `<lastmod>`; add `/lists`, `/for-consultants`; always use `APP_URL` | should |
| 7 | frontend/lists.html | Remove `<meta name="robots" content="noindex">` | should |
| 8 | frontend/landing.html | Add Organization + WebSite JSON-LD; shorten meta description to <=155 chars | should |
| 9 | frontend/*.html titles | Apply section 3 titles (chat, compare, lists, pricing) | should |
| 10 | new frontend/for-consultants.html + route in main.py | Marketing page for Professional (section 6), linked from header/footer | should, before consultant outreach |
| 11 | backend/main.py static mount | Long-lived Cache-Control for `/static` + versioned asset URLs | should |
| 12 | frontend/*.html | `defer` scripts, preconnect, lazy images, width/height (section 8); move chat inline scripts to static | nice |
| 13 | tests/ | Tests: robots contains Allow line; canonical present and uses APP_URL; school page HTML contains name + a stat without JS; sitemap index valid XML; redirect skips health and webhook | must, with the above |

Owner tasks for SEO (in OWNER_LAUNCH_STEPS.md): verify the domain in Google Search Console and Bing Webmaster Tools,
submit the sitemap, check "Pages" and "URL inspection" monthly.

## 10. Implementation status (branch seo, 2026-12-27)

| # | Status | Notes |
|---|---|---|
| 1 | done | robots.txt allows /api/school/ and /api/stats; blocks /api/, /admin, /me/, /workspace, /report/, /config, /chat?, /compare? |
| 2 | done | canonical, og:url, og:site_name, absolute og:image, twitter title/description on /, /chat, /compare, /lists, /pricing, /privacy, /terms (backend/main.py `_seo_head`) |
| 3 | done, off | `CANONICAL_HOST_REDIRECT=1` + `APP_URL` on the custom domain turns on the 301 (skips /health*, /api/webhook, /stripe/webhook). Leave off until the domain is live |
| 4 | done | backend/school_seo.py renders hero, at a glance, overview + code-written summary, cost and net price by income, admissions, outcomes, deadlines, sources and the score into the HTML; school.js draws the full profile over it. Canonical URL /school/{id}/{slug}; /school/{id} and wrong slugs 301 there. Cache-Control public 1 h; in-process LRU cache (one profile build per school per hour, ~1 ms cached) |
| 5 | done | JSON-LD CollegeOrUniversity + WebPage(about) + BreadcrumbList; data year in the description; no review/rating markup |
| 6 | done | /sitemap.xml index -> /sitemaps/pages.xml + /sitemaps/schools-N.xml (canonical slug URLs, lastmod = newest data_sources load) |
| 7 | done | /lists indexable |
| 8 | done | Organization + WebSite JSON-LD on /; description 148 chars |
| 9 | done | section 3 titles; compare description no longer says "up to 3"; pricing description shortened to 150 chars |
| 10 | done (branch content) | /for-consultants (real workspace screenshots with sample students, no testimonials) and /help, both server-rendered with canonical tags, in pages.xml, linked from the footer, landing, pricing and workspace |
| 11 | done | /static URLs get ?v=<content hash> when pages are served; versioned files cached 1 year immutable, bare URLs 10 min |
| 12 | partly | preconnect to jsDelivr; campus photo preloaded on school pages. `defer` skipped: all scripts already sit at the end of <body> (no gain) and the landing redirect script must stay blocking |
| 13 | done | tests/test_seo.py (26 tests, pass without a database) + updated tests/test_launch.py |

X-Robots-Tag noindex is also sent on /me/, /admin, /report/, /workspace, /api/ and /config responses.
Mobile check (390 px, slow 4G + 4x CPU, headless Chrome): landing LCP 1.2 s, pricing 1.3 s, school page FCP 1.7 s,
LCP 2.9-3.6 s (the Wikimedia campus photo), CLS 0, no long tasks, no console errors or CSP violations.
