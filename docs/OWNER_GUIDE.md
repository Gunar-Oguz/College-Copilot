# Owner guide: running CollegeCopilot day to day

Plain-language guide for the owner. No coding needed. Technical details live in the linked documents.

Your live site: https://collegecopilot.onrender.com (your own domain once it is set up).

## Your daily 10 minutes

1. **Open the admin dashboard**: go to `/admin` on your site (for example https://collegecopilot.onrender.com/admin) and
   paste your admin token into the sign-in box. The token is the `ADMIN_TOKEN` value in Render (Dashboard →
   collegecopilot → Environment); you saved a copy in your password manager. Never put it in a web address or an email.
   You stay signed in for 8 hours; use **Sign out** on shared computers.
2. **Check AI costs** (section "AI costs"): today's spend, this month's spend, the projected month and the cost per
   plan. A warning appears when the month passes 80% of the monthly budget (`AI_MONTHLY_BUDGET_USD`, $150).
3. **Read new feedback** (section "Product feedback"): what people tried and what happened. Filter by page, kind or date.
   You can download it as a spreadsheet (CSV) from the same section.
4. **Look at 👎 answers** (section "Recent 👎 answers"): answers people didn't find helpful. If a number looks wrong,
   ask the team to check it against the source. Never edit numbers by hand.
5. **Moderate reviews** ("Reviews to moderate"): approve or hide student reviews that were reported or held.
6. **Finish account deletions** ("Account deletions to finish"): rarely, a sign-in couldn't be deleted automatically.
   Delete that user in Supabase (Authentication → Users, search by the id shown), then click **Mark done**.

## What the dashboard sections mean

| Section | What it tells you |
|---|---|
| Top tiles | Questions today and in total, average answer time |
| AI costs | Spend today and this month (estimates; the Anthropic Console is the real bill), cost per plan, top accounts by id only, how often the answer cache saved a paid call, and a **Clear the answer cache** button |
| Usage, last 14 days | Questions and page views per day and per page |
| Most common / latest questions | What people ask (stored without names or accounts, deleted after 90 days) |

## If the AI stops answering

People see "New AI answers are paused", "free questions are taking a short break", or answers fail. Work down this list:

1. **Is the site up?** Open `/health/deep` on your site. `"status": "healthy"` means the site and database are fine.
   If it says unhealthy or doesn't load, see "If the site is down" below.
2. **Daily spending stop.** If today's estimated AI spend reached `AI_SPEND_DAILY_LIMIT_USD` ($15), new AI answers
   pause for everyone until midnight Eastern. This protects your money. School pages, lists and compare keep working.
   If the spend is real demand (not abuse), raise the value in Render → Environment and save; the site restarts.
3. **Free pool full.** On busy days, free questions pause until midnight Eastern after `FREE_QUESTIONS_DAILY_CAP`
   (150 a day, of which 40 for signed-out visitors). Paid plans are not affected. Raise it in Render if it is hit
   often and you are comfortable with the cost (about $0.002 per question).
4. **Anthropic credit or limit.** Sign in to the Anthropic Console (console.anthropic.com) → Billing. If the credit
   is used up or the monthly spend limit was reached, answers fail. The promotional credit expires on
   **2027-01-16**: add a payment method before then, and keep a monthly spend limit set.
5. **Anthropic outage.** Check status.anthropic.com. Nothing to do but wait; the site keeps working without AI.
6. **The key.** If `ANTHROPIC_API_KEY` was changed or removed in Render, answers stop. Create a new key in the
   Console, paste it into Render, save.

Still stuck: write down the time and what people saw, and ask the team (a new agent session) to look at the Render logs.

## If the site is down

1. Render Dashboard → collegecopilot → **Events** and **Logs**: a failed deploy shows there. **Manual Deploy →
   Deploy latest commit** or roll back to the previous deploy with **Rollback**.
2. Supabase Dashboard → your project: check that the project isn't paused and the database is healthy.
3. Check status.render.com and status.supabase.com for outages.

## Where alerts come from

| Alert | Who sends it | What it means | Set up in |
|---|---|---|---|
| "Monitor is DOWN" email | UptimeRobot (if set up) | `/health/deep` failed for 5 minutes | [docs/LIMITS.md](LIMITS.md) section 6 |
| Error report email | Sentry (if `SENTRY_DSN` is set) | A bug in the code; reports never include personal details | [docs/LIMITS.md](LIMITS.md) section 6 |
| Budget warning | The /admin dashboard | The month passed 80% of the AI budget | Render env `AI_MONTHLY_BUDGET_USD` |
| Spend limit / credit emails | Anthropic | Your API credit or spend limit | console.anthropic.com |
| Deploy failed | Render | A new version didn't start; the old one keeps running | Render notification settings |
| Payment emails | Stripe (once payments are on) | Payments, failed renewals, disputes | [docs/PAYMENTS.md](PAYMENTS.md) |

## Weekly and monthly

- **Weekly backup of users' data** (Supabase Free has no automatic backups): the command is in
  [docs/LAUNCH.md](LAUNCH.md) ("Running it"). Keep backups on an encrypted disk and delete ones older than 30 days.
- **Monthly data refresh**: GitHub runs it on the 3rd of each month in a test database. Publishing new data to the live
  site is a separate step done by the team after checks ([docs/DATA_SOURCES.md](DATA_SOURCES.md), "Data refresh").
- **Monthly costs**: compare the admin dashboard with the Anthropic Console, Render and Supabase bills.

## Changing settings without new code

Most dials are environment variables in Render (Dashboard → collegecopilot → Environment → edit → Save; the site
restarts in about a minute). Each one is explained next to it in [render.yaml](../render.yaml). The common ones:

| Setting | What it changes |
|---|---|
| `FREE_QUESTIONS_DAILY_CAP`, `ANON_QUESTIONS_DAILY_CAP` | How many free questions everyone together can ask per day |
| `VISITOR_DAILY_QUESTIONS`, `FREE_DAILY_QUESTIONS`, `PRO_DAILY_QUESTIONS`, ... | Questions per person per plan (the Help and Pricing pages update by themselves) |
| `AI_SPEND_DAILY_LIMIT_USD` | The daily spending stop |
| `SUPPORT_EMAIL` | The contact address on the Help, Privacy, Terms and Pricing pages; hidden everywhere until it is set |

## Things only you can do

- Keep copies of `ADMIN_TOKEN` and `PROFILE_ENCRYPTION_KEY` in your password manager. Losing the encryption key
  means saved student profiles and folders can't be read.
- Set a real support email (`SUPPORT_EMAIL`) once the mailbox exists.
- Payments: create the Stripe account and switch payments on ([docs/PAYMENTS.md](PAYMENTS.md)).
- Have a lawyer review the Privacy Policy and Terms, especially for teens and for consultants who hold students' data.
- Post announcements yourself ([docs/launch/ANNOUNCEMENTS.md](launch/ANNOUNCEMENTS.md)); agents don't post anywhere.
