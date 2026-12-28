# Page specs for the redesign (phase 2)

Read [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) first. The landing page (`frontend/landing.html`) is
the reference implementation: copy its patterns, not its marketing layout.

## Rules for every page designer

1. **Do not break behavior.** Keep every element `id`, `data-*` attribute, `name`, form field,
   `fetch(...)` call, `window.on…` hook and the order of the `<script>` tags. The ids each page
   script uses are listed per page below. Tests in `tests/test_frontend_pages.py`,
   `tests/test_accuracy.py`, `tests/test_safety.py`, `tests/test_school_pages.py` and
   `tests/test_security_privacy.py` check text and hooks; run them.
2. **Header.** Use the shared markup exactly (brand + optional nav + `.account` with
   `#signed-out` and `#signed-in`). `auth.js` adds the app nav, the menu button, the Upgrade
   button and the avatar menu. Make the page title the page's `<h1>` and change the header
   `<h1>College…</h1>` to `<span class="brand-name">…</span>` (landing already does).
3. **Footer.** Keep `<!--#include site-footer-->` (not on chat).
4. **Styles.** Delete the page's old inline CSS that duplicates the system. Page CSS may only
   add layout and page-specific pieces, using tokens (no new hex colors, no new font sizes
   outside the scale). Keep page CSS under 25 KB. When a page has no hard-coded colors left,
   add `class="theme-auto"` to `<body>` (it may already have `class="page"`: use both) and
   check dark mode.
5. **`<html lang="en">` and the skip link** stay exactly as they are (tests check them).
6. **Screenshots.** Desktop 1440 and phone 390, light and (if opted in) dark, into
   `docs/design/screenshots/`, named `<page>-<width>[-state].png`. The scratch script used for
   the landing (Chrome DevTools protocol with device emulation, so 390px is a real phone
   viewport) is described in the handoff; plain `--headless --window-size=390,…` renders at a
   minimum of about 500px wide, so don't trust it for phones.
7. **Copy.** Follow the voice rules (section 2 of the system). Never add numbers that don't
   come from the API.

Legacy-to-system class map (rename when you rebuild; the JS that builds these strings changes
with them):

| Old (page CSS) | System component |
|---|---|
| `.card`, `.panel`, `.saved-card`, `.school-card` | `.surface-card` (+ page layout class) |
| `.stats > .stat > .label/.value` | `.stat-grid > .stat-tile > .stat-label/.stat-value` |
| `.bars > .bar-row > .name/.bar-track/.bar-fill/.num` | `.rank-bars > .rank-row > .rank-name/.rank-track/.rank-fill/.rank-value` |
| `.table-wrap > table` | `.table-scroll > table.data-table` |
| `.tag.best`, `.best-tag`, `.tag.ref` | `.badge.positive` "Best", `.badge.accent` "Your school" |
| `.source` | `.source-note` |
| `.answer-notes p`, `.notice.warn` | `.callout.note` |
| `.suggestion`, `.pill`, `.chip` (saved view) | `.chip` (buttons) / `.badge` (static facts) |
| `.back-btn`, `.secondary-btn`, `.plan-cta.secondary` | `.btn.btn-secondary` |
| `.error-bubble` | `.callout.danger` |
| `.skeleton-line` | `.skeleton-block` |
| `.saved-empty`, `.group-empty` | `.empty-panel` |

---

## A. Chat (`frontend/chat.html`) — designer A

The product's heart. Goal: an answer should look like a page from a beautiful data report.

**Hooks to keep:** ids `new-chat signed-out signed-in sr-status chat messages empty-state
welcome-title welcome-text onboarding onboarding-title examples-label examples role-line
saved-view question send-btn char-count usage-line saved-title change-role loading-msg`;
`data-role="student|parent|counselor|skip"` and the text "Skip for now"; `localStorage` key
`cc-role`; `href="/lists"`; the `footer` element (composer) found by `document.querySelector
("footer")`; `.save-btn` with `data-school-id`; `.feedback` with `data-log-id`,
`data-vote-token`, `button[data-rating="up|down"]`; `.suggestion` buttons with
`data-question` (quick replies and retry) — if you rename `.suggestion` to `.chip`, update the
click handler `event.target.closest(".suggestion")` in the same change; `plan.plans`,
`proPriceText()`, no hard-coded "$9" (test). Keep `window.onSavedClick`, `onAuthChanged`,
`onPlanChanged`.

**Layout.** Header (shared). Thread column `max-width: var(--container-narrow)` centered.
Composer fixed at the bottom: `--bg-surface` with top border and `--shadow-3`, textarea
(`.textarea` look, 52px min, grows to 160px) + `.btn.btn-primary` "Ask" with arrow icon; under
it `#usage-line` (12px muted) and the small legal links. Safe-area padding on iOS.

**Empty state.** Serif `.title-1` welcome ("Ask anything about 6,273 U.S. colleges"),
one-line lead, onboarding card (`.surface-card`, three role buttons as large `.chip`-like
tiles with icon + label, 56px tall, "Skip for now" as `.link-btn`), the list CTA as a
`.surface-card.interactive` row with `.icon-tile.accent`, and examples as a 2-column grid of
`.surface-card.interactive` buttons (icon tile + text). Sources line as `.source-note` centered.

**User message:** right-aligned bubble, ink background (`--user-bg`), white text, radius
16/16/4/16, max 80%. **AI plain message** (clarifying question, cannot-answer text):
`--bg-sunken` bubble, radius 16/16/16/4.

**Answer card** (`kind: "result"`): `.surface-card` full width, padding 24 (16 on phones),
gap 20, in this order:
1. Summary (`.lead`-sized 17px, `--text-strong`).
2. Notes → `.callout.note` each with an info icon.
3. Blocks by type (from `backend/presentation.py`):
   - `stats` → title row (heart + linked school name, `.title-3`) + `.stat-grid` of
     `.stat-tile`s; "Not reported" uses `.stat-value.missing`.
   - `bars` → block title (12px muted, sentence case, not uppercase) + `.rank-bars`; each row
     heart + link; width = value / max; values printed; `aria-label="… chart"` kept.
   - `compare` → `.table-scroll > .data-table`: first column measures (muted), one column per
     school (heart + link in th, `.num` cells), `td.best` + `.badge.positive` "Best"; on phones
     the first column is sticky (`position: sticky; left: 0; background: var(--bg-surface)`).
   - `table` → `.data-table` with `.num` columns, `tr.is-reference` + `.badge.accent` "Your
     school", passed rows muted with `.badge` "Passed", optional note as `.source-note`.
   - `deadlines` → compact list or table (type | date), passed dates muted + "Passed" badge,
     cycle in the header ("Fall 2027"), labeled Save button, note "Confirm on the school's
     admissions site".
4. Sign-in hint for hearts (`.sign-in-hint`, hidden when `body.signed-in`).
5. Source → `.source-note` with the database icon.
6. Disclaimer (12px muted) — keep the exact sentence.
7. Votes: "Was this helpful?" + two 36px round `.icon-btn`-style buttons with thumbs icons
   (keep `aria-label`s), thanks state in `--positive`.

**Quick replies** under an AI bubble: row of `.chip`s (wrap). **Clarifying questions** are AI
bubbles followed by quick replies. **Cannot-answer fallback** (`renderFallback`): AI bubble,
then a `.surface-card` with the school's 4 `.stat-tile`s, "Full profile" (`.btn-secondary
.btn-sm`) and "Official website" (external icon), then "Questions I can answer" chips.

**Limit reached** (`kind: "limit"`): centered `.surface-card` with `.icon-tile.accent` (moon
icon, no emoji), `.title-2` "That's today's free questions", reset time in bold, what still
works (links), the Free vs Pro table as `.data-table` (Pro column `--positive`), primary
`.upgrade-cta` (or `.coming-soon`), fine print. Busy variant (`usage.reason === "busy"`): same
card, hourglass icon, sign-up button when signed out. **Support** (`kind: "support"`):
`.callout.info`-style card, calm, the three resources as a list with tappable tel/sms links,
no marketing.

**Loading:** AI bubble with three dots + status line (announced), then a skeleton card made
of `.skeleton-block`s with the final card's padding (summary 2 lines, 3 tiles 64px).
**Errors:** `.callout.danger` + "Try again" `.chip` (keep `data-question`).
**Saved view (#saved):** page title `.title-1` "My schools", count, actions
(`.btn-secondary`), school cards per the system's school-card spec, notes as
`.callout.note`-styled blocks with edit/delete `.link-btn`s, checklist as `<details>` with a
progress `.badge`, empty state `.empty-panel` with heart icon.

Mobile: composer stays pinned, thread padding-bottom = composer height + 24px, tables scroll
inside their wrapper, stat tiles 2 per row, chips wrap, header menu button (already there).

---

## B. Lists (`frontend/lists.html`) and school profiles (`frontend/school.html`) — designer B

### Lists
**Hooks:** ids `signed-out signed-in main signin-card signin-title no-auth form-title list-form
sat sat-help sat-error act act-help act-error intended_major major-help intended_major-error
home_zip zip-help home_zip-error max_distance_miles distance-help max_distance_miles-error states
states-help states-error family_income income-help family_income-error budget budget-help
budget-error more-options ownership size home_state home-state-help home_state-error
per-category-field per_category test_optional form-error build-btn plan-line results
list-upgrade-cta results-title`; every input keeps its `<label for>`; the strings the test
checks ("Build a school list", "acceptance rate only", "Placed by acceptance rate only",
`net_price_is_estimate`, `data.notes`, `data.upgrade`, `data.available`, `res.status === 401/422/400`,
`saveButton(s.id`, `toggleSave(`, `age_check`).

**Layout (desktop):** two columns at ≥1080px: left sticky form panel (380px,
`.surface-card`, sections "Scores", "Interests and location", "Cost", "More options" as a
`<details>`), right results. Below 1080px: form first, results after. Page head: `.title-1`
"Build a school list" + lead + three `.badge`s explaining Reach/Match/Safety.
**Fields:** `.field` pattern, 2-up grid inside the panel on desktop, 1-up on phones; help text
always visible; errors in `.field-error` and `aria-invalid`; `#form-error` as
`.callout.danger` at the top. Submit `.btn.btn-primary.btn-block.btn-lg` "Build my list" with
spinner state. `#plan-line` muted under it.
**Results:** three groups (Reach plum dot, Match spruce, Safety indigo) each with header (name,
count `.badge`, one-line description) and a grid of school cards (system spec: name link,
place, 4 tiles — acceptance, net price (+ "estimate" badge when `net_price_is_estimate`),
graduation, earnings — reasons list with check icons, basis line "Placed by acceptance rate
only" as `.callout.note` when the basis says so, labeled heart). Notes → `.callout.note`;
rules → `<details>` "How we placed these schools". Upgrade box (`data.upgrade`) →
`.surface-card` with `.icon-tile.accent` and `.upgrade-cta`. Empty group → `.empty-panel`
(small). Signed-out → `#signin-card` as a centered `.surface-card` with lock icon and primary
"Create a free account" (`data-auth="signup"`). Loading: skeleton cards.

### School profile
**Hooks:** ids `signed-out signed-in sr-status profile add-calendar review-form review-text
delete-review cancel-review reviews write-review review-form-slot fit edit-profile fit-body
profile-form checklist add-item-form`; text "Our own formula, not an official ranking.";
keep the exact line `<title>School profile · CollegeCopilot</title>`: `school_page` in
backend/main.py replaces it with the school's title, description and og tags.
**Layout:** full-width hero (photo with ink gradient overlay from bottom, 320px desktop /
220px phone, `--r-xl`) with white serif `h1` school name, place · type · size line, photo
credit below in 12px muted. Action row: labeled Save, Official website (external icon),
Compare, Similar schools as `.btn-secondary.btn-sm`. Designation badges (`.badge.primary`).
Sticky in-page section nav (chips: Overview, Cost, Admissions, Outcomes, Majors, Safety,
Reviews) under the header at ≥960px. Two-column at ≥1080px: main content (8 cols) + side
column (4 cols) with the CollegeCopilot Score card, "Why this school?" (Pro) and checklist.
**Sections** as `.surface-card`s with `.title-2` heads: Key stats (`.stat-grid`), Cost (net
price by income as `.rank-bars` with income labels, like the landing preview), Admissions
(acceptance, SAT/ACT 25th–75th as a range bar: track + filled segment between percentiles,
labels at both ends; test policy badge), Outcomes (graduation, retention, earnings tiles),
Majors (searchable list, chips per level), Campus safety (`.data-table`), Deadlines (as in
chat), Reviews (stars as accessible text "4 out of 5", locked beyond the free count via
`.locked-feature`). Score card: ring + 4 component `.rank-row`s + the formula note.
Every section ends with `.source-note` using the data year from the API (`data_years`).

---

## C. Compare, pricing, legal, 404, dialogs and admin — designer C

### Compare (`frontend/compare.html`)
**Hooks:** ids `signed-out signed-in main pick-title pick-count picked search results pro-limit
favorites-box comparison`; `row.note` (test); best/worst tags; limits from the plan.
**Layout:** `.title-1` "Compare schools" + lead. Picker `.surface-card` (max 760px): picked
schools as removable `.chip`s (x icon, `aria-label="Remove …"`), `#pick-count` badge
"2 of 3", search `.input` with icon and a results listbox (`role="listbox"`, options 44px,
arrow-key support optional), saved favorites as `.chip`s. `#pro-limit` → `.locked-feature`.
**Comparison:** `.table-scroll > .data-table` with sticky first column (measure + its note as
12px muted under the label) and sticky header row with school names (link + heart); `td.best`
+ "Best" badge, `td.worst` + "Lowest" word; legend under the table explaining the marks;
`.source-note` with years. On phones: stacked cards per measure (measure title, then one row
per school with value and badge) instead of a wide table.

### Pricing (`frontend/pricing.html`)
**Hooks:** ids `signed-out signed-in main success-banner cancel-banner free-title free-cta
pro-title pro-consent pro-age pro-cta pro-status pro-links manage-billing cancel-sub`;
`data-plan-value` and `data-pro-price` spans (test); `terms-check`/`pro-consent` checkbox
logic; `setUpgradeCta` coming-soon state. The pricing meta must not hard-code a price.
**Layout:** reuse the landing pricing cards exactly (`.price-card`, `.price-card.pro`, ribbon
"For serious searchers", serif price, check/lock lists), then a full comparison
`.data-table` (Feature | Free | Pro, check icons with sr-only "Included"/"Not included"),
then FAQ `<details>` in the landing style, then the trust line (Stripe, cancel anytime,
privacy). Banners → `.callout.success` / `.callout.info`. Pro consent (13–17 parent
checkbox) stays above the button with clear copy.

### Privacy and terms (`privacy.html`, `terms.html`)
`.container-narrow`, no card around the text: serif `h1` (`.legal h2` style moved to h1),
"Last updated" muted, the summary in `.legal .summary-box`, an "On this page" list of anchor
links at ≥960px in a sticky left rail, body 17px/1.7 `--text-body`, `h2` sections 22px sans 650.
Keep every sentence (lawyer review pending); tests check privacy text. Support email stays
`support@collegecopilot.com` (the server swaps it for SUPPORT_EMAIL). Unlike the footer, the legal
contact lines are not hidden when SUPPORT_EMAIL is unset (production sets it).

### 404 (`404.html`)
Centered, no card: a quiet illustration made from the logo bars (one bar missing), serif
`.title-1` "We couldn't find that page", one sentence, primary "Ask a question" + secondary
"Go to the home page", plus a small search box posting to `/chat?q=`. Keep `id="main"`.

### Dialogs (rendered by `static/auth.js`)
Done (phase 3): see DESIGN_SYSTEM.md, Dialogs. Ids unchanged, except the guardian and terms
checkboxes now sit inside `.check-field` wrappers that carry `guardian-check`, `terms-check` and
`consent-guardian-check`. Original brief, for reference:
`auth-dialog` (tabs, age question first, under-13 block, guardian and terms checkboxes,
Google button, forgot password), `upgrade-dialog` (Pro badge title, check list, CTA,
"Not now"), `consent-dialog`, `delete-dialog` (type DELETE, red button, "Keep my account"),
`recovery-dialog`. Add: focus return to the trigger on close, `aria-describedby` for
reasons, inline field errors. Do not change any logic around `age-group`, `guardian-agree`,
`terms-agree`, `consent-*`, `delete-*`.

### Admin (`backend/admin_page.py` and the sign-in form in `backend/admin_auth.py`)
Internal tool, desktop first. Link `/static/common.css` in the head and replace the inline
`:root` palette with the system tokens (`--bg-page`, `--text-strong`, `--primary`,
`--negative`, `--positive`). Header: brand mark + "Admin" badge + sign-out button
(`.btn-secondary.btn-sm`). Tiles → `.stat-grid > .stat-tile` (keep the up/down color with a
word). Sections → `.surface-card` with `.title-3`. Tables → `.table-scroll > .data-table`.
Kind pills → `.badge` (+ `.negative` for error/cannot_answer/no_results/hidden, `.accent` for
pending). Action buttons → `.btn.btn-sm` (`.btn-secondary`; "Hide" uses `.btn-danger`).
Keep every form's method, action, hidden `csrf` input and the doubled braces `{{ }}` in the
Python format string.

---

## W. Professional workspace (`frontend/workspace.html`, `static/workspace.css`, `static/workspace.js`)
For consultants and counselors on the Professional plan (or its 14-day trial). Nav tab "Students" appears only when
`/api/subscription` returns `workspace.allowed`. Desktop and phone layouts both matter (counselors check on phones).
- **No access:** upsell, not a wall of text. Hero (eyebrow, title, one sentence), a preview frame drawn from the real
  components with a caption saying it's an illustration with sample initials, three feature cards, "Start 14-day trial"
  (adults only) and "$99/month" fine print. Trial ended: status note with the date folders are kept until, plus
  "Delete all student folders".
- **Dashboard:** `.stat-grid` (active students, schools on lists, deadlines in 30 days, lists needing a look); students
  table with sort buttons in the headers (`aria-sort`), search and a show filter; on phones rows become cards with
  labels. Deadlines panel with chips (next 30 days / all upcoming / recently passed); passed deadlines are muted and
  say "Passed". Activity log in a `<details>`.
- **Student folder:** breadcrumb back, class-year eyebrow, name as title, fact chips, actions (Family report, Edit,
  More: archive/delete). School list (combobox search, suggest panel using the list builder rules), health check
  (`renderHealthCheck`), notes, family report links (copy, turn off).
- **Forms:** first name or initials with helper text naming what never goes in; every other field optional;
  errors inline under the field (server returns `field`).
- Screenshots: `docs/design/screenshots/workspace-*.png` (1440 and 390, light and dark).

---

## Open items for later roles
- The link preview image is redrawn (phase 3, source `docs/design/og-image.html`).
- Every page is on the design system (phase 2 and 3). Owner-facing before/after screenshots:
  `docs/design/review/`.
- Terms still say "$9" and "10 AI questions" in the legal text (lawyer review).


## Home v2 (/) and For families (/for-families), 2026-12-27

Files: `frontend/landing.html`, `frontend/for-families.html`, shared styles `frontend/static/landing.css` (tokens only),
shared script `frontend/static/pages/landing-2.js` (sign-up buttons, live counts, Pro note, scroll reveal); `landing-1.js`
still forwards signed-in visitors from / to /chat. Both pages are server-rendered with `help_page.fill_numbers`.

Home section order: hero (ask box, example chips, two audience doors: #families and #consultants, real UCLA answer) →
live proof strip (`/api/stats`: schools, deadlines, deadline_schools, cds_colleges) → capability map (Ask · Research ·
Decide · Advise, each item with a plan tag: Free, Free account, Pro, Professional, Beta) → families section (profile,
compare, list builder with Beta, My Schools + health check panels) → consultants band (ink; real workspace screenshot,
deadlines, federal warnings, family report panels) → how we check + "What we don't do" → teen privacy → pricing summary →
FAQ (support-email markers kept) → split final call to action.

Rules for the product panels (`figure.panel`, `role="img"` with a full text `aria-label`; inner markup `aria-hidden`):
- Values come from the database with source and year in the panel footer. The My Schools panel is the real output of
  `list_health.check()` for a sample student (family income $48k-75k, budget $9,000, checked 2026-12-27).
- The list builder panel stays labelled Beta until the rebuild passes the expert bar (docs/counseling).
- No testimonials, user counts, logos, "% chance" or the CollegeCopilot Score on either page.

Hooks: `data-plan-value`, `data-fact`, `data-stat`, `data-pro-price`, `data-price="professional.month"` (live from
/api/subscription). `data-price="pro.season"` ($79) and `data-price="professional.founding"` ($39) are ready for the plans
engineer: auth.js fills them once /api/subscription returns those prices; until then the written values show.
