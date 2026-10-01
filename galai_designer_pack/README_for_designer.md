# Galai deck: read me first

You are building an 8 to 12 slide deck for the Schneider Yuva Yodha 2026 idea round. Deadline for us is 2 Oct. Nihal owns the numbers and the technical slides; you own how every slide looks and reads.

## The files, in the order to open them

1. **description_490.txt** (5 min). The 492 word summary we submit in the form. Read it once, start to finish. It is the whole argument. Every slide is one paragraph of this made visual.

2. **submission_pack.md** (30 min). Your main brief. Section 2 is the writing rules; they are not optional. Section 3 is the twelve slides: for each one, the headline sentence, what the visual is, what body text goes on it, the source footer, and which judging criterion it earns. Section 4 is the order to build in.

3. **galai_dossier.html** (30 min, open in a browser). The long version with the charts already drawn: the 24 hour load chart against tariff bands, the scenario bars, the sensitivity chart, the utilisation curve. You can recreate these in your own style, but the shapes and numbers must match. The "Red-team" section tells you what a Schneider judge attacked in the first draft; do not put any of those claims back in.

4. **results.json** (reference only). The raw numbers. When a number goes on a slide, take it from here, not from memory. Key values:
   - Baseline energy cost: Rs 10,219 per tonne, Rs 3.74 crore a year
   - Scheduler only: 5.3 percent (rigid moulding) / 6.9 percent (base, Rs 20 lakh a year) / 10.3 percent (shifts moved an hour earlier, Rs 29 lakh a year)
   - With retrofit package: 20.1 percent cost, 14.1 percent kWh per tonne, 14.1 percent CO2 per tonne (flat grid factor), Rs 63 lakh a year, Rs 28.75 lakh capex, payback under a year
   - Old tariff check: Rs 9,422 per tonne (night pattern) against Rs 10,516 (day shift). New tariff: Rs 9,982 per tonne
   - Tamil Nadu replication: 12.3 percent on the same unit under TNERC
   - Cluster: 300 units, 6 lakh tonnes, Rs 870 crore bill, Rs 32 to 63 crore a year

5. **params.py** (skim, 5 min). Every assumption with its source. If a judge could ask "where does that number come from", the answer is on a line in this file. Use the source names for slide footers: SAMEEEKSHA Kolhapur cluster profile, UNIDO Coimbatore compendium, MERC MYT order March 2025, CEA CO2 baseline v21.

6. **foundry_conversation_sheet.md** (optional). The questions we are asking a foundry owner. If Nihal gets a quote, it goes on slide 2.

## How to work

- Build slides 2, 5, 6 and 7 first. Send them to Nihal as images before doing anything else. They carry 40 percent of the score and are where design matters most.
- Then 9 and 10 (the numbers). Then 1, 3, 4, 8, 11, 12.
- Each slide gets one headline sentence that makes its point alone. Write all twelve headlines in a text file first and read them in sequence. If they do not tell the story on their own, fix them before opening the design tool.
- Read the writing rules in submission_pack.md before you type any body text. No em-dashes. None of the banned words. Short lines. Numbers with units and a source.
- Every number on a slide has a source in the footer. Every chart is to scale with axis labels.
- Wireframes on slide 6 are designed as real screens with real content, in Hindi or Marathi for the supervisor's plan. No lorem ipsum, no grey boxes.
- The word blockchain does not appear anywhere. The ledger is one small line on slide 5 labelled "future option".
- Look: foundry, not startup. Molten orange for what we change, steel blue for the baseline, everything else grey and off-white. One typeface family. No stock photos of turbines or lightbulbs, no gradients, no emoji. Real foundry photos are fine with credit.
- Export as PDF, 16:9. Check it on a phone screen; screeners read fast and small.

## What not to do

- Do not add slides on "vision", "market size" beyond slide 10, or "why now" beyond slide 2.
- Do not round 6.9 percent up to "up to 10 percent". The ranges are the credibility.
- Do not remove the "what we are not claiming" text on slide 9. It is there on purpose.
- Do not rewrite the headlines in a grander voice. Plain wins here.

Questions about a number: ask Nihal. Questions about a layout: your call.
