# CollegeCopilot market research and positioning

Prepared 2026-12-26 by the Head of Market Research and Strategy (AI agent). Public web sources only; no surveys, interviews, sign-ups or purchases were done. Every factual claim has a source link. Anything marked **(estimate)** is our own reasoning, not a published number. Where sources disagree, the disagreement is stated.

**Bottom line:** CollegeCopilot should stop positioning as "another AI college counselor for students" (a crowded, mostly free field that OpenAI entered in late 2026) and position as **the fact-checked college research tool for the people who advise students: independent educational consultants (IECs) first, school counselors second, with families as the free audience they share answers with.** Our one real, defensible difference is that every number comes from official data with its source attached. That matters most to professionals whose reputation depends on being right.

---

## 1. What CollegeCopilot is today (as of main, 2026-12-26)

- Plain-English questions about ~6,300 U.S. institutions; Claude plans read-only SQL, code formats every number, so numbers never come from the model (README).
- 25+ federal sources: College Scorecard, IPEDS, Clery campus safety, BLS, Census PSEO earnings, FSA (heightened cash monitoring, financial responsibility scores, closed schools), accreditation, athletics, IRS 990, mobility; plus deadlines for ~454 schools and 23 state grant programs on data branches (docs/team/HANDOFFS.md).
- Reach/match/safety lists by documented rules (no AI), side-by-side compare, school profiles with cost by income, deadlines, saved schools, notes, checklists.
- Free plan (10 AI questions/day, 3 saved schools, compare 3) and planned Pro at $9/month (not final; payments off). Pricing page also lists "student reviews" and a "CollegeCopilot Score" ranking.
- Strong privacy posture for minors (age gate, consent).

---

## 2. Market size and context

| Fact | Number | Source |
|---|---|---|
| U.S. high-school graduates, 2025 (projected peak) | ~3.8–3.9 million, then declining ~13% by 2041 | [WICHE Knocking at the College Door, Dec 2024](https://www.wiche.edu/resources/knocking-at-the-college-door-11th-edition/) |
| Students per school counselor, 2023–24 | 376:1 (ASCA recommends 250:1) | [ASCA ratios 2023–24](https://www.schoolcounselor.org/getmedia/1282baef-9128-44cf-8b4b-63fa5cfda2b6/pr_ratios-23-24.pdf) |
| School and career counselors and advisors (broad BLS category) | 389,500 jobs (2025) | [BLS OOH](https://www.bls.gov/ooh/community-and-social-service/school-and-career-counselors.htm) |
| Share of public school counselor time on college counseling | 19% (2018–19, latest NACAC figure found); EAB cites 22% | [NACAC via ERIC/NACAC](https://www.nacacnet.org/nacac-partners-with-college-guidance-network-to-scale-expert-college-counseling/); [YouScience 2025 report summary](https://highschoolcounselormarketing.com/2025-school-counselor-report-key-insights-for-colleges-connecting-with-counselors/) |
| Counselors with caseloads of 300 to 400+ | 56% of 300+ surveyed counselors; 86% of HS counselors struggle to personalize guidance | [YouScience 2025 School Counselor Report](https://resources.youscience.com/rs/806-BFU-539/images/2025_SchoolCounselorReport.pdf) |
| Independent educational consultants (IECs) | 10,000–15,000 (former IECA CEO's estimate; versions differ) | [Mark Sklarow, Substack](https://marksklarow.substack.com/p/college-counseling-what-the-next) |
| IEC fees | Mean comprehensive fee $6,450 (IECA, Jan 2022); $6,388/student and $239/hour (CollegePlannerPro 2025 survey of ~600) | [IECA State of the Profession 2022](https://www.iecaonline.com/wp-content/uploads/2017/10/IECA-State-of-the-Profession-2022.pdf); [CollegePlannerPro](https://www.collegeplannerpro.com/blog/independent-college-counselor-fees) |
| U.S. college counseling industry revenue | ~$2.9 billion (2023), ~1% annual growth | [Navagant industry report, Aug 2024](https://navagant.com/wp-content/uploads/2024/09/Education-Consulting-Industry-Report_Aug-2024.pdf); [IBISWorld via Ivy Coach](https://www.ivycoach.com/the-ivy-coach-blog/college-consultant/data-underestimates-use-of-private-college-counselors/) |
| What families spend on college per year | $34,019 (AY 2025–26); 79% eliminated a school based on cost (2025 edition) | [Sallie Mae How America Pays for College](https://www.salliemae.com/about/leading-research/how-america-pays-for-college/); [2025 release](https://www.businesswire.com/news/home/20250805097041/en/Families-Report-Spending-More-But-Also-Missing-Out-on-Opportunities-to-Make-College-More-Affordable-According-to-How-America-Pays-for-College-2025) |
| Students using AI in college search | 46% (fall 2025), up from 26% in spring 2025; 18% dropped a school because of an AI answer | [EAB press release, Feb 2026](https://eab.com/about/newsroom/press/ai-in-college-search-survey/) |
| Parents who research schools for their child | 84%; only 11% found AI tools helpful | [U.S. News on EAB 2026 Parent Survey](https://www.usnews.com/education/getting-in/articles/2026-08-06/parents-college-search-process-ai) |
| FAFSA completion, class of 2025 | ~54% by end of June | [Inside Higher Ed](https://www.insidehighered.com/news/quick-takes/2025/07/09/fafsa-completion-rate-bounces-back-pre-pandemic-levels) |
| r/ApplyingToCollege size | ~1.35–1.4 million members | [Hive Index](https://thehiveindex.com/communities/r-applyingtocollege/) |
| NACAC members | 28,000+, including 2,000+ IECs | [NACAC](https://www.nacacnet.org/membership/welcome-to-nacac/) |
| College-access nonprofits in NCAN | ~600 member organizations | [NCAN About](https://www.ncan.org/Web/Web/AboutUs/About-Us.aspx) |

**Our sizing (estimates):**
- IEC software: 10,000–15,000 IECs × $30–50/month ≈ **$3.6–9 million/year** total addressable. Small, but reachable by a tiny team, and IECs already buy software (CollegePlannerPro charges $69–229/month: [plans](https://www.collegeplannerpro.com/plans)).
- School counseling platforms: at the ~$5–7/student/year that Scoir and Naviance charge (below), if roughly 15 million U.S. high-school students (estimate; verify with NCES) were all covered, the market is roughly **$75–100 million/year**, almost entirely held by incumbents through district contracts.
- Families: ~3.8M seniors a year, but consumer willingness to pay for college *software* is weak because the big tools are free (funded by colleges). Road2College proves some families pay $20–40/month for cost and merit-aid insight ([Road2College plans](https://insights.road2college.com/)).

---

## 3. Competitive landscape (30 products)

Who pays matters: when colleges pay (for names, ads, or "direct admissions"), the student is the product. Families are rarely told this plainly.

### 3a. AI college advisors and chatbots

| Product | Audience | Core jobs | Data / trust | Pricing and who pays | Strengths | Weaknesses / complaints |
|---|---|---|---|---|---|---|
| **OpenAI ChatGPT College Planner** (in ChatGPT for Teens; announced Oct 7, rolled out to all eligible U.S. teens Dec 1, 2026) | Grades 10–12 | Tracks requirements, deadlines, tasks, FAFSA/CSS steps, scholarships, fee waivers | Sources for requirements and aid not disclosed; no way for colleges to correct data; OpenAI's help page says to verify deadlines with official sources | Free | Enormous reach, already where students are, good at process | Inside Higher Ed tests found it needed heavy prompting and gave some potentially misleading information; cost estimates criticized. [OpenAI](https://openai.com/index/teens-learn-and-plan/), [9to5Mac](https://9to5mac.com/2026/12/01/chatgpts-college-planner-completes-its-rollout-to-us-teens/), [Inside Higher Ed](https://www.insidehighered.com/news/tech-innovation/artificial-intelligence/2026/12/16/how-well-does-chatgpts-college-planner-work), [remio](https://www.remio.ai/post/chatgpt-is-getting-college-planning-tools-but-accuracy-is-the-real-test) |
| **CollegeVine (Sage AI counselor, chancing)** | Students | Chancing, lists, essays, AI advisor | Mix of own models and public data | Free for students; colleges pay (Recruitment Network, AI agents for institutions) | Large user base, brand | Chancing optimistic at highly selective schools; a parent reported a 97% chance from an outdated acceptance rate that persisted for months. [FindMyOrbit review](https://www.findmyorbit.com/blog/collegevine-sage-review-2026), [DCUM thread](https://www.dcurbanmom.com/jforum/posts/list/1167574.page), [business model](https://canvasbusinessmodel.com/products/collegevine-business-model-canvas) |
| **Kollegio** | Students | AI counselor, matches, scholarships, essay feedback | Company claims | Free; sells "intent-based recruitment" to colleges | Free, essay help | User-count claims unverified. [Kollegio About](https://www.kollegio.ai/about) |
| **EVA (College Guidance Network, NACAC partner)** | Families, schools | 24/7 answers to common admissions questions, rec-letter help | Trained on expert content (not a data engine) | Sold to schools/associations | NACAC association | Advice, not data. [U.S. News](https://www.usnews.com/education/u-s-news-higher-ground/articles/2026-05-14/ai-admissions-college-counselor), [Inside Higher Ed 2024](https://www.insidehighered.com/news/admissions/traditional-age/2024/04/08/can-ai-make-college-counseling-more-equitable) |
| **Apply Genius** | Students | Unlimited admissions Q&A from profile | Unclear | $10/month | Cheap | Generic LLM advice. [Boston Globe](https://www.bostonglobe.com/2026/03/25/metro/ai-chat-bots-are-the-new-college-counselors/) |
| **CollegeAI / CollegeCalcAI** | Students | Chance calculators, recommendations | CollegeCalcAI claims IPEDS + CDS for 1,100+ colleges | Freemium; CollegeCalcAI Advanced $9.99/month | Focused | Accuracy unverified. [collegeai.com](https://collegeai.com/), [search summary](https://collegeai.com/chanceme) |
| **Candor Apply / Candor** | Students | Odds, costs, deadlines for 1,800+ colleges; essays | Claims CDS-verified figures | Not found | Similar pitch to ours | New (2026), unverified. [candorapply.com](https://candorapply.com/) |
| **Others: CollegePilot, Solvi (Orbit), Solyo, GrowME, AdmissionsOS, Kolly** | Students | AI counseling, essays | Mostly LLM + marketing claims | Mostly free/freemium | — | Undifferentiated; many unverifiable claims. [FindMyOrbit roundup](https://www.findmyorbit.com/blog/best-ai-college-counselor-2026), [Chalkbeat](https://www.chalkbeat.org/newyork/2026/03/27/high-schools-embrace-ai-tool-for-college-counseling-help/) |

### 3b. School-paid college and career platforms (the counselor's system of record)

| Product | Pricing (who pays) | Strengths | Weaknesses / complaints | Data / ads |
|---|---|---|---|---|
| **Naviance (PowerSchool)** | Districts; ~$5–8/student/year (Simi Valley USD 2025 contract ≈ $49k for 9,602 students) [contract](https://simivalley.granicus.com/MetaViewer.php?view_id=7&clip_id=2865&meta_id=216263), [comparison](https://www.findmyorbit.com/blog/scoir-vs-naviance-vs-free-options-counselors-comparison) | Installed base, scattergrams, Common App integration, new AI (PowerBuddy, AI rec letters) [PowerSchool](https://www.powerschool.com/news/powerschool-unveils-major-enhancements-to-naviance-for-the-2025-2026-school-year/) | Dated UX, sync delays [Capterra](https://www.capterra.com/p/237257/Naviance/reviews/); $17.25M class settlement over third-party tracking [K-12 Dive](https://www.k12dive.com/news/what-the-1725m-naviance-settlement-means-for-school-districts/816496/); PowerSchool breach of ~62M student records (Dec 2024) [SecurityWeek](https://www.securityweek.com/millions-impacted-by-powerschool-data-breach/) | Intersect sells colleges targeted ads to Naviance users, including by race [The Markup](https://themarkup.org/machine-learning/2022/01/13/college-prep-software-naviance-is-selling-advertising-access-to-millions-of-students) |
| **Scoir** | ~$4.80/student/year + $250 setup; free for families; colleges pay for premium [G2](https://www.g2.com/products/scoir-for-middle-and-high-schools/pricing), [Scoir pricing](https://www.scoir.com/students-families/pricing) | Modern UX, Coalition app inside Scoir, 2,000+ high schools [Chronicle via search](https://www.chronicle.com/article/rethinking-the-act-of-applying-to-college), Scoir AI predictions [Scoir](https://www.scoir.com/whats-new-in-scoir/2025-product-recap-counselors) | Students say thin school info, depends on counselor updating stats [App Store](https://apps.apple.com/us/app/scoir/id1552925819?see-all=reviews) | Says it sells no targeted ads |
| **MaiaLearning** | Schools; from ~$250/year listing, quote-based [SchoolDay](https://catalog.schoolday.com/en-US/apps/518400/maia-learning/overview) | AI essay review, AI teacher-rec drafts (Sept 2025) [EIN Presswire](https://www.einpresswire.com/article/843536623/maialearning-launches-new-ai-features-for-college-and-career-readiness/) | Broad career focus | — |
| **SchooLinks** | Districts, quote-based (competitor cites $5.51/student) [TrustRadius](https://www.trustradius.com/products/schoolinks/pricing) | Career readiness, state reporting | — | — |
| **Xello** | Districts; free statewide in Florida [GetApp](https://www.getapp.com/education-childcare-software/a/xello/) | Middle/high career exploration | Lighter on college data | — |
| **Cialfo** | Schools/IECs; quote-based (listings range from ~$48/month to $3,500+/year) [Capterra](https://www.capterra.com/p/169978/Cialfo/), [Lumiere](https://www.lumiere-education.com/post/cialfo-is-it-worth-it-for-educational-consultants) | International schools | Opaque pricing | — |
| **Overgrad** | Schools, networks, CBOs; custom quotes [Overgrad](https://overgrad.com/pricing) | CBO focus, SMS | — | — |
| **Common App (recommender system, Direct Admissions)** | Free to students/counselors; colleges are members | Counselor tracking of each student's list and forms [Common App](https://www.commonapp.org/counselors-and-recommenders/recommender-system); Direct Admissions: 820,000+ seniors got offers from 215 colleges in 2025–26 [Common App](https://www.commonapp.org/blog/common-app-launches-2025-2026-direct-admissions-program-more-200-colleges-and-universities) | Application tool, not a research tool; search needs exact spelling [galined](https://www.galined.com/blog/common-app) | Nonprofit |

### 3c. College search, match and rankings (consumer)

| Product | Who pays | Strengths | Weaknesses | Data |
|---|---|---|---|---|
| **Niche** | Colleges pay for sponsored listings, marketing, data packages, Niche Direct Admissions; free for families [Niche press](https://www.niche.com/about/press/) | Huge traffic, student reviews, grades | Rankings distrusted on Reddit; outdated test-score inputs [GovTech](https://www.govtech.com/education/k-12/experts-caution-parents-about-websites-that-rate-schools); incentive to surface paying schools | IPEDS, Scorecard + own surveys [Niche data](https://www.niche.com/about/data/) |
| **Appily (EAB; formerly Cappex)** | Colleges buy leads (Appily Leads) [EAB](https://eab.com/solutions/appily/) | 3.5M students (EAB claim), scholarships, direct admission | Lead-gen model; Cappex policy said it may be paid for info shared with colleges [Hechinger](https://hechingerreport.org/scholarship-websites-sell-students-information-colleges-publishers/) | Federal + college-supplied |
| **College Board BigFuture** | College Board (Student Search Service: colleges pay ~$0.50/name historically) [TICAS](https://ticas.org/wp-content/uploads/2022/09/The-Student-List-Business_-Primer-and-Market-Dynamics.pdf) | Trusted brand, scholarships drawings, BigFuture School app | Paid $750K NY settlement for sharing/selling student data (2024) [Inside Higher Ed](https://www.insidehighered.com/news/quick-takes/2024/02/14/college-board-fined-selling-students-information); list-building tied to scholarship drawings | Federal + own |
| **U.S. News Best Colleges / College Compass** | Ads + paid College Compass ($59.95/year listed) [U.S. News](https://www.usnews.com/usnews/store/college_compass) | Brand | Methodology criticism and withdrawals [CNN](https://edition.cnn.com/2023/05/23/us/us-news-college-rankings-change/index.html) | Surveys + federal |
| **Princeton Review** | Test prep, counseling, ads | Student-survey rankings (172K students) | Rankings, not decision data [Wikipedia](https://en.wikipedia.org/wiki/The_Princeton_Review) | Surveys |
| **Unigo** | Lead generation (EducationDynamics) | Scholarships | Some scholarships described as lead generation [Scholarships360](https://scholarships360.org/scholarships/search/unigo-10000-scholarship/); cannot opt out of sharing when you express interest in a college [Unigo](https://www.unigo.com/aboutus/your-privacy-choices) | — |
| **CollegeData** | 1st Financial Bank USA (per third party) | Net price, chances, admissions tracker [CollegeData](https://www.collegedata.com/college-tools) | Need-based aid only; dated | Mixed |
| **College Navigator (NCES)** | Federal | Official IPEDS, no rankings, side-by-side compare [NCES](https://nces.ed.gov/ipeds/find-your-college) | Not conversational, one source, clunky | IPEDS |
| **College Scorecard** | Federal | Official cost, debt, earnings by field | Earnings only for federal-aid recipients (~54–55% of undergrads) [Scorecard docs](https://collegescorecard.ed.gov/assets/InstitutionDataDocumentation.pdf), [NAICU](https://www.naicu.edu/policy-advocacy/issue-briefs/college-scorecard/) | Federal |

### 3d. Cost and aid tools

| Product | Notes |
|---|---|
| **College Raptor** | Net price estimates; partner colleges supply their own prices; reported to let clients show competitors' prices ([search summary; College Raptor FAQ](https://www.collegeraptor.com/)) |
| **MyinTuition** | Short (6-question) estimator hosted by ~30+ selective colleges; nonprofit; not a guarantee [myintuition.org](https://myintuition.org/) |
| **Hechinger Tuition Tracker** | Free net price by income bracket for ~4,000 colleges, projections [tuitiontracker.org](https://www.tuitiontracker.org/) |
| **Road2College** | Paid membership $24.99–59.99/month for merit-aid insights and community: **proof some families pay for cost clarity** [Road2College](https://insights.road2college.com/) |
| **RaiseMe** | Micro-scholarships; acquired by CampusLogic 2020 [Wikipedia](https://en.wikipedia.org/wiki/RaiseMe) |
| **Going Merry** | Scholarship app bought by Earnest (2021); **shut down March 2026** [meritplaybook](https://meritplaybook.com/guides/what-happened-to-going-merry) |
| **Edmit** | Cost/earnings comparison; acquired by Vemo (~2021); content gone [PR Newswire](https://www.prnewswire.com/news-releases/edmit-and-vemo-team-up-to-help-students-colleges-quantify-return-on-educational-investments-301300616.html) |

Lesson from Going Merry and Edmit: family-paid cost tools have struggled to survive on their own.

### 3e. Human consulting and IEC software

- **Crimson Education**: families budget ~$40,000–70,000 (third-party reports) [Lumiere](https://www.lumiere-education.com/post/is-crimson-education-worth-it-our-review-alternatives). **CollegeAdvisor**: packages, prices not published.
- **CollegePlannerPro**: IEC practice-management CRM, $69–229/month [plans](https://www.collegeplannerpro.com/plans). A complement for us (they run the business; we answer the research questions), not a direct competitor.

---

## 4. Customer jobs and pains

| Segment | Jobs to be done | Manual work today | Evidence |
|---|---|---|---|
| **Students** | Build a balanced list; know if they can afford it; meet deadlines | Dozens of tabs: Niche, school sites, CDS PDFs, net price calculators, Reddit; homemade spreadsheets | 46% use AI already (EAB); trackers sold on Etsy/TPT ([search](https://www.getcounsely.com/blog/college-application-tracker)); 67% of applicants felt overwhelmed by advice (older NACAC survey cited in [YouScience summary](https://highschoolcounselormarketing.com/2025-school-counselor-report-key-insights-for-colleges-connecting-with-counselors/)); 1 in 5 juniors never meet their counselor (Niche survey, same source) |
| **Parents** | "What will this actually cost *us*?" "Is it worth it?" "Is the school stable?" | Run a different net price calculator per college (each asks different questions); compare by hand | 84% research for their child (EAB 2026); NPC estimates for similar families differ by ~$5,700 on average and the federal template captures ~70% of aid variation ([The Conversation, 2021 study](https://theconversation.com/college-cost-calculators-arent-precise-but-they-could-easily-be-made-better-170084)); 79% eliminated a school on cost (Sallie Mae 2025); 3 in 10 skipped the FAFSA |
| **Public school counselors** | Get 300–400+ students to a realistic, affordable list and through deadlines; write letters | Look up the same stats over and over for different families; build comparison sheets; track deadlines in spreadsheets; ~19–22% of their time is all they get for college counseling | ASCA 376:1; a counselor with 400 students may write 200+ letters (Harvard Ed. Magazine estimate, reported secondhand); a study of 600,000+ Common App counselor letters calls letters a considerable workload burden ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC12227477/)); Common App processed 8.1M counselor recommendations in 2025–26 (secondary source) |
| **IECs** | Deliver expert, defensible advice that justifies ~$6,400/student; research schools fast; produce client reports | Pull CDS PDFs (about half of colleges may not publish one: [Martin Center, 2022 estimate](https://jamesgmartin.center/2022/11/dont-hide-the-discount-rate/)), Scorecard, net price calculators; build client spreadsheets | IEC fees (IECA, CPP); IECs already pay $69–229/month for CRM software |
| **Community-based organizations (CBOs)** | Serve low-income/first-gen students at scale with few staff; affordability and FAFSA | Same as counselors, with even less money | ~600 NCAN members; Overgrad prices CBOs per student served |

**Biggest unmet pains (synthesis):**
1. **"What will it cost my family, and can I trust that number?"** No neutral tool shows cost at *your* income across all your schools with sources.
2. **"Is this number real and current?"** AI answers are increasingly used (46%) but unverifiable; 18% of students dropped a school based on an AI answer (EAB).
3. **Counselor and IEC research time:** answering the same factual questions and building the same comparison sheets for every family.
4. **Hidden risk:** families rarely know a college is on federal heightened cash monitoring, has a failing financial responsibility score, or has closed campuses. This is public federal data almost no consumer tool shows.

---

## 5. White space

| Failure in the market | Who fails | Our opening |
|---|---|---|
| **Trust:** AI numbers without sources; outdated base rates; OpenAI does not disclose sources | OpenAI, CollegeVine, most AI startups | Every number with a source and data year, "Not reported" instead of guesses. **This is our core asset.** |
| **Neutrality:** colleges pay for leads, ads, names, direct admissions | Niche, Appily, Unigo, College Board, Naviance/Intersect, CollegeVine, Kollegio | Public pledge: no college pays us, no ads, no data sales. Funded by the people we serve. |
| **Cost after aid clarity** | Every NPC is per-college; CollegeData need-only; tools that tried (Edmit, Going Merry) faded | Net price by income bracket for every school in one view, plus earnings and debt, with honest caveats |
| **Financial stability of colleges** | Nobody consumer-facing shows HCM, FRS, closures | Unique flag on every profile and list (we already loaded the data) |
| **Counselor/IEC workload for research** | School platforms focus on workflow (applications, transcripts), not answering research questions with evidence | "Answer any family question in 10 seconds, with the receipt, ready to share" |
| **Scattered official data** | Scorecard, Navigator, PSEO, Clery, FSA lists all live on separate federal sites | One place, plain English |

Where there is **no** white space: application tracking and deadlines (Common App, Naviance, Scoir, OpenAI), essay help (dozens), chancing (Scoir AI, CollegeVine, many), generic "AI counselor" chat (crowded and free), reviews (Niche).

---

## 6. Three positioning options

### Option A: "The trusted fact base" (consumer, students and parents)
- **Target:** college-bound families, especially parents.
- **Promise:** "Ask anything about any U.S. college and get an answer from official data, with the source attached."
- **Must-haves:** cited Q&A (have), profiles (have), compare (have), lists (have), source links on every number (partly), SEO pages (build).
- **Pricing / who pays:** free + Pro $9/month (families).
- **Go-to-market:** SEO, Reddit, TikTok/YouTube.
- **Moat:** data breadth and the citation discipline. Weak moat: OpenAI, Google and Niche are free and already have the audience.
- **Risks:** low willingness to pay; API costs grow with free users; head-on fight with free giants. **Not recommended as the lead.**

### Option B: "The counselor and IEC co-pilot" (professional)
- **Target:** IECs first (decide alone, pay today, fast sales), then public school counselors (free individual accounts, school licenses later), then CBOs.
- **Promise:** "Every college number your families ask about (cost at their income, admissions, outcomes, deadlines, financial health) in seconds, with the official source attached and ready to share."
- **Must-haves:** cited Q&A (have); multi-student workspace (build, privacy-minimal: initials, no student contact data); **list health check** per student (build on lists + net price + FSA data); **shareable family report** with sources (build); bulk compare/export (have CSV for Pro; extend); deadlines across a caseload (have data for ~454 schools; extend).
- **Pricing / who pays:** IEC plan ~$29–49/month (estimate, test it); free for individual public-school counselors (Title I first); school license later at ~$1–2/student or a flat fee, well under Scoir's $4.80 (estimate). Families free (limited) and get Pro features through their counselor's shared reports.
- **Go-to-market:** IEC communities (IECA, HECA, NACAC, IEC Facebook groups), state counselor associations, webinars, counselor Reddit, partnerships with CollegePlannerPro-type tools.
- **Moat:** trust brand with professionals, word of mouth among advisors, the federal risk data, accuracy audits; each counselor reaches ~376 students (ASCA).
- **Risks:** small IEC market; schools buy slowly and need data-privacy agreements; incumbents adding AI (Naviance PowerBuddy, Scoir AI).

### Option C: "The family cost-and-fit decision tool"
- **Target:** parents of juniors/seniors, middle income (squeezed by price, not Pell-eligible).
- **Promise:** "See what every school on your list will really cost your family, what graduates earn, and which schools are financially shaky, in one page."
- **Must-haves:** cost at your income for all schools (have the data), merit-aid info (gap: needs CDS section H/I data), earnings by major (have PSEO + Scorecard), financial-risk flags (have), offer-letter comparison (build).
- **Pricing:** $9–19/month or $49 one-time per season (estimate). Road2College shows $25–40/month is possible for engaged parents.
- **Go-to-market:** parent Facebook groups, SEO on "what will X cost at $Y income", personal-finance creators.
- **Moat:** neutral cost data; but Tuition Tracker and MyinTuition are free, and previous family cost tools (Edmit, Going Merry) did not last.
- **Risks:** seasonality (peaks Oct–Apr), high churn after decisions, merit aid is the hardest data to get right.

### Recommendation: **Option B, built on A's foundation and C's best feature.**

Why:
1. **Trust is worth most to professionals.** An IEC charging ~$6,400 or a counselor facing an upset parent cannot afford a made-up number; a student using free ChatGPT often won't check. Our "numbers never come from the AI" architecture is a real difference only where accuracy is valued enough to pay or switch.
2. **Willingness to pay is proven.** IECs pay $69–229/month for CRM software and charge $239/hour; saving even one hour a month pays for a $29–49 plan (estimate).
3. **Distribution is cheaper.** One counselor reaches hundreds of families; one IEC, dozens per year. Families arrive through shared reports, not ad spend.
4. **It avoids a head-on fight with OpenAI's free College Planner,** which focuses on process (deadlines, tasks), not verified data, and tells users to check official sources. We *are* the official source.
5. **Cost control.** Fewer, higher-value users ask more valuable questions, so the Claude API bill tracks revenue instead of free traffic.

The cost-at-income and financial-risk features from Option C become the hero feature inside the professional product and the free family pages.

**Tagline (recommended):** *College answers you can check.*
Alternatives: "Every college number, with its receipt." / "Official college data, answered in plain English."

**Landing-page headline options:**
1. "Answer any family's college question in seconds, with the official source attached."
2. "The college research your families need, done in seconds and fact-checked."
3. "Stop building college spreadsheets. Get cited answers from 25+ federal sources."
4. (family page) "What will this college really cost *your* family? Official numbers, no sales pitch."

Sub-line: "No ads. No college pays us. We never sell student data."

### Features to cut or deprioritize
- **Student reviews:** not official data, contradicts the trust brand, moderation and copyright burden. Remove from plans or hide.
- **"CollegeCopilot Score" ranking:** a ranking invites the same criticism as U.S. News; keep it internal or show it as an optional transparent sort, not a headline.
- **Precise admission-chance percentages:** keep placement bands (reach/match/safety) with the rule shown; no "you have a 63% chance".
- **Full application tracker / essay help / AI rec letters:** Common App, Naviance, Scoir, MaiaLearning, OpenAI already do these. Don't build.
- **"Priority response queue" in Pro:** meaningless to users; replace with professional features.
- **Native mobile app:** later; the web app plus shareable links is enough for 2027.
- **More data sources for their own sake:** pause new loaders unless they feed a hero feature (merit aid, CDS admissions, deadlines).

---

## 7. Honest check against the owner's four criteria (recommended positioning)

| Criterion | Verdict | Evidence and caveats |
|---|---|---|
| 1. Extremely useful | **Yes, likely**, for the research part of the job | Counselors carry 376 students each and spend ~19–22% of time on college counseling; IECs bill $239/hour. Needs validation through 15–25 interviews (not done yet). |
| 2. Makes people's jobs dramatically easier | **Partly today, yes after 3 builds** | Q&A and compare already replace manual lookups. "Dramatic" requires the list health check, shareable report, and multi-student workspace. |
| 3. No one does it yet | **Partly. Be honest:** | Aggregating federal data is **not unique** (Niche, College Navigator, Scorecard, Tuition Tracker, BigFuture). AI Q&A is **not unique** (OpenAI, CollegeVine, many startups). What appears unique in our search: **(a)** every AI answer computed from official data with source and year, **(b)** consumer-facing federal financial-risk flags (HCM, FRS, closures), **(c)** a neutral business model (no college money) combined with (a), **(d)** cited, shareable list reports for advisors. Competitors could copy (a) and (b) within months; the durable edge is brand trust, accuracy record and professional word of mouth. To be truly unique we must publish an **accuracy audit** (e.g. monthly sample checks vs official sources) and a **neutrality pledge**, which ad- and lead-funded competitors structurally cannot match. |
| 4. Cuts manual work and searching enormously | **Yes, for factual research**; no for the application process itself | Replaces CDS PDF hunting (with the caveat that CDS coverage is partial), per-college net price calculators (we show federal averages by income bracket; not a personal aid offer), and multi-site comparisons. It does not replace Common App, transcripts or recommendation logistics. |

**Where we are NOT unique (say so in any pitch):** college search, compare, lists, deadlines, AI chat, reviews, chances. **What it would take to be unique:** the four items in criterion 3, kept rigorously (source on every number, published accuracy checks, no college money, financial-risk flags), plus being the fastest way for an advisor to produce a family-ready, cited report.

**Data honesty caveats to show users:** federal data lags 1–3 years; Scorecard earnings cover only federal-aid recipients; net price is an average by income bracket, not a personal offer; deadlines change yearly.

---

## 8. 90-day go-to-market plan (tiny team, organic first)

Assumes no paid ads and the current ~$100 pre-launch infrastructure budget. Items needing the owner (outreach, posting, calls) are marked **(owner)**; agents cannot contact people.

### Days 1–30: validate and sharpen
- **(owner)** 15 IEC and 10 school-counselor interviews (15 minutes each; script: "Walk me through the last time you researched a college for a family. What did you open? How long? What would you pay to skip it?"). Sources of contacts: IEC Facebook groups, HECA/IECA directories, local counselors.
- Ship: source link + data year on every number in answers, profiles and compare; neutrality pledge page; remove reviews and ranking from the headline.
- Ship: **List health check** (per list: no financial safety at the family's income, all reaches, deadline clustering, schools with federal financial-risk flags).
- Landing page rewrite with the recommended headline; separate "For counselors and consultants" page.
- Start 20 SEO pages from official data (e.g., "What does [college] cost for a family earning $75,000?"), with sources.

### Days 31–60: professional beta
- Ship: **shareable family report** (link/PDF: cost by income, outcomes, placement band, deadlines, risk flags, sources).
- Ship: simple multi-student workspace for IECs (student nicknames/initials only; no student contact data stored).
- **(owner)** Invite 30 IECs and 30 counselors to a free 60-day beta; one 30-minute webinar per month ("Fact-checking college data in 10 seconds").
- **(owner)** Reddit: value-first posts in r/ApplyingToCollege, r/collegeresults, r/CollegeAdmissions, r/schoolcounseling (follow each subreddit's self-promotion rules; answer questions with cited data, link only when allowed).
- **(owner)** TikTok/YouTube Shorts, 3 per week: "We checked the official numbers" myth-busting (e.g., sticker price vs what families at $60K actually pay; schools on federal cash monitoring).
- Offer 3–5 NCAN-member CBOs free access in exchange for feedback.

### Days 61–90: first revenue
- Turn on IEC plan (test $29 vs $49/month); keep public-school counselor accounts free.
- **(owner)** Submit session proposals to state counselor associations and NACAC affiliate conferences (spring/fall 2027 cycles).
- Publish the first monthly **accuracy audit** (sample of numbers vs official sources).
- Expand SEO to 200+ pages if the first 20 get traffic.

### Success metrics (targets are estimates to calibrate after interviews)
| Metric | Day-90 target |
|---|---|
| Interviews completed | 25 |
| IECs in beta / paying | 50 / 15 |
| Counselor accounts (active monthly) | 100 |
| Family reports shared | 500 |
| Registered families | 2,000 |
| Week-4 retention of professionals | ≥40% |
| Accuracy audit pass rate | ≥99% of sampled numbers match source |
| Claude API cost per answered question | measured and reported weekly; plan price must cover it with margin |
| Organic search visits | 5,000/month |

---

## 9. Biggest risks

1. **OpenAI and Google give away "good enough" answers** to the student audience. Mitigation: don't compete for students on chat; win professionals on verified data.
2. **Incumbent platforms add AI** (Naviance PowerBuddy, Scoir AI, MaiaLearning AI). Mitigation: complement them (no procurement, no switching), stay faster and more accurate on data questions.
3. **Data staleness or a visible error** destroys the trust brand. Mitigation: data year on every number, "Not reported" rule, monthly audits, fast corrections page.
4. **Privacy and minors:** a multi-student workspace means handling student data (FERPA when schools are customers; COPPA for under-13s; state laws like California SOPIPA). Mitigation: store initials only, no grades tied to names, data-privacy agreement template before any school pilot. Recent sector failures (PowerSchool breach, Naviance settlement, College Board fine) make privacy a selling point, and a liability if we slip.
5. **Small IEC market and slow school sales.** Mitigation: IECs are the first revenue, not the whole business; school licenses only after counselor pull.
6. **API cost growth** from free users. Mitigation: tight free limits, caching common answers, cheaper models for simple lookups, professional plans priced above cost.
7. **Seasonality:** demand peaks Aug–Jan (applications) and Mar–Apr (decisions).
8. **Tiny team bandwidth:** the plan depends on owner-led outreach; without interviews, positioning stays a hypothesis.

---

## Appendix: method and limits
- Research done 2026-12-26 with web search summaries of public pages. Reddit threads were not directly retrievable; Reddit sentiment is reported secondhand and marked as such.
- Several prices come from third-party listings or competitor comparison sheets (noted inline) because vendors do not publish rate cards.
- No primary customer research has been done. The recommendation should be confirmed or overturned by the Day 1–30 interviews.
- Claude API spend for this research: $0.
