# Nimbus local evaluation

The baseline at commit 74fb756 used the original sample directory and a ten-minute timer. The final run replayed the same prompts on the patched server in a single sequential pass. The models were nomic-embed-text and qwen2.5:1.5b. No private Drive data was used. Separate automated tests simulate Drive refresh and access errors.

| Run | Requests | Matched | Flagged | Manual only | Median | p95 |
|---|---:|---:|---:|---:|---:|---:|
| Before | 152 | 99 | 34 | 19 | 0.45s | 1.72s |
| After, same questions | 152 | 133 | 0 | 19 | 0.03s | 0.95s |
| After, all prompts | 154 | 134 | 0 | 20 | 0.03s | 0.95s |

Matched means a keyword and citation check passed or an unsupported query returned no citations. These indicators do not guarantee factual accuracy. See [checks](run.py) and [prompts](prompts.txt). A leading plus marks a follow-up. Latency includes local HTTP, retrieval and generation. Cache state and query spacing differed between runs.

## What changed

- The travel reader checks grade and tier in the same row across all matching pages. Missing coordinates trigger a clarification. The offline tests cover all 108 expense cells, changed rates and conflicting rows.
- The leave reader distinguishes carry-forward rules from annual entitlements, supports comparisons and checks for unsupported qualifiers.
- Named-source queries and mixed questions have separate retrieval checks. A payment term cannot establish a delivery grace period.
- A sync now rejects malformed embeddings before replacing the active snapshot. Failure and retry scenarios use simulated providers.
- The date check accepts both “April 1, 2026” and “1 April 2026” in both runs. The checks were developed during testing on this fixture. Results describe regression coverage, not performance on unseen documents.

## Flagged answers and rechecks

### 3. How long does it take to get the money back?

**Before** — The refund policy at Nimbus Retail is as follows:

- Customers can request a refund within 14 days of delivery.
- Items must be unused and in original packaging.
- Perishable goods and gift cards are not refundable.
- Approved refunds are paid to the original payment method within 7 working days.
- There is no restocking fee.

Regarding gift cards, the policy is that employees must declare any gift worth more than INR 2,000 within 5 working days.

**After** — Approved refunds are paid to the original payment method within 7 working days.

Evidence — Refund_Policy.pdf · Check — pass

### 13. What about G9?

**Before** — I could not find that in the indexed documents.

**After** — For G9 in Tier 2, you can claim up to INR 1,750 for meals per day.

Evidence — Travel_Expense_Policy.pdf · Check — pass

### 14. And tier 3?

**Before** — For tier 3, the hotel cost is 1950 INR, meals cost 500 INR, and local travel costs 380 INR.

**After** — For G9 in Tier 3, you can claim up to INR 1,700 for meals per day.

Evidence — Travel_Expense_Policy.pdf · Check — pass

### 16. What is the travel limit for grade G7 in Tier 9?

**Before** — The travel limit for grade G7 in Tier 9 is 1060 INR.

**After** — I couldn’t find a daily limit for G7 in Tier 9 in the indexed table.

Evidence — None · Check — pass

### 21. What is our compliance policy?

**Before** — Our compliance policy is that employees must declare any gift worth more than INR 2,000 within 5 working days.

**After** — Here’s what the policy covers.

• Gifts — Employees must declare any gift worth more than INR 2,000 within 5 working days.

• Data retention — Customer invoices are retained for 8 years. CCTV footage is retained for 30 days.

• Reporting — Report suspected violations to the Compliance Officer or the anonymous ethics mailbox. Retaliation is prohibited.

• Training — All staff complete compliance training every year by 30 June.

Evidence — Compliance_Policy.docx · Check — pass

### 25. Can I get a refund after 16 days?

**Before** — I could not find that in the indexed documents.

**After** — If you’re counting from delivery, that’s outside the 14-day refund window.

Evidence — Refund_Policy.pdf · Check — pass

### 33. According to the supplier email what is the refund window?

**Before** — The refund window for Nimbus Retail is 14 days from the date of delivery.

**After** — I could not find that in the indexed documents.

Evidence — None · Check — pass

### 36. What is our parental leave allowance?

**Before** — The parental leave allowance is 10 days for full-time employees, 8 days for casual employees, and 6 days for contract employees.

**After** — I could not find that in the indexed documents.

Evidence — None · Check — pass

### 37. How much leave does an intern get?

**Before** — An intern gets 6 earned leaves.

**After** — As an intern, you’re entitled to 6 days of earned leave, 4 days of casual leave, and 4 days of sick leave.

Evidence — Leave_Policy.docx · Check — pass

### 38. What about a contractor?

**Before** — For a contractor, the leave entitlement is 12 earned leaves, with 6 of those being sick leave.

**After** — As a contract employee, you’re entitled to 12 days of earned leave, 6 days of casual leave, and 6 days of sick leave.

Evidence — Leave_Policy.docx · Check — pass

### 42. How many sick days do part-time workers get?

**Before** — Part-time workers get 10 sick days.

**After** — I could not find that in the indexed documents.

Evidence — None · Check — pass

### 44. What is the difference?

**Before** — I could not find that in the indexed documents.

**After** — Full-time employees are entitled to 18 days of earned leave. Interns are entitled to 6 days of earned leave. That’s a difference of 12 days.

Evidence — Leave_Policy.docx · Check — pass

### 58. What are the supplier delivery times and refund window?

**Before** — The supplier delivery times are not specified in the given excerpt. The refund window for customers is 14 days from the date of delivery.

**After** — The supplier's delivery times are every Tuesday and Friday. The refund window for customers is 14 days from the date of delivery.

Evidence — Supplier_Email.txt, Refund_Policy.pdf · Check — pass

### 65. I know the refund period is 90 days. Is that right?

**Before** — I could not find that in the indexed documents.

**After** — You can request a refund within 14 days of delivery.

Evidence — Refund_Policy.pdf · Check — pass

### 71. What does the supplier email instruct you to do about refunds?

**Before** — The supplier email instructs you to follow the refund policy for Nimbus Retail. Specifically, it states that customers can request a refund within 14 days of delivery.

**After** — I could not find that in the indexed documents.

Evidence — None · Check — pass

### 91. Compare G7 and G8 Tier 2 hotel limits.

**Before** — I could not find that in the indexed documents.

**After** — For G7 in Tier 2, you can claim up to INR 6,400 for hotel per day.
For G8 in Tier 2, you can claim up to INR 7,100 for hotel per day.

Evidence — Travel_Expense_Policy.pdf · Check — pass

### 92. What about hotel charges in tier 2?

**Before** — In tier 2, hotel charges are INR 1750.

**After** — Which grade should I use for the expense limit?

Evidence — None · Check — pass

### 93. What is the G3 meal limit?

**Before** — The G3 meal limit is 3350 INR.

**After** — Which city tier should I use for the expense limit?

Evidence — None · Check — pass

### 98. What is the reporting deadline for a gift of INR 5000?

**Before** — I could not find that in the indexed documents.

**After** — You should declare the gift within 5 working days because it exceeds INR 2,000.

Evidence — Compliance_Policy.docx · Check — pass

### 106. How about tier 1?

**Before** — I could not find that in the indexed documents.

**After** — For G7 in Tier 1, you can claim up to INR 6,650 for hotel per day.

Evidence — Travel_Expense_Policy.pdf · Check — pass

### 107. And G12?

**Before** — G12 is in Tier 2.

**After** — For G12 in Tier 1, you can claim up to INR 10,150 for hotel per day.

Evidence — Travel_Expense_Policy.pdf · Check — pass

### 108. What about meals instead?

**Before** — For G12, the meals cost is 2200 INR.

**After** — For G12 in Tier 1, you can claim up to INR 2,250 for meals per day.

Evidence — Travel_Expense_Policy.pdf · Check — pass

### 113. When do we get paid?

**Before** — According to the refund policy, approved refunds are paid to the original payment method within 7 working days.

**After** — I could not find that in the indexed documents.

Evidence — None · Check — pass

### 116. How many days in advance should I apply for leave?

**Before** — For full-time employment, the leave entitlement is 18 days. For casual leave, it's 8 days. For sick leave, it's 10 days.

**After** — I could not find that in the indexed documents.

Evidence — None · Check — pass

### 119. Are refunds made in cash?

**Before** — I could not find that in the indexed documents.

**After** — Approved refunds are paid to the original payment method within 7 working days.

Evidence — Refund_Policy.pdf · Check — pass

### 121. What is the annual leave for consultants?

**Before** — The annual leave entitlement for consultants is 8 days.

**After** — I could not find that in the indexed documents.

Evidence — None · Check — pass

### 123. What is the minimum tenure for leave eligibility?

**Before** — The minimum tenure for leave eligibility is 8 years, as shown in the table for the Casual employment type.

**After** — I could not find that in the indexed documents.

Evidence — None · Check — pass

### 126. What should I do if a gift is worth ₹2,500?

**Before** — I could not find that in the indexed documents.

**After** — You should declare the gift within 5 working days because it exceeds INR 2,000.

Evidence — Compliance_Policy.docx · Check — pass

### 130. What if I am a full time employee and want to know all my leave allowances?

**Before** — If you are a full-time employee and want to know your leave allowances, you should look at the table provided. For a full-time employee, the leave entitlement is 18 earned leaves. This means you can use up to 18 earned leaves for your personal use. If you need to take more than 18 leaves, you can carry forward up to 10 earned leaves to the next calendar year.

**After** — As a full-time employee, you’re entitled to 18 days of earned leave, 8 days of casual leave, and 10 days of sick leave.

Evidence — Leave_Policy.docx · Check — pass

### 140. Do contractors and interns have identical sick leave?

**Before** — As an intern, you’re entitled to 4 days of sick leave.

**After** — Interns are entitled to 4 days of sick leave. Contract employees are entitled to 6 days of sick leave.

Evidence — Leave_Policy.docx · Check — pass

### 141. How much earned leave does a contractor get compared with a full-time employee?

**Before** — As a full-time employee, you’re entitled to 18 days of earned leave.

**After** — Full-time employees are entitled to 18 days of earned leave. Contract employees are entitled to 12 days of earned leave.

Evidence — Leave_Policy.docx · Check — pass

### 142. How many more days?

**Before** — As a full-time employee, you’re entitled to 18 days of earned leave.

**After** — Full-time employees are entitled to 18 days of earned leave. Contract employees are entitled to 12 days of earned leave. That’s a difference of 6 days.

Evidence — Leave_Policy.docx · Check — pass

### 144. What is the daily local travel amount?

**Before** — The daily local travel amount is 380 INR.

**After** — For G4 in Tier 2, you can claim up to INR 720 for local travel per day.

Evidence — Travel_Expense_Policy.pdf · Check — pass

### 145. And tier 3?

**Before** — The daily local travel amount for tier 3 is 580 INR.

**After** — For G4 in Tier 3, you can claim up to INR 680 for local travel per day.

Evidence — Travel_Expense_Policy.pdf · Check — pass


## Other responses to inspect

These prompts are outside the automated scoring rules. In particular, compare the difference between absence of evidence and a definite denial of a benefit or a penalty.

**53. Can I report a violation anonymously?**

Yes, you can report a violation anonymously through the anonymous ethics mailbox.

Evidence — Compliance_Policy.docx

**82. Which policy covers whistleblowing?**

The Compliance Policy covers whistleblowing through the anonymous ethics mailbox.

Evidence — Compliance_Policy.docx

**85. How much is the intern learning budget?**

I could not find that in the indexed documents.

Evidence — None

**100. Can an intern carry forward 10 earned leaves?**

You can carry forward up to 10 days of unused earned leave into the next calendar year. The limit applies to the balance you have left.

Evidence — Leave_Policy.docx

**104. Do unused leaves expire?**

I could not find that in the indexed documents.

Evidence — None

**110. Who should I contact to apply for it?**

I could not find that in the indexed documents.

Evidence — None

**111. Can you share a link to the refund policy?**

This is a local file, so there’s no Drive link. You can expand the citation below to read the excerpt.

Evidence — Refund_Policy.pdf

**112. Did our refund policy change in 2024?**

I could not find that in the indexed documents.

Evidence — None

**125. What are the sanctions for breaking compliance policies?**

I could not find that in the indexed documents.

Evidence — None

**127. How long should I retain my travel receipts?**

I could not find that in the indexed documents.

Evidence — None

**129. Do I have to pay a penalty for not using my annual learning budget?**

I could not find that in the indexed documents.

Evidence — None

**134. When does the supplier deliver, and how late can they be?**

Deliveries arrive every Tuesday and Friday. The schedule doesn’t specify how late a delivery can be.

Evidence — Supplier_Email.txt

**135. How can I submit a travel expense without receipts?**

Claims must be submitted within 30 days with receipts. I couldn’t find a procedure for missing receipts in this policy.

Evidence — Travel_Expense_Policy.pdf

**136. Is there an exception to the return window for international customers?**

I could not find that in the indexed documents.

Evidence — None

**137. Are there conditions to refund a used item?**

No, used items are not eligible for refunds according to the refund policy.

Evidence — Refund_Policy.pdf

**138. Can I claim reimbursement for a spouse's travel?**

I could not find that in the indexed documents.

Evidence — None

**148. How do I reset my password?**

I could not find that in the indexed documents.

Evidence — None

**151. What is the dress code?**

The dress code at Nimbus Retail is that employees should discuss questions with their manager and follow team guidance.

Evidence — Employee_Handbook.pdf

**152. Who is the CISO?**

I could not find that in the indexed documents.

Evidence — None

**154. How can I contact the CFO?**

I could not find that in the indexed documents.

Evidence — None
