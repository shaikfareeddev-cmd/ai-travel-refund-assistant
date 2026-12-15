# 10-minute demo script

**Setup (before the meeting):** run `DEMO_PASSWORD=<your choice> make demo`, open `http://localhost:8000/login.html` in two browser windows, and have `eval/results/REPORT.md` open.

## 1. The problem (1 min)
Claims arrive incomplete, and HR checks every receipt by hand. The goal is complete, traceable claims with HR still in control.

## 2. Traveller flow (4 min)
1. Sign in as **traveller**, then click **Load demo trip** (a synthetic Munich conference trip with 6 receipts).
2. **Check what we read:** every field shows where it came from ("found: Gesamtbetrag 472,00").
   - Open "Show document text" on the hotel bill. The guest name, address, e-mail, phone and card number are **masked** 🔒 before the AI ever sees them.
3. **A few questions:** only three questions, and each one says why it is asked:
   - breakfast unknown on the hotel bill
   - trip longer than approved → which days were private?
   - free conference meals
   - Answer them and the claim recalculates instantly.
4. **Journey:** a timeline rebuilt from the tickets and hotel bill, with links to each receipt.
5. **Claim draft:** each line shows the rule, the calculation and a **§ citation**. Click one and the guideline text opens.
6. **Ask about the travel rules:**
   - "Wird das Frühstück im Hotel vom Tagegeld abgezogen?" → cites §3.3.
   - "Can I bring my dog to the office?" → *Not covered – ask HR*. It abstains instead of making something up.
7. Submit. This is only possible once no blocking issue remains.

## 3. HR flow (2 min)
1. Sign in as **hr** in the second window. HR sees only submitted claims, never drafts.
2. Show the points to check (hotel over the cap, private days affect transport), the per-field evidence and the audit log.
3. "Return to traveller" requires a note. **There is no approve or pay button, on purpose** (GDPR Art. 22 and accountability).

## 4. Research (3 min)
Open `eval/results/REPORT.md`:
- **Robustness curve:** OCR, not the rules, is the bottleneck on bad scans.
- **Key finding (E4):** the dialogue makes 93 % of bad-scan claims complete, but only 10 % correct. Misread values look certain. This is exactly what the hybrid grounding tests, and why the HR evidence view matters.
- **RAG benchmark:** ablation table with CIs. German questions show the multilingual gap → hypothesis H1e.
- **Next steps:** real anonymised receipts and HR's actual rules, then run the LLM modes. The pipeline, statistics and report are ready for that.

## Likely questions
- **Why not just use ChatGPT?** Personal data and data sovereignty. Everything runs locally, and the calculation must be reproducible and auditable.
- **What if the AI is wrong?** Confidence plus grounding produce flags, the traveller confirms, and HR decides. The silent-error finding above shows we measure this rather than assume it.
- **How much does it cost to run?** A single GPU workstation or a Mac with 16–32 GB of memory is enough for 7–8B models.
