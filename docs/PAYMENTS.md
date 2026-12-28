# Payments (Stripe) - owner guide

Plain steps for turning on paid plans. You (the owner) do the Stripe account parts yourself: Claude never enters
business, bank, tax or identity details, and never sees your keys. Everything below starts in **test mode** (fake money,
test cards). Switch to live only after the whole checklist in section 6 passes.

## 1. What customers can buy

| Plan | Price | Limits (already built) | Notes |
|---|---|---|---|
| Free | $0 | 10 AI questions a day, 150 a month | no card |
| Pro (families) | **$14.99 / month** or **$79 season pass** | 60 a day, 800 a month | season pass = one payment for 12 months, no auto-renew |
| Professional | **$49 / month**; **$39 / month for the first 50 consultants** (founding price, 12 months) | 200 a day, 2,000 a month + student workspace | **14-day free trial**; the in-app trial needs no card |
| Professional yearly | not offered yet | | supported in code; suggested **$490 / year**. Leave `STRIPE_PROFESSIONAL_YEARLY_PRICE_ID` empty until you decide |

Owner decision 2026-12-27; these replace the old $29.99 / $199 / $99 prices.

- **Season pass:** Stripe Checkout in payment mode (not a subscription). The `checkout.session.completed` webhook sets
  `season_pass_until` to 12 months after payment; nothing renews. Buying again extends from the current end. A full
  refund, dispute or fraud warning on that payment ends it at once.
- **Founding price:** a Stripe coupon (`collegecopilot_founding`: $10 off, 12 months, max 50 redemptions, Professional
  only) added at checkout while the app's own counter (`founding_subscribers`) is under 50. The pricing page shows
  "Founding price for the first 50 consultants" and the places left only when Stripe is connected (the count is
  exact then).
- **Payments off (no `STRIPE_SECRET_KEY`):** upgrade buttons say "Notify me when paid plans open". This sets a flag
  and the plan of interest on the signed-in adult's account (no new email collected). Counts by plan are on /admin.

- Only adults can buy (the sign-up age answer "18 or older"). Students under 18 see "Ask a parent or guardian".
- One free trial per account. Someone who already used the 14-day workspace trial gets no second trial at checkout; if
  their workspace trial is still running (2+ days left), the paid trial simply ends on the same day.
- Receipts and invoices come from Stripe by email. Customers manage everything (card, invoices, monthly/yearly,
  Pro/Professional, cancel) in the **Stripe Customer Portal** via "Manage billing" in the account menu.
- Payment failed on renewal: the plan stays on for **7 days** while Stripe retries the card, then drops to Free.
- Cancel: the plan stays on until the end of the paid period. Full refund, dispute or fraud warning: plan ends at once.

## 2. Create the Stripe account (you, about 20 minutes)

1. Go to https://dashboard.stripe.com/register and sign up with the business email. Turn on two-step sign-in
   (Settings → Personal details → Two-step authentication).
2. You can stay in **test mode** (the "Test mode" switch, top right) for everything until section 7. Activating the
   account (legal name, SSN or EIN, address, **bank account for payouts**) is only needed before going live; do it
   yourself in Settings → Business.
3. Settings → Public details: business name "CollegeCopilot", support email, website
   https://collegecopilot.onrender.com, statement descriptor `COLLEGECOPILOT`.

## 3. Create the products and prices in test mode

Easiest and exact: run the setup script once (safe to run again; it never touches live data unless you add `--live`).

1. Dashboard (test mode) → Developers → API keys → reveal the **Secret key** (starts with `sk_test_`).
2. Open the project's `.env` file on your computer and add one line: `STRIPE_SECRET_KEY=sk_test_...` (paste your key).
   Never send this key in chat or email. The `.env` file is never committed.
3. In the project folder run:
   ```
   python scripts/stripe_setup.py --dry-run     # shows what it will create
   python scripts/stripe_setup.py --portal      # creates products, prices and the Customer Portal settings
   ```
   It prints lines like `STRIPE_PRO_MONTHLY_PRICE_ID=price_...`. Keep that output: you paste those ids into Render.
   The script refuses a live key unless you add `--live`.

What it creates: products "CollegeCopilot Pro" and "CollegeCopilot Professional" (tax codes SaaS personal / business
use; confirm in the Dashboard tax code picker), prices $14.99/month, $79 one-time (season pass) and $49/month (tax
added on top, "exclusive"), the founding coupon (`collegecopilot_founding`, $10 off for 12 months, 50 redemptions,
Professional only), and a Customer Portal that allows updating the card and address, invoice history, cancelling at
the end of the period (with a reason), and switching between the monthly prices with proration. No pausing. The
season pass is a one-time payment, so it is not in the portal.
Later, for yearly Professional: `python scripts/stripe_setup.py --portal --professional-yearly-cents 49000`.
Old prices are not deleted by the script; archive them in the Dashboard if you created them before.

Prefer clicking? Product catalog → Add product, with the same names, prices and these **lookup keys**:
`collegecopilot_pro_monthly`, `collegecopilot_pro_season` (one-time), `collegecopilot_professional_monthly`. Do not add
a trial on the price: the app adds the 14-day trial at checkout (so nobody gets two trials).

## 4. Stripe settings to switch on (Dashboard, test mode first)

- Settings → Billing → **Subscriptions and emails**: send emails for successful payments (receipts), failed payments,
  expiring cards, and **trial ending reminder (3 days before)**; turn on **Smart Retries** (retry for up to 1 week
  matches our 7-day grace period); after all retries fail: **cancel the subscription**.
- Settings → **Customer emails**: "Successful payments" and "Refunds" on.
- Settings → Billing → **Customer portal**: already configured by the script (`--portal`); check it shows your
  privacy and terms links.
- **Stripe Tax** (optional at launch, ~0.5% per transaction): Settings → Tax → add your head-office address, pick
  registrations (usually only your home state at first; ask a tax advisor). Then set `STRIPE_AUTOMATIC_TAX=on` on
  Render. Until then tax is not calculated.

## 5. Webhook and Render settings

1. Dashboard → Developers → **Webhooks** → Add endpoint.
   - URL: **https://collegecopilot.onrender.com/api/webhook** (the alias `/stripe/webhook` works too).
   - Events: `checkout.session.completed`, `checkout.session.async_payment_succeeded`,
     `checkout.session.async_payment_failed`, `customer.subscription.created`, `customer.subscription.updated`,
     `customer.subscription.deleted`, `customer.subscription.paused`, `customer.subscription.resumed`,
     `customer.subscription.trial_will_end`, `customer.subscription.pending_update_applied`,
     `customer.subscription.pending_update_expired`, `invoice.paid`, `invoice.payment_failed`,
     `invoice.payment_action_required`, `customer.deleted`, `charge.refunded`, `charge.dispute.created`,
     `radar.early_fraud_warning.created`.
   - After saving, reveal the **Signing secret** (`whsec_...`).
2. Recommended: Developers → API keys → **Create restricted key** (`rk_test_...`) with **Write** on Customers, Checkout
   Sessions, Subscriptions, Customer portal and Refunds (early fraud warnings are refunded automatically), and **Read**
   on Prices, Charges and Invoices; everything else None. Use it instead of the full secret key on Render (the setup
   script in section 3 needs the full secret key, on your computer only).
3. Render → collegecopilot → **Environment** → set:

| Variable | Value |
|---|---|
| `STRIPE_SECRET_KEY` | the `rk_test_...` (or `sk_test_...`) key |
| `STRIPE_WEBHOOK_SECRET` | the `whsec_...` signing secret |
| `STRIPE_PRO_MONTHLY_PRICE_ID` | from the script output |
| `STRIPE_PRO_SEASON_PRICE_ID` | from the script output (the $79 one-time price) |
| `STRIPE_FOUNDING_COUPON_ID` | from the script output (`collegecopilot_founding`) |
| `FOUNDING_LIMIT` | optional; founding places, default 50 |
| `STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID` | from the script output |
| `STRIPE_PORTAL_CONFIGURATION_ID` | from the script output (`bpc_...`) |
| `STRIPE_PROFESSIONAL_YEARLY_PRICE_ID` | leave empty for now |
| `STRIPE_AUTOMATIC_TAX` | `off` until Stripe Tax is set up, then `on` |
| `APP_URL` | already set (`https://collegecopilot.onrender.com`); checkout refuses to open without it |

`STRIPE_PUBLISHABLE_KEY` is not needed (checkout is hosted by Stripe). Old names still work but are not needed:
`STRIPE_PRICE_ID` (= Pro monthly) and `STRIPE_PROFESSIONAL_PRICE_IDS`. Save; Render redeploys. The pricing page
switches from "Payments coming soon" to real buttons as soon as `STRIPE_SECRET_KEY` is set.

## 6. Test-mode checklist (do all of it before going live)

Use any future expiry date, any 3-digit CVC and any ZIP. Cards are Stripe's published test cards.
Make a fresh test account on the site for each scenario (adult age answer).

| # | Scenario | How | Expected |
|---|---|---|---|
| 1 | Successful payment | Pricing → Upgrade to Pro (monthly), card `4242 4242 4242 4242` | back on Pricing: "Payment confirmed"; menu shows Pro · monthly; 60 questions a day; Stripe receipt email |
| 2 | Season pass | Pricing → "Buy the $79 season pass", `4242...` | Pro · season pass until a year from today; no subscription in Stripe; nothing renews |
| 3 | 3D Secure | card `4000 0025 0000 3155`, approve the popup | same as 1; failing the popup leaves you on Free |
| 4 | Declined card | `4000 0000 0000 0002` (also `4000 0000 0000 9995` insufficient funds) | Stripe shows the error on its page; you stay Free; nothing charged |
| 5 | Professional trial | Start your 14-day free trial, `4242...` | "Your free trial has started"; Students tab opens; no charge (invoice $0) |
| 6 | Trial end | Stripe Dashboard → Billing → **Test clocks**: create a customer on a test clock, subscribe, advance 14 days | trial ends, $39 charged while founding places last ($49 after), still Professional; reminder email sent 3 days before |
| 7 | Cancel | Menu → Manage billing → Cancel | plan stays until period end ("ends on ..."); after it (test clock), back to Free, Students tab gone |
| 8 | Cancel during trial | as 5, then cancel in the portal | no charge at all; workspace closes at the end of the trial |
| 9 | Plan switch | On Pro monthly: Pricing → "Switch to Professional" → confirm in the portal | plan changes within seconds; proration on the next invoice |
| 9b | Season pass refund | refund the $79 payment in full | season pass ends at once; back to Free |
| 10 | Failed renewal | subscribe on a test clock with `4000 0000 0000 0341` (attaches, later charges fail), advance one month | status past due: still on the plan for 7 days, menu says payment failed; after retries: Free |
| 11 | Refund | Dashboard → Payments → the payment → Refund (full) | plan ends at once; partial refund keeps the plan |
| 12 | Dispute | pay with `4000 0000 0000 0259` | dispute opens; subscription cancelled; answer the dispute in the Dashboard |
| 13 | Webhook replay | Developers → Webhooks → an event → Resend | processed once (no change) |
| 14 | Minor | account with age answer 13-17 | buttons say "Ask a parent or guardian"; checkout refused |
| 15 | Account deletion | delete a subscribed test account | subscription cancelled, Stripe customer deleted |
| 16 | Tax (if on) | addresses in a state where you registered vs not | tax line only where registered |

## 7. Going live

1. Activate the account (section 2.2) and switch the Dashboard to **live mode**.
2. Put the **live** secret key in `.env` temporarily and run `python scripts/stripe_setup.py --portal --live`, then
   remove the key from `.env`.
3. Repeat section 4 (settings are separate in live mode) and section 5 (new live webhook endpoint, new signing secret,
   live restricted key, live price ids) on Render.
4. Buy Pro once with your own card, check it shows Pro, then cancel and refund it in the Dashboard.

## 8. Refund policy - DRAFT, FOR LAWYER REVIEW (not published anywhere yet)

> Draft text, not legal advice. Do not put it on the site until a lawyer has reviewed it with the Terms.

- **Monthly plans (Pro monthly, Professional monthly):** you can cancel any time and keep access until the end of the
  month you paid for. If you are a first-time subscriber and ask within **7 days** of your first payment, we refund it
  in full (once per customer).
- **Season pass ($79, 12 months, one payment):** full refund if you ask within **14 days** of the payment. It never
  renews, so there is nothing to cancel.
- **Professional free trial:** nothing is charged if you cancel before the 14 days end. Stripe emails a reminder 3 days
  before the trial ends.
- Refunds go back to the original card; it can take 5-10 business days to appear. Refunds end access right away.
- Other cases (for example a student's plans changed) at our discretion. Write to the support email.

How to give a refund: Dashboard → Payments → the payment → Refund. The app ends the plan automatically.

## For engineers

- Code: `backend/billing.py` (checkout, portal, webhooks, trials, price lookup), `backend/plans.py` (statuses and
  limits), `backend/workspace.py` (trial record), `frontend/pricing.html`, `frontend/static/auth.js` (menu, prices).
- In-app Professional trial (`user_workspace.trial_ends_at`, no card) counts as Professional everywhere
  (`plans.get_plan` source `app_trial`). Season pass: `user_plans.season_pass_until` (source `season_pass`).
- Status → plan: active/trialing paid; past_due paid for 7 days from the unpaid period's start; canceled, unpaid,
  incomplete, incomplete_expired, paused → Free. Plan comes from the price (Professional price ids or lookup key
  `collegecopilot_professional*`).
- Events are signals only: every event re-reads the customer's subscriptions from Stripe (out-of-order safe) and is
  recorded in `stripe_events` once processed (duplicates acknowledged; failures answered 500 so Stripe retries).
- Tests: `tests/test_payments.py`, `tests/test_billing.py`, `tests/test_qa_stripe.py`, `tests/test_stripe_setup.py`
  (fake Stripe, no network). Screenshots: `docs/design/screenshots/payments-*.png`.
