# MarketBook

A chat-style stock and sales ledger for market traders in Nigeria. Type a sale or purchase in plain language ("sold 3 ctn indomie 5k each to Iya Tunde"), confirm it, and MarketBook saves it and updates stock in big and small units (for example bags and packs).

## How to run
1. pip install -r requirements.txt
2. Create .streamlit/secrets.toml with: GEMINI_API_KEY = "your-key"
3. streamlit run app.py

## AI agents and tools used
- Cline in VS Code with qwen/qwen3-coder (OpenRouter): writing and changing code
- Claude (Anthropic): planning, writing and reviewing prompts, reviewing code
- Another AI chat assistant: code review and handover notes
- Gemini (google-genai): reads the trader's message inside the app; Python does all calculations
I reviewed every change, tested each feature, and fixed issues myself. Notes on what I asked, what went wrong and what I changed are in my log: [add link or short summary].

## Open-source code
Streamlit, google-genai, SQLite (Python standard library). No other open-source code.

## Next steps
Customer and supplier debts, fast/slow product ranking, dashboard, reminders and voice input.