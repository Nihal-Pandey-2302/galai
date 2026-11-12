# Galai submission pack

Idea round, Yuva Yodha 2026. Deadline Sat 4 Oct, 23:59 IST. Submit by 2 Oct.

---

## 1. Application form fields

**Project Name:** Galai

**Challenge:** Challenge 4, Smart Manufacturing: Industrial Energy and Process Efficiency

**Project Description** (478 words, paste as is, then read it aloud once and change any sentence you would not say yourself):

India has around 5,000 small and medium foundries. Kolhapur and Sangli alone have about 300 units making 6 lakh tonnes of castings a year on an electricity bill close to Rs 870 crore. In an induction foundry, melting is more than half the power bill, and power is 15 to 30 percent of what it costs to make a casting.

For more than a decade, industrial tariffs in most states paid these units to melt at night. Owners built the whole shop around that: night shifts, night pouring crews, moulding timed to feed the night melt. Then the grid changed. India now has surplus solar at midday and a shortage in the evening, so regulators are moving the cheap hours to daytime. Maharashtra did it in April 2025. Nine to five now carries a 15 to 25 percent rebate, five to midnight costs 25 percent extra, and the old night rebate has mostly gone. Tamil Nadu has its own peak windows and other states are following.

The shop floor has not moved. Our model of a medium Kolhapur foundry shows the classic night pattern was the cheapest way to run under the old tariff, Rs 9,422 a tonne against Rs 10,516 for a plain day shift. Under the new tariff that same pattern costs Rs 9,982 a tonne and no longer beats a day shift. Units tuned to a ten year old price signal are now paying the evening surcharge on their late melts and missing the daytime rebate completely. Nobody has told them what the new tariff is worth to them, or how to rearrange a day without losing output.

Everything sold to these units today is monitoring. Ecolibrium, Enlog, Zenatix and Schneider's own Power Monitoring Expert show where the energy went. None of them decide which heat should run when.

Galai is that decision layer. It needs three inputs an owner already has: the monthly bill, the furnace and motor nameplates, and the month's tonnage. It benchmarks the unit against the BEE and UNIDO cluster norms and flags the free money first, such as an over contracted demand. It then produces a daily heat plan that pushes melting into the rebate window and out of the peak while respecting the real constraints: one furnace drawing at a time under the contract demand, moulds ready before tapping, moulds not waiting more than a few hours, fixed crew hours. Finally it ranks the retrofit measures already costed in the UNIDO tables and writes them into a pre-DPR in the format BEE's new ADEETIE scheme needs, so the unit's energy auditor can file for the subsidised audit and loan.

No new sensors. Meter data comes from the existing PowerLogic or EM6400 class meter over Modbus through a Rs 5,000 gateway, or from the DISCOM smart meter export.

For the model foundry, scheduling alone cuts energy cost per tonne by 5 to 14 percent depending on how flexible the moulding line is, about Rs 20 lakh a year with no capital. With the retrofit package it reaches 20 percent on cost, 14 percent on kWh per tonne and 14 percent on CO2 per tonne, and the Rs 29 lakh capex pays back inside a year. Across Kolhapur and Sangli that is Rs 32 to 63 crore a year. First customers are the certified energy auditors ADEETIE is funding across 60 clusters. The foundry pays nothing upfront and shares metered savings.

---

## 2. Writing rules for everything in the deck

The T&Cs have a clause about "unauthorized AI-generated content" and it is not defined. Write so a reader hears two students, not a press release.

- No em-dashes anywhere. Use a comma, a full stop, or brackets.
- Mix short sentences with long ones. Let one or two lines be blunt.
- Say "we" and "our model". Say "the owner", "the supervisor", not "stakeholders".
- Numbers with units and a source, every time. Ranges where the truth is a range.
- Banned words: leverage, seamless, robust, holistic, empower, cutting-edge, revolutionise, ecosystem, platform, AI-powered, blockchain.
- No lists of exactly three adjectives. No "not just X but Y". No rhetorical questions.
- One idea per slide. If a slide needs a paragraph to explain, it is two slides.
- Keep your drafts, commit history and notebook. That is your authorship evidence.

---

## 3. The deck: 12 slides

Format: 16:9, landscape. Every slide has one headline sentence that makes the point on its own, so a screener reading only headlines gets the whole argument. Body text is for the second read.

Design brief for the designer: this is a foundry. The visual world is molten metal, sand, steel plate, a tariff table pinned to a wall. Two colours: a hot orange for the thing we change, a cold steel blue for the baseline. Everything else grey and off-white. One typeface family, two weights. No stock photos of wind turbines, no gradients, no icons of lightbulbs. If you use a photo, make it a real Indian foundry floor (IIF, UNIDO and CSE reports have usable ones with credit). Charts are drawn to a real scale with the source under them. Every slide has a footer with the source of any number on it.

Rubric map: Impact 25, Problem 20, Architecture 20, Feasibility 20, Sustainability 15. The slide numbers in brackets show which criterion each slide is mainly earning.

---

### Slide 1. Title

**Headline:** Galai: daytime melting for India's SME foundries

Below it, one sentence: "A scheduling and audit layer for the time-of-day tariff era." Team names, college, Challenge 4. Nothing else. No tagline about the future of energy.

Visual: a single strong image, a tapping furnace or a ladle pour, cropped tight, with the title over dark metal.

### Slide 2. The tariff moved. The shop floor did not. [Problem]

**Headline:** In April 2025 Maharashtra moved the cheap hours from night to day. Foundries are still melting at night.

Visual: a 24-hour strip drawn twice. Top strip: the old MSEDCL ToD (night cheap, evening dear). Bottom strip: the new one (9 to 5 cheap, 5 to midnight dear). Over both, the same block showing when a typical foundry melts. It sits in the cheap zone on the top strip and straddles the dear zone on the bottom.

Two numbers in large type: Rs 9,422/t under the old tariff, Rs 9,982/t under the new one, same shop, same schedule.

One line of body: "Ten years of shift patterns were built for a price signal that no longer exists."

If you got an owner or vendor quote, it goes here in quotation marks with a role and district, no name.

Source footer: MERC MYT order press note, March 2025; our model.

### Slide 3. Who we are building for [Problem]

**Headline:** 300 foundries in Kolhapur and Sangli, 6 lakh tonnes a year, Rs 870 crore of electricity.

Visual: a simple diagram of a foundry day. Charge, melt, tap, pour into moulds, shake out. Mark where the electricity goes: melting is more than half. Mark what is fixed (crew hours, moulding speed, contract demand) and what can move (when each heat runs).

Three short facts in a column: energy is 15 to 30 percent of production cost; a medium unit runs two 1-tonne induction furnaces at about 1 MW each; most units have no one whose job is to read the tariff.

Say in one line that Coimbatore (600 units), Belgaum, Rajkot and the textile and ceramic clusters have the same structure, so the tool replicates.

Source footer: SAMEEEKSHA Kolhapur cluster profile; UNIDO Coimbatore compendium.

### Slide 4. What exists today, and what none of it does [Problem, Architecture]

**Headline:** Every product in this market shows where the energy went. None of them decide when the next heat should run.

Visual: a plain table. Rows: Zenatix (a Schneider company), EcoStruxure Power Monitoring Expert, Ecolibrium SmartSense, Enlog, CarbonMinus, BEE ADEETIE auditors. Columns: monitors energy, knows the ToD tariff, knows what a heat and a mould are, schedules production, writes the DPR. Ticks and blanks. Galai is the last row.

One line of body: "We read the meters these products already install. We do not replace them."

Naming Schneider's own products here is deliberate. It tells the judge you know the market and that Galai makes their installed base more valuable.

### Slide 5. Galai in one picture [Architecture]

**Headline:** Three inputs the owner already has. Three outputs the shop can act on tomorrow.

Visual: left column, three inputs (a photo of the bill, a nameplate, a tonnage figure). Centre, three boxes: Benchmark, Schedule, Retrofit roadmap. Right column, three outputs: the owner's monthly card (Rs per tonne against the cluster norm), the supervisor's one-page daily heat plan, the auditor's pre-DPR.

Under the diagram, one small line: "Cluster savings ledger (future option)". That is the only place a ledger appears in the deck.

### Slide 6. The user journey [Architecture, Feasibility]

**Headline:** The supervisor gets a printed plan at 6 am. The owner gets one number a month. The auditor gets a DPR in an afternoon.

Visual: three wireframes side by side, designed as real screens, not boxes with lorem.

1. Supervisor's heat plan: a 24-hour bar with the tariff bands shaded and ten heats placed on it, furnace A and furnace B, tap times, which moulds each heat feeds. In Marathi or Hindi, printable on A4, works with no phone.
2. Owner's monthly card on a phone: Rs per tonne this month, the cluster norm, what the evening surcharge cost him, one recommended action.
3. Auditor's screen: benchmark, ranked ECM list with capex and payback from the UNIDO table, "Export ADEETIE pre-DPR" button.

### Slide 7. Technical approach [Architecture]

**Headline:** A tariff knowledge base, a constraint model of the shop, and a solver that runs in one second.

Visual: architecture diagram, left to right. Data in: PowerLogic / EM6400 class meter over Modbus RTU through a Rs 5,000 to 8,000 gateway, or the DISCOM smart meter 15-minute export, or just the bill. Tariff knowledge base: every SERC ToD order parsed into bands and rates, versioned by order date (MSEDCL, TNERC, UPPCL, GERC first). Shop model: furnaces, contract demand, moulding rate, mould buffer, crew hours. Scheduler: mixed integer program at 15-minute resolution, cost or CO2 objective. Outputs: the three from slide 5. ERP or Tally hook for tonnage.

Two lines of body: "Runs on a laptop or a Rs 3,000 single-board computer. No cloud needed for the daily plan."

Say the emissions method in one line: CEA grid factor for the claim, hourly profile shown as upside only.

### Slide 8. What is actually new [Problem, Architecture]

**Headline:** Four things nobody has put together for a small foundry.

Four short blocks, each one sentence:

- A maintained tariff knowledge base. No open dataset of Indian industrial ToD schedules exists. We are building it.
- Foundry batch semantics inside a scheduler: heats, moulds, pouring windows, one furnace at a time. Generic energy schedulers do not know what a mould is.
- Auditor-first distribution through ADEETIE, a live Rs 1,000 crore BEE scheme, instead of selling software to owners who have never bought software.
- Honest attribution. We show what a simple rule achieves, what the solver adds on top, and what the retrofit adds after that.

### Slide 9. Expected impact [Impact, Sustainability]

**Headline:** 5 to 14 percent off energy cost per tonne with no capital. 20 percent with the retrofit package.

Visual: one horizontal bar chart. Baseline defined in a caption: medium unit, 2,880 t/yr, two 1-tonne furnaces, MSEDCL HT tariff FY2025-26, melt as moulds come. Bars: scheduler with a rigid moulding line (5.3 percent), scheduler base case (6.9 percent, Rs 20 lakh/yr), scheduler with shifts moved an hour earlier (10.3 percent, Rs 29 lakh/yr), with retrofit package (20.1 percent, Rs 63 lakh/yr, Rs 29 lakh capex, payback under a year).

Beside it, a small table: kWh per tonne, CO2 per tonne, for scheduler only (3 percent, 3.5 percent flat grid factor) and with retrofit (14 percent, 14 percent).

Under the chart, in small type but present: "What we are not claiming: no live unit has been measured yet. Every figure comes from a model calibrated to BEE and UNIDO metered audits, with every assumption named and swept. Moulding flexibility is the dominant uncertainty, so we report a range."

Then the cluster line: Rs 32 to 63 crore a year across Kolhapur and Sangli; 14 percent kWh reduction on a Rs 870 crore bill is about 1.2 lakh tonnes of CO2 a year.

Source footer: our model; SAMEEEKSHA; UNIDO; MERC; CEA v22.

### Slide 10. Feasibility and business model [Feasibility]

**Headline:** No sensors, a Rs 5,000 gateway, and a customer who is already being paid to visit the plant.

Left: bill of materials. Gateway Rs 5,000 to 8,000. Laptop or SBC. Everything else already in the shop. Install time half a day.

Centre: who pays. Auditors pay per DPR or a cluster licence. Foundries pay nothing upfront and 20 percent of metered savings. Channel: ADEETIE-empanelled auditors, Kolhapur Engineering Association, COINDIA, SIDBI 4E lenders.

Right: market. 60 ADEETIE clusters, 14 sectors. Udyam district counts for foundry, textile and ceramic units. Show the Tamil Nadu number (12 percent on the same unit under TNERC) to prove it replicates across tariffs.

One line: "Payback on the gateway is measured in weeks."

### Slide 11. Roadmap [Feasibility]

**Headline:** By 22 November we will demo a plan for one real foundry, not a mock-up.

A simple timeline in three rows.

- Now to 4 Oct: model built, tariff base for MSEDCL and TNERC, conversations with (whatever you actually did: an owner, a vendor, an auditor).
- 11 Oct to 22 Nov (prototype): web tool that takes a bill photo and nameplate list; tariff base adds UPPCL and GERC; supervisor plan in Hindi and Marathi; benchmark card; one pre-DPR export; one unit runs the plan for a week and we log the furnace.
- After: textile dyeing and ceramic kilns (same structure, different batches); auditor pilots in two clusters.

Keep the prototype scope narrow. Judges trust a small promise you will keep more than a big one.

### Slide 12. Team

**Headline:** An electronics engineer who builds data pipelines and a petroleum engineer who designs for people on a shop floor.

Two photos, two short paragraphs, written plainly.

- You: electronics engineering, data pipelines, distributed systems; winner of national and international hackathons (name two, with the year). One line on what you are building here: the tariff base, the scheduler, the meter integration.
- Teammate: fourth year petroleum engineering, process and energy background, does the design. One line: the supervisor plan, the wireframes, the owner conversations.

Do not put the word blockchain on this slide. If asked in Q&A, the answer is one sentence: "We use it only if a cluster ever needs a shared savings record that no single party controls."

---

## 4. Order of work this week

1. Paste the description into the form today so it exists. Edit later.
2. Designer: slides 1, 2, 5, 6, 7 first. These carry Problem and Architecture, 40 percent of the score.
3. You: slide 9 chart from `results.json`, slide 4 table, slide 10 numbers.
4. Both: read every headline in sequence. If the twelve headlines alone do not tell the story, fix the headlines before touching the bodies.
5. Print the deck. Look at it on paper. Screeners read fast.
