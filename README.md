# MarketBook

A chat-style stock and debt ledger for market traders in Nigeria.

**Live demo:** https://marketbook.streamlit.app/

Many traders keep stock, sales and debts in a notebook or in their head, so counts drift and nobody is sure who owes what. MarketBook lets a trader type a sale, a purchase or a payment the way she would say it, checks it with her, and then keeps the records.

## What it does

- **Type it in plain language.** For example: `sold 3 ctn indomie 5k each to Iya Tunde, she paid 20k`. English and Nigerian Pidgin shorthand such as `5k` and `ctn` are understood.
- **Confirm before saving.** The app shows what it understood (product, quantity, price, customer, amount paid, balance). Nothing is saved until the trader taps Save.
- **Stock in big and small units.** One bag of spaghetti is 20 packs, one carton of noodles is 40 pieces, one sack of rice is 50 kg. 3 bags minus 25 packs leaves 1 bag and 15 packs. Selling more than is in stock is blocked.
- **Customer debts and payments.** A sale with part payment leaves a balance. A later message such as `Iya Tunde paid 25k` reduces it. A payment bigger than the balance cannot be saved.
- **Edit before saving.** If the app misread something, the trader taps Edit, corrects the product, quantity, unit, price, customer or amount paid, and the app recalculates the total and balance.
- **Low-stock warnings.** Each product has a warning level (set in the sidebar). When stock falls below it, the app warns after the sale and in the sidebar.
- **Always in view.** The sidebar shows low-stock warnings, current stock, who owes money, and the saved transactions with the price for each item.

Sample data only. No real customer details are used.

## How it works

- **Gemini reads the message.** It only turns the sentence into fields (product, quantity, unit, price, customer). If Gemini is unavailable, a simple rule-based reader takes over.
- **Python does all the maths.** Totals, payments, balances and stock are calculated by the app, never by the AI.
- **SQLite stores the records.**
- **Nothing is invented.** Missing details are left blank, and a transaction with missing details cannot be saved.

## How to run

1. Install the requirements: `pip install -r requirements.txt`
2. Create a file `.streamlit/secrets.toml` containing: `GEMINI_API_KEY = "your-key"` (never commit this file)
3. Start the app: `streamlit run app.py`

## AI agents and tools used

- **Cline** (in VS Code) with **qwen/qwen3-coder** through OpenRouter: wrote and changed the first versions of the code.
- **Claude** (Anthropic): planning, writing prompts, reviewing code, finding bugs, and writing the corrected final code.
- **Another AI chat assistant:** code review and handover notes.
- **Gemini API** (`gemini-3.5-flash-lite`): reads the trader's message inside the app.
- **Streamlit** and **SQLite** run the app.

I reviewed every change, tested each feature, rejected agent fixes that would have broken the app, and fixed problems myself. What I asked, what went wrong and what I changed are recorded in [BUILD_LOG.md](BUILD_LOG.md).

## Open-source code

Streamlit, google-genai and SQLite (part of Python). No other open-source code was copied.

## Known limits

- On the free cloud host, saved records may reset when the app restarts.
- No login: the demo is for one sample trader.

## Next steps
Fastest-selling and slowest-selling product ranking.

Supplier debts.

Debt reminders.

Restock cost list.

Voice input in Yoruba and Nigerian Pidgin.

WhatsApp as a channel.