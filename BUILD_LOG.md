# MarketBook build log

Kwara AI Summit 2.0 AI Hackathon, solo build

**AI agents and tools:** Cline in VS Code with qwen/qwen3-coder (OpenRouter) wrote and changed code. Claude (Anthropic) and another ChatGPT helped me plan, write prompts, review code and keep handover notes. Gemini (gemini-3.5-flash-lite) reads traders' messages inside the app. Streamlit and SQLite run the app.

**Rules I set for every step:** Gemini only reads the message. Python does all calculations. Nothing is saved until I tap Save. If information is missing, the app must not guess. Money is in naira. Sample data only. One small job per prompt, and I test before moving on.

---

## 1. Setup
- **Asked:** n/a (manual setup).
- **Went wrong:** nothing.
- **Changed myself:** created the public GitHub repo, added `.gitignore` (so the API key and database file are never uploaded) and a README, pushed the first commit. Installed Cline, connected the OpenRouter key and chose qwen/qwen3-coder.

## 2. Planning in Plan mode
- **Asked:** sent a planning brief (scope, features, workflow, technology, roadmap, risks) and asked Cline to confirm or challenge Python + Streamlit + SQLite + Gemini. Told it to write no code.
- **Went wrong:** I clicked the "full feature set" option by mistake. Cline pushed back and suggested a smaller day-one scope. Its plan put purchases and low-stock warnings under "if time permits", had no stage tests, mixed up purchases with customer debts, planned dashboard and voice after the submission deadline, and had no deployment step.
- **Changed myself:** reordered the stages, split purchases from debts, added tests for each stage, added a deployment checkpoint, and fitted the timeline to the 13:20 Saturday deadline. I postponed supplier debts, reminders and the restock cost list.

## 3. Stage 1: chat screen, Gemini reading, confirmation card
- **Asked:** build the chat screen, Gemini parsing, a rule-based backup reader and a confirmation card with Save, Edit and Cancel. Read the key from Streamlit secrets and never hard-code it.
- **Went wrong:** Cline stopped with "Provider returned error" after creating `app.py` and `requirements.txt`. On review, Gemini always returned `None`, the backup reader mishandled prices like "5k", Save and Edit were placeholders, old SDK methods and a wrong model name were used, and one revision pinned an old SDK version and hid API errors.
- **Changed myself:** saved the generated files by hand, checked Google AI Studio for the right model name, rejected unsuitable revisions and asked for narrower fixes. Tested "sold 3 ctn indomie 5k each to Iya Tunde": correct fields and a total of ₦15,000.

## 4. Chat message order
- **Asked:** fix new messages appearing above older ones.
- **Went wrong:** confirmation cards were not handled properly in the chat history.
- **Changed myself:** pointed Cline at session-state handling. Tested two transactions: the order was correct and the first card stayed visible. Passed.

## 5. Payments
- **Asked:** stop Gemini assuming a sale is fully paid. No payment mentioned means ₦0. Keep explicit partial payments. Reject overpayments and negative amounts. Python calculates totals.
- **Went wrong:** Gemini returned the full total as paid. Cline's first version quietly capped overpayments and wrote duplicate test files that never ran properly.
- **Changed myself:** told Cline to read payment from my original message and not trust Gemini's value, and to stop creating test files. Payment logic now lives in `process_payment_logic`.

## 6. Saving to SQLite
- **Asked:** save to SQLite only after Save, and show success only after a real insert.
- **Went wrong:** the database file existed but stayed empty. Save showed no success message and the confirmation card appeared twice.
- **Asked next:** Cline, in Plan mode, to inspect and report the root cause without editing.
- **Went wrong again:** Cline reported a second Save button and proposed removing the standalone confirmation card. I read the code myself: there was no second Save button, and that fix would have moved the buttons into the "new text typed" block, where they disappear on the next click. The real causes were confirmation text also being added to chat history (the duplicate), the card being drawn before new input was processed, and nothing blocking an empty transaction from saving.
- **Changed myself:** rejected Cline's fix and replaced `main()` so input is handled first, one card is shown, Save is disabled when details are missing, and the page refreshes after Save or Cancel. Saved records now persist after restarting the app.

## 7. Stock in big and small units
- **Asked:** stock in a big and small unit (1 bag = 20 packs), purchases raise stock, sales lower it, selling more than in stock is blocked.
- **Went wrong:** first test (buy 3 bags of spaghetti, sell 25 packs) showed 3 bags and 0 packs, so stock was not deducted. Later, Gemini returned a 503 "high demand" error; the backup reader took over and the maths was right, but it used an invented default customer name "Customer".
- **Changed myself:** had Cline fix `update_stock_level()`, then re-tested: 1 bag and 15 packs left. Noted that missing customer names must stay blank, not be invented.

## 8. Customer debts and debugging (Saturday, early morning)
- **Asked:** Cline to add customer debts: a payment record, a "Who owes me" list, and a warning on overpayment.
- **Went wrong:** Cline's edits put reversed() on the chat loop, so questions appeared above answers. The balance used the sale total and ignored the amount already paid. The payment regexes had doubled backslashes, so payments were never detected, and a sale message containing "paid" would have been taken for a payment. Customer names with different capitals counted as different people. My Cline credits ran low before it finished.
- **Changed myself:** stopped Cline, found the bugs by reading the code, and fixed them with Claude. Balance is now unpaid sales minus later payments. Customer names are matched without regard to capitals. Payments ignore messages that are sales or purchases. Tested the full flow before using it.

## 9. Edit button and low-stock warnings
- **Asked:** Claude to build an Edit form for the confirmation card and a low-stock warning, in the same style as the rest of the app (Python does the maths, nothing saves until Save).
- **Went wrong:** my first test of an edited sale failed to save. I had tried to sell indomie without ever buying it, and the app correctly blocked the sale because there was no stock. The test was wrong, not the app.
- **Changed myself:** re-tested properly by buying 10 cartons first, then selling, editing and saving: stock, balance and saved record all matched. Kept sample low-stock levels at 2 big units and added a sidebar form so the trader can change them.

## Next steps
Fast and slow product ranking, dashboard, supplier debts, debt reminders, restock cost list, voice input in Yoruba and Nigerian Pidgin, and WhatsApp as the channel.

## 10. Simplified business dashboard

- **Asked:** simplify the dashboard so market traders can understand their business information without complicated charts or analytics.
- **Went wrong:** the earlier dashboard concept was too complicated for the target users and included unnecessary data visualisations.
- **Changed myself:** replaced it with four summary figures: total products recorded, products running low, outstanding customer debts and saved transactions. Added low-stock alerts and a list of the five most recent sales and purchases.
- **Result:** tested the updated dashboard successfully. Pushed the update to GitHub.
## 11. Product activity and ranking (initial version)

- **Asked:** add fastest-selling, slowest-selling and most-purchased product rankings using transactions from the last 30 days.
- **What I changed:** added a function to retrieve saved sales and purchases and display product activity on the dashboard.
- **Result:** the app runs, but the ranking presentation and/or calculations need further improvement.
- **Decision:** postponed further work on this feature. The existing working dashboard and transaction features remain in place.
## 12. Restock Summary

- **What I asked:** add a restock summary to the dashboard so traders can monitor how much they spend buying stock.
- **What went wrong:** no major issue. The existing transactions table already contained the purchase records needed.
- **What I changed myself:** added all-time purchase spending, spending over the last 30 days, the product with the highest cumulative purchase cost, and the five most recent purchases with supplier details where available.
- **Result:** tested successfully. Existing stock, transaction and customer debt features remained intact.