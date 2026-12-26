# CollegeCopilot design system

Version 1.0, December 2026. Source of truth for every page. Code lives in
`frontend/static/common.css` (tokens and shared components) and the shared parts in
`frontend/partials/`. Page specs: [PAGE_SPECS.md](PAGE_SPECS.md).

## 1. Brand

**Who it is for.** High-school students, their parents and school counselors, making a big,
stressful, expensive decision.

**Idea: "the calm ledger".** CollegeCopilot should feel like a well-edited reference book that
answers back: warm paper, deep ink, one confident green, and numbers set like a good newspaper
sets them. Calm, never hyped. Premium through restraint, not decoration.

Principles, in priority order:

1. **Facts first.** Numbers are the hero. Every number has a label, a unit, a year and a source
   nearby. Nothing on screen is invented, including on marketing pages: examples use real values
   from the database, and claims must be true today.
2. **Calm.** One primary action per view. Generous space. No countdowns, no fake urgency, no
   confetti. Motion only explains what changed.
3. **Plain words.** Written for a 15-year-old and a tired parent. Short sentences, no jargon
   (say "net price after grants", not "COA less gift aid").
4. **Honest about gaps.** Missing data says "Not reported". Estimates say they are estimates.
   Limits and Pro features are explained, never hidden.
5. **Everyone can use it.** WCAG 2.2 AA is the floor, phones are the main device.

**Brand mark.** A spruce rounded square with three rising white bars and a marigold dot (a data
chart that reaches a destination). Wordmark: "College" in ink + "Copilot" in spruce, serif
600. Markup:

```html
<a href="/" class="brand" aria-label="CollegeCopilot home">
  <svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect class="logo-bg" width="32" height="32" rx="9"/><path class="logo-bars" d="M9 23v-4.5M14.5 23v-7.5M20 23v-10.5" fill="none" stroke-width="3" stroke-linecap="round"/><circle class="logo-dot" cx="24.25" cy="8.25" r="2.75"/></svg>
  <span class="brand-name">College<span class="accent">Copilot</span></span>
</a>
```

Never recolor the mark outside the tokens, never put it on a busy photo, keep 8px clear space.
`og-image.png` (1200×630 link preview) is rendered from `docs/design/og-image.html` with headless
Chrome; edit the HTML and re-render, never paint over the PNG.

## 2. Voice and microcopy

- Sentence case everywhere ("Build a school list", not "Build A School List"). No ALL CAPS
  except the `.eyebrow` style (letter-spaced, 12px).
- Talk to the reader as "you"; the product is "we" only when it acts ("We couldn't connect").
- Lead with the answer, then the context: "UCLA's graduation rate is 92.6%." not "Here is…".
- Buttons are verbs that say what happens: "Ask", "Build my list", "Save", "Compare 3 schools",
  "Create a free account". Never "Submit", "Click here", "OK" (except closing a notice).
- Errors: what happened + what to do, no blame, no codes: "We couldn't connect. Check your
  internet connection and try again."
- Empty states: one sentence on why it's empty + one action ("No saved schools yet. Tap the
  heart on any school to save it.").
- Limits: state the number and when it resets ("10 of 10 free questions left today").
- Numbers: see 8.4. Money "$12,548", percent "92.6%", ranges with an en dash "$48k–75k".
- Never: exclamation marks in errors, emoji as the only carrier of meaning, "AI-powered"
  hype, superlatives we can't prove ("best", "#1"), invented testimonials or user counts.
- Required disclaimers stay short: "AI-written summary of public data. Check important details
  with each school." and "Our own formula, not an official ranking." for the CollegeCopilot Score.

## 3. Color

Use **semantic tokens only** in page code. Raw palette (`--c-*`) exists to define them. No new
hex values in pages; if a token is missing, add it here first.

### 3.1 Light (default)

| Token | Value | Use | Contrast |
|---|---|---|---|
| `--bg-page` | #f7f5f0 paper | page background | |
| `--bg-surface` | #ffffff | cards, inputs, dialogs | |
| `--bg-sunken` | #efebe3 | stat tiles, table heads, hover | |
| `--bg-inverse` | #13212c ink | footer, trust band | |
| `--text-strong` | #13212c | headings, numbers, body on cards | 15.0:1 page, 16.4:1 surface |
| `--text-body` | #3a4752 | paragraphs | 8.8:1 page, 9.5:1 surface |
| `--text-muted` | #5b6670 | labels, captions, sources | 5.4:1 page, 5.9:1 surface, 4.9:1 sunken |
| `--text-subtle` | #7a848c | decorative icons, 18px+ text only | 3.8:1 (not for body text) |
| `--text-link` | #08574c | inline links | 7.5:1 page, 8.5:1 surface |
| `--primary` | #0b6b5d spruce | primary buttons, active nav, bars | white text 6.4:1; 6.4:1 vs surface |
| `--primary-hover` | #08574c | hover/pressed | white text 8.5:1 |
| `--primary-soft` / `--primary-text` | #e3f1ee / #075a4e | selected chips, active nav | 7.0:1 |
| `--accent` | #e9a23b marigold | fills only (ribbon, Pro badge, logo dot) | ink text on it 7.6:1 |
| `--accent-soft` / `--accent-text` | #fbf0dc / #8a5300 | notes, Upgrade button | 5.6:1 |
| `--positive` / `--positive-soft` | #1c7342 / #e4f3ea | "Best", success | 5.9:1 surface, 5.1:1 on soft |
| `--negative` / `--negative-soft` | #b3362c / #fbe9e7 | errors, "worst", delete | 6.0:1 surface, 5.2:1 on soft; white on it 6.0:1 |
| `--info` / `--info-soft` | #2d5bb8 / #e7eefb | neutral notices | 6.4:1 surface, 5.5:1 on soft |
| `--border` | #e3ded3 | card edges, dividers (decorative) | |
| `--border-strong` | #d3ccbf | secondary buttons, chips | |
| `--border-control` | #857e70 | input borders (needs 3:1) | 4.0:1 surface, 3.7:1 page |
| `--focus-ring` | #0b6b5d | 3px focus outline | 5.9:1 page, 6.4:1 surface |

Ratios are WCAG 2.x relative-luminance contrast, computed from the hex values.

### 3.2 Dark

Dark tokens apply only on pages whose body has `class="theme-auto"` and whose styles use
tokens everywhere (today: the landing page). A page opts in once it has no hard-coded colors.

| Token | Value | Contrast |
|---|---|---|
| `--bg-page` / `--bg-surface` / `--bg-sunken` | #0c151c / #121e27 / #18262f | |
| `--text-strong` | #e9eef0 | 15.8:1 page, 14.5:1 surface |
| `--text-body` | #c5d0d5 | 10.8:1 surface |
| `--text-muted` | #9aabb3 | 7.8:1 page, 7.1:1 surface, 6.5:1 sunken |
| `--primary` | #3fc1aa (text on it #0c151c) | 8.3:1; 7.6:1 vs surface |
| `--primary-text` / `--text-link` | #6fdcc7 / #5fd3be | 10.3:1 / 9.3:1 surface |
| `--accent-text` | #f3c273 | 10.3:1 surface |
| `--positive` / `--negative` / `--info` | #5bc98a / #f08a80 / #8fb2f5 | 8.2 / 7.0 / 7.9:1 surface |
| `--border-control` | #5a6c76 | 3.1:1 surface |

On the ink footer/trust band (both modes): white 16.4:1, `--text-muted-on-inverse` #a9b4bc
7.8:1, teal #5fd3be 9.0:1.

### 3.3 Rules

- Spruce is the only action color. One filled primary button per view region.
- Marigold is a highlight, never text on white. Use `--accent-text` for amber words.
- Red is only for errors, destructive actions and "worst" values. Green only for success and
  "best" values. Never rely on color alone: add a word ("Best", "Passed") or an icon.
- Saved-heart red is `--heart` (#c2264b, 5.7:1 on white; #f2879f in dark), used only for the heart;
  `--heart-text` for the words on a saved button. Text on red buttons is `--text-on-negative`
  (white in light, ink in dark, where red is light).

## 4. Typography

No web fonts: the CSP allows fonts only from our own origin, and system fonts cost 0 bytes and
cause no layout shift. The pairing is chosen to look distinctive on Apple devices (most of the
audience) and still good elsewhere.

| Role | Token | Stack |
|---|---|---|
| Display and headings (serif) | `--font-serif` | Iowan Old Style, Charter, Bitstream Charter, Sitka Text, Cambria, Georgia |
| UI and body (sans) | `--font-sans` | system-ui, -apple-system, Segoe UI Variable, Segoe UI, Roboto, Helvetica Neue, Arial |
| Code, IDs | `--font-mono` | ui-monospace, SF Mono, Menlo, Consolas |

If we later self-host fonts, put WOFF2 files and their OFL license in `frontend/static/fonts/`,
add `font-display: swap` and size-adjusted fallbacks; no CSP change is needed (`default-src 'self'`).

Scale (16px base, rem):

| Class / token | Size | Weight | Line height | Use |
|---|---|---|---|---|
| `.display` (`--fs-display`) | clamp 38 → 54px | serif 600 | 1.04 | landing hero only |
| `.title-1` | clamp 32 → 46px | serif 600 | 1.1 | section and page titles (h1/h2) |
| `.title-2` (`--fs-2xl`) | 24px | sans 650 | 1.25 | card group titles |
| `.title-3` (`--fs-lg`) | 18px | sans 650 | 1.35 | card titles |
| `.lead` (`--fs-lg`) | 18px | 400 | 1.6 | intro paragraphs |
| body (`--fs-md`) | 16px | 400 | 1.6 | text |
| `--fs-sm` | 14px | 400–600 | 1.5 | UI, tables, chips |
| `--fs-xs` / `.eyebrow` | 12px | 600–700 | 1.5 | labels, sources, eyebrows |

Rules: max 70 characters per line for paragraphs; `text-wrap: balance` on headings;
numbers in data always `font-variant-numeric: tabular-nums` (class `.num`); the serif is for
headings and big hero/proof numbers only, never for table numbers; minimum text size 12px,
form inputs 16px (prevents iOS zoom).

## 5. Spacing, radius, elevation

Spacing is a 4pt scale: `--sp-1` 4, `-2` 8, `-3` 12, `-4` 16, `-5` 20, `-6` 24, `-8` 32,
`-10` 40, `-12` 48, `-16` 64, `-20` 80, `-24` 96, `-32` 128 (px). Inside components use 4–24;
between components 24–48; between page sections `.section` (64 → 112px fluid).

Radius: `--r-xs` 4 (bars, tiny tags), `--r-sm` 8 (small buttons, rows), `--r-md` 12 (buttons,
inputs, tiles), `--r-lg` 16 (cards), `--r-xl` 24 (feature tiles, dialogs, hero frame),
`--r-pill` (chips, badges, nav items).

Elevation (shadows are tinted with ink, never pure black):
`--shadow-1` resting cards and buttons; `--shadow-2` hover, search box; `--shadow-3` menus,
popovers, toasts, Pro card; `--shadow-4` dialogs and the hero preview. Prefer borders over
shadows for flat content; at most one raised layer per view.

## 6. Grid and breakpoints

- Container `.container`: max 1200px, side padding `--gutter` (16 → 32px fluid).
  Reading width `.container-narrow`: 760px (legal pages, chat thread).
- 12-column mental model; common splits 6/6, 7/5, 4/4/4, bento 6 columns (4+2, 2+2+2).
- Breakpoints (use these numbers in media queries, max-width):
  **380** small phone, **640** phone, **860** navigation collapses to the menu button,
  **960** two-column sections stack, **1080** bento reflows. Design mobile first at 390px.
- Header height `--header-h`: 64px desktop, 58px at ≤860px.

## 7. Iconography

Inline SVG only (no icon fonts, no external sprites). 24×24 grid, 1.75px stroke, round caps and
joins, `fill: none`, `stroke: currentColor`. Use the `.icon` class (20px), `.icon-sm` (16px),
`.icon-lg` (24px). Decorative icons get `aria-hidden="true"`; an icon-only button needs an
`aria-label`. Put icons in `.icon-tile` (44px rounded square, primary-soft or accent-soft) for
feature lists. Emoji are allowed only as friendly accents next to text (onboarding roles), never
as the only label. The set in use (copy from `landing.html` or `auth.js` NAV_ICONS): search,
arrow, check, chat bubble, list, scale (compare), heart, tag (pricing), database (source),
chart, calendar, layers, building, graduation cap, house, clipboard, shield, lock, eye-off,
trash, info, plus, menu, close, bolt (upgrade), thumbs up/down.

## 8. Data visualization

The product is data. Every chart follows these rules.

### 8.1 Stat tiles (`.stat-grid > .stat-tile`)
Label on top (`.stat-label`, 12px muted), value below (`.stat-value`, 26px tabular, 650),
optional `.stat-context` (year, "estimate", comparison). Grid auto-fills 156px minimum; 2 per
row on phones. Missing value: `.stat-value.missing` with the text "Not reported". Never color a
value red/green unless it's a comparison with a stated "better" direction.

### 8.2 Ranked bars (`.rank-bars > .rank-row`)
One series, horizontal, sorted in the ranking's order, bars start at zero, value printed at the
end of every bar (no axis needed), name column truncates with ellipsis and has a `title`.
Max 25 rows. Fill `--viz-1`; a reference school (the user's) uses `.is-reference` (marigold).
Track `--viz-track`. Row is clickable only when the name is a link to the school.

### 8.3 Tables (`.table-scroll > table.data-table`)
Sticky header on `--bg-sunken`; numeric columns right-aligned with `.num` on th and td; first
column (school name) wraps, others don't; horizontal scroll inside the wrapper on phones.
Comparisons: `td.best` (green text + "Best" `.badge.positive`), `td.worst` (red text + word),
`tr.is-reference` for "Your school". Missing cells `.missing` "Not reported". Max height 440px
with internal scroll for long tables.

### 8.4 Number formatting
Money: "$12,548" (no cents; "$48k" only in range labels). Percent: one decimal "92.6%" (rates
come as 0–1 and are formatted by the server/presentation code, never by the model). Counts:
thousands separator "6,273". Years: "2024-25" for academic years. Dates: "Nov 1, 2026";
drop the year when it's the current cycle in compact lists. Ranges: en dash. Units always
visible (per year, after grants, 10 years after starting college).

### 8.5 Charts beyond bars
Use bars for ranking and comparison, a simple line for trends over years (mark missing years as
a gap, never interpolate), and nothing else (no pie, donut, 3D, dual axes). Series colors in
order `--viz-1` spruce, `--viz-2` indigo, `--viz-3` amber, `--viz-4` plum (all ≥3.6:1 on white;
dark mode values ≥6.2:1). Max 4 series; label lines directly instead of a legend when possible.

### 8.6 Sources and footnotes
Every block of numbers ends with `.source-note` (database icon + "Source: U.S. Department of
Education, College Scorecard, 2024-25"). Notes that change how to read a number use
`.callout.note` ("Net price is cost after grants for students who get federal aid").
Estimates are labeled "estimate" next to the value, not only in a footnote.

## 9. Components

All live in `common.css`. Class names are the contract; pages must not restyle them except
for layout (margin, grid placement).

**Buttons** `.btn` + one of `.btn-primary` (filled spruce), `.btn-secondary` (white, strong
border), `.btn-ghost` (text), `.btn-accent` (marigold, Pro only), `.btn-inverse` (white on
dark/brand), `.btn-danger`; sizes `.btn-sm` (36px), default (44px), `.btn-lg` (52px);
`.btn-block` full width; `.icon-btn` 44×44 icon-only (needs aria-label). States: hover darkens,
active nudges 1px, focus ring, disabled 50% opacity + not-allowed. A bare `<button>` still looks
primary for old pages; new code always uses `.btn`. Loading: keep width, swap label to
"Saving…" and set `disabled` + `aria-busy="true"`.

**Inputs** `.field` wraps `label` + `.input`/`.select`/`.textarea` + `.field-help` +
`.field-error`. 44px min height, 16px text, `--border-control`, spruce focus with 3px soft
halo, `aria-invalid="true"` turns red. Every input has a visible label (placeholder is an
example, never the label). Mark optional fields "(optional)", not required ones.

**Selects** native `<select class="select">` with the custom chevron. **Checkboxes/radios**
native with `accent-color`, 20px, label clickable, 44px row height.

**Chips** `.chip` (pill, 36px): suggestions, quick replies, filters. Selected:
`aria-pressed="true"` or `.is-selected`. **Badges** `.badge` (+ `.primary`, `.accent`,
`.positive`, `.negative`, `.outline`): short status words ("Best", "Passed", "Estimate").
`.pro-badge` for PRO.

**Cards** `.surface-card` (16px radius, border, shadow-1, 24px padding), `.interactive` for
clickable cards (lift on hover). Data blocks inside: `.stat-grid`, `.rank-bars`,
`.table-scroll`, `.source-note`, `.callout`.

**School card** (lists, saved, search results): `.surface-card` containing, in order: name
(`.title-3`, link to /school/{id}), place line (city, state · type, muted), up to 4
`.stat-tile`s (acceptance, net price, graduation, earnings), reasons as a short list, footer
row with `.save-btn.labeled` and secondary actions. Category tag (Reach/Match/Safety) as a
`.badge` using viz-4/viz-1/viz-2 dots.

**Navigation** header markup is the same on every page:
`header > .header-inner > a.brand + nav(.app-nav|.site-nav) + .account`. `auth.js` renders
`.app-nav` on app pages (Ask, Lists, Compare, My Schools, Pricing) and the menu button
`#nav-toggle` on every page that has a nav. At ≤860px the nav becomes a sheet under the header
(52px rows with icons, Esc and outside click close it, focus moves to the first link).
Active item: `.active` + `aria-current="page"`.

**Footer** one partial, `frontend/partials/site-footer.html`, included with
`<!--#include site-footer-->` (the server swaps it in, see `_page_html` in backend/main.py).
Not used on chat (the composer is its footer).

**Dialogs** native `<dialog class="auth">` (or `.modal`): 440px wide, 24px radius, serif
title with an optional 44px `.auth-mark` icon tile (`.danger`, `.accent`), SVG close button top
right (44px, aria-label "Close"), `--scrim` backdrop with blur, Esc closes (except the consent
dialog). At ≤640px a dialog is a bottom sheet (full width, rounded top, grab handle). Open with
`showDialog(dialog)` from auth.js so focus returns to the opener on close (or to the account / menu
button when the opener was in a menu that closed). The dialog's reason paragraph is wired with
`aria-describedby`. Field errors are `.field-error` elements under the field, named in the field's
`aria-describedby` (id ending in `-error`), shown with `fieldError(field, text)` which also sets
`aria-invalid`; `.auth-message` is only for server answers. One primary action, full width; secondary
actions sit in `.auth-actions`. Never use the browser's `confirm()`: `await confirmDialog({title,
message, confirmLabel, danger})` returns true on yes and focuses Cancel first when `danger`.

**Toasts** `showToast(text)` from auth.js: ink pill bottom center, auto-hides, `role="status"`
behaviour via the live text. Short, no actions.

**Empty / loading / error** `.empty-panel` (dashed border, title, one sentence, one action);
`.error-panel` variant; skeletons with `.skeleton-block` shaped like the content that will load
(same height, so nothing jumps); `.spinner` only inside buttons. Loading text advances in
steps ("Searching college data…") and is announced politely.

**Callouts** `.callout` + `.note` (amber), `.info`, `.success`, `.danger`, with an icon.

**Locked features** `.locked-feature` (dashed, lock, one-line value, "Upgrade" link) and
`.upgrade-cta` / `.upgrade-cta.coming-soon` (payments off).

## 10. Motion

Durations `--dur-1` 120ms (hover, color), `--dur-2` 200ms (menus, chips), `--dur-3` 320ms
(dialogs, sheets, toasts), `--dur-4` 560ms (hero reveal). Easing `--ease-out` for entering,
`--ease-in-out` for moving. Animate only opacity and transform (bars grow with
`transform: scaleX`), never layout properties. No looping animation except loading
indicators and the typing caret. `prefers-reduced-motion: reduce` removes all animation and
delays (global rule in common.css); content must be complete without it.

## 11. Accessibility (WCAG 2.2 AA)

- Contrast: text 4.5:1 (3:1 for 24px+ or 19px bold), UI parts and chart marks 3:1 (section 3).
- Focus: 3px `--focus-ring` outline, 2px offset, on every interactive element (2.4.7, 2.4.11,
  2.4.13); never `outline: none` without a replacement. Sticky header must not cover focused
  items (use `scroll-margin-top: calc(var(--header-h) + 16px)` on anchors).
- Targets: 44×44px for primary controls; inline links and hearts at least 24×24 with spacing
  (2.5.8). Chips 36px tall with 8px gaps.
- Keyboard: everything reachable in visual order, Esc closes menus/dialogs, Enter submits,
  arrow keys not required. Skip link first on every page.
- Screen readers: one `h1` per page, ordered headings, landmarks (header, nav, main, footer),
  labels on every field, `aria-live="polite"` status for answers and errors, charts have a text
  equivalent (values are printed; the section has `aria-label` "…chart"), decorative SVG
  `aria-hidden`, icon buttons labeled, `aria-pressed` on toggles (hearts, chips),
  `aria-expanded` on disclosure buttons.
- Forms: errors in text next to the field and summarized at the top on submit; never only red.
- Zoom and reflow: works at 320px width and 200% text without horizontal scrolling (tables
  scroll inside their own wrapper).
- Language: `<html lang="en">`; plain language (grade 8).

## 12. Performance

- No frameworks, no CSS preprocessors, no web fonts. Pages are static HTML plus one shared CSS
  and `auth.js`; page scripts inline.
- Budgets: common.css ≤ 50 KB raw / 12 KB gzip; page inline CSS ≤ 25 KB; total JS we ship ≤
  60 KB (supabase-js excluded); LCP < 2.0s on 4G mid phone; CLS < 0.05; INP < 200ms.
- No layout shift: reserve space for async content (skeletons with final height; numbers
  rendered server-side or with fixed-width fallbacks like the landing counts), images get
  width/height or aspect-ratio, never insert banners above content after load.
- SVG inline for icons; photos lazy-load below the fold (`loading="lazy"`, `decoding="async"`).
- Respect the CSP: scripts from self and jsDelivr only, styles self/inline, images self, data:,
  Wikimedia and Google avatars.
