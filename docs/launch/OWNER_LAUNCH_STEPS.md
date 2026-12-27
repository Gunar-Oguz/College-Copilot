# Your launch to-do list (owner)

Plain steps, one at a time, in this order. Agents can't do these for you: they involve your identity, money, passwords or
accounts. Never paste keys or passwords into chat; put them only where each step says. Times and costs are estimates
(checked 2026-12-27; prices can change).

**Total new monthly cost at launch: about $60-70** (hosting upgrade ~$51 already in the finance plan + email ~$7 + domain ~$1)
plus AI usage (capped at $150/month) and Stripe's share of each payment. One-time: lawyer (biggest unknown).

---

### Step 1. Anthropic: add a card and a spend limit (do this first, before Jan 16, 2027)
- **Why:** the $100 promo credit expires **January 16, 2027**. With no card, the AI stops answering that day.
- **How:** sign in at console.anthropic.com → Billing → add a card. Then Settings → Limits → set a monthly spend limit:
  **$175** (finance plan: $150 for the live site, $25 for agents' work).
- **Time:** 10 minutes. **Cost:** $0 to set up; you pay only for use, never above your limit.

### Step 2. Confirm the safety keys are saved
- In Render → your service → Logs, look for the line "Profile encryption: on". Make sure the encryption key and admin token
  are in your password manager (you did this on Dec 25; just double-check).
- **Time:** 5 minutes. **Cost:** $0.

### Step 3. Buy your domain name
- **Why:** a real address (like collegecopilot.com or a variation that's available) looks trustworthy, and you need it for a
  professional email address and for sign-up emails not landing in spam.
- **How:** use a registrar such as Cloudflare Registrar or Porkbun. Search names, buy one, turn on auto-renew and two-step sign-in.
  Then tell the engineer agent the name: it gives you the exact records to add so the site works on it (Render adds the security
  certificate for free).
- **Time:** 20 minutes + up to a day for it to start working. **Cost:** about $10-15 a year (.com).

### Step 4. Create the support email
- **Why:** people need a real place to write (billing, deleting data, wrong numbers). The site already shows it once it's set.
- **How (simplest):** Google Workspace Business Starter on your new domain, then create support@yourdomain. Tell the engineer
  agent the address so it sets `SUPPORT_EMAIL` in Render. Send yourself a test.
- **Time:** 30 minutes. **Cost:** about $7 per user a month on a yearly plan ($8.40 month to month).

### Step 5. Uptime alerts
- **Why:** you get a text/email if the site goes down, before users tell you.
- **How:** create a free UptimeRobot account (or Better Stack free). Add two checks: `https://yourdomain/health` and
  `https://yourdomain/health/deep`, every 5 minutes, alerts to your phone and email.
- **Time:** 15 minutes. **Cost:** $0 (free plan; check its current terms allow a business site).

### Step 6. Error alerts (Sentry)
- **Why:** you see errors users hit. The app already removes personal details from error reports.
- **How:** create a free Sentry account → new project "Python / FastAPI" → copy the "DSN" → paste it into Render →
  Environment → `SENTRY_DSN`. Ask the engineer agent to trigger one test error.
- **Time:** 15 minutes. **Cost:** $0 (free tier).

### Step 7. Bot protection and shared rate limits (with the engineer agent)
- Cloudflare Turnstile (free): create a site key + secret, paste into Render as the agent tells you. Upstash Redis (free):
  create a database, paste its `rediss://` address into `REDIS_URL`.
- **Time:** 20 minutes. **Cost:** $0.

### Step 8. Hosting upgrade (already approved in plan, confirm before buying)
- Render Standard (more workers, ~$25/month) and Supabase paid plan with daily backups (~$25/month). Needed before strangers
  pay you. **Time:** 15 minutes. **Cost:** about $51/month total with the domain.

### Step 9. Lawyer review (start now: it takes the longest)
- **Why:** some users are teenagers, consultants store student first names and notes, and you'll take payments. A lawyer should
  review: privacy policy, terms (including the price line and refunds), the age gate and teen flow, the consultant workspace,
  and the launch announcements (ANNOUNCEMENTS.md). Ask about COPPA, FERPA and state student-privacy laws, and whether to form a
  company (LLC) before going live.
- **How:** look for a lawyer who works with edtech or consumer apps (privacy/COPPA experience). Ask for a flat fee. Send them the
  links to /privacy, /terms and docs/SECURITY.md.
- **Time:** 1-2 hours of yours; 1-3 weeks for them. **Cost:** often roughly $1,500-5,000 flat for a review like this
  (estimate; get quotes). Forming an LLC: typically $50-500 in state fees.

### Step 10. Stripe (test first, then live)
- **Test mode (now):** follow docs/PAYMENTS.md sections 2-6 with the engineer agent. 1 hour. $0.
- **Live (after the lawyer):** in Stripe, activate the account yourself (legal name, EIN or SSN, address, bank account for payouts).
  Agents never enter these. Then the agent switches the site to live prices; you buy Pro once with your own card and refund it.
- **Time:** 1 hour for activation + 30 minutes test. **Cost:** no monthly fee; about 2.9% + 30¢ per card payment (plus Stripe Billing
  fees; check stripe.com/pricing). Stripe Tax optional (~0.5% per payment; ask a tax advisor).

### Step 11. Sign-up emails from your domain
- The agent connects a sending service (Resend or Postmark, free tier) to your domain so sign-up confirmations don't go to spam.
  You create the account and add the DNS records it shows. **Time:** 30 minutes. **Cost:** $0 at launch volume.

### Step 12. Search engines
- Google Search Console and Bing Webmaster Tools: add your domain (they give you one DNS record), then submit
  `https://yourdomain/sitemap.xml`. **Time:** 20 minutes. **Cost:** $0.

### Step 13. Product Hunt account (personal, a few weeks before public launch)
- Create a personal account (company accounts can't post); comment on a few launches you like. **Time:** 10 minutes. **Cost:** $0.

### Step 14. Soft launch invitations (from Jan 4)
- Make a list of consultants, counselors and families you know. Send the email in ANNOUNCEMENTS.md section 4 one by one.
- Every Monday: follow the 45-minute routine in LAUNCH_PLAN.md section 5.

### Decisions only you can make
- HECA Business Partner ($550/year) for reaching 1,000+ consultants: yes or later?
- Professional yearly price (suggested $990/year) or keep monthly only.
- Free accounts for public school counselors (recommended for the first 100).
- Public launch date (target week of Feb 8, 2027, only when every item in LAUNCH_PLAN.md section 2b is done).
