import json
import os
import re
import sqlite3
import time

import streamlit as st
from google import genai

# ---------------------------------------------------------------
# Settings
# ---------------------------------------------------------------
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "marketbook.db")
GEMINI_MODEL = "gemini-3.5-flash-lite"

# Gemini client (the key is read from .streamlit/secrets.toml)
try:
    API_KEY = st.secrets["GEMINI_API_KEY"]
    client = genai.Client(api_key=API_KEY)
    gemini_enabled = True
except Exception:
    API_KEY = ""
    client = None
    gemini_enabled = False

UNIT_ALIASES = {
    "ctn": "carton", "ctns": "carton", "cartons": "carton",
    "bags": "bag", "sacks": "sack", "packs": "pack",
    "pieces": "piece", "pcs": "piece", "pc": "piece",
    "crates": "crate", "bottles": "bottle", "tins": "tin",
    "bundles": "bundle", "kgs": "kg",
}
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
UNIT_PATTERN = r"(?:ctns?|cartons?|bags?|sacks?|packs?|pieces?|pcs?|crates?|bottles?|tins?|bundles?|kgs?)"
STOP = r"(?:to|for|at|from|each|per|she|he|they|who|and|paid|owes|owing|on|but)"
MONEY = r"\d[\d,]*(?:\.\d+)?\s*k?"
NAME = r"[a-z]+(?:\s+[a-z]+)?"
NOT_NAMES = {"she", "he", "they", "i", "we", "customer", "someone", "who", "it"}

# Products set up at startup: (product, big unit, small unit, small units per big unit)
SAMPLE_PRODUCTS = [
    ("noodles", "carton", "piece", 40),
    ("indomie", "carton", "piece", 40),
    ("rice", "sack", "kg", 50),
    ("spaghetti", "bag", "pack", 20),
]


# ---------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------
def naira(amount):
    return f"₦{amount:,.0f}"


def fmt_qty(value):
    value = float(value)
    return str(int(value)) if value.is_integer() else str(value)


def safe_error(error):
    """Short error text that never contains the API key."""
    message = f"{type(error).__name__}: {error}"
    if API_KEY:
        message = message.replace(API_KEY, "***")
    return message[:300]


def parse_money(text):
    """Turn '5k', '5,000', '2.5k' into a number. Returns None if no number."""
    if text is None:
        return None
    cleaned = str(text).lower().replace("₦", " ")
    match = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(k)?\b", cleaned)
    if not match:
        return None
    value = float(match.group(1).replace(",", ""))
    if match.group(2):
        value *= 1000
    return value


def to_number(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return parse_money(value)


def normalize_unit(unit):
    unit = str(unit or "").strip().lower()
    return UNIT_ALIASES.get(unit, unit)


# ---------------------------------------------------------------
# Database
# ---------------------------------------------------------------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            product TEXT NOT NULL,
            quantity REAL NOT NULL,
            unit TEXT NOT NULL,
            price_per_unit REAL NOT NULL,
            total_amount REAL NOT NULL,
            amount_paid REAL NOT NULL,
            customer TEXT,
            date_created TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_units (
            product TEXT PRIMARY KEY,
            big_unit TEXT NOT NULL,
            big_unit_name TEXT NOT NULL,
            small_unit TEXT NOT NULL,
            small_unit_name TEXT NOT NULL,
            ratio INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_levels (
            product TEXT PRIMARY KEY,
            big_units INTEGER NOT NULL DEFAULT 0,
            small_units INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer TEXT NOT NULL,
            amount REAL NOT NULL,
            date_created TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_minimums (
            product TEXT PRIMARY KEY,
            min_big REAL NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def init_sample_data():
    """Create the sample product settings if they are not there yet."""
    conn = sqlite3.connect(DB_PATH)
    for product, big, small, ratio in SAMPLE_PRODUCTS:
        conn.execute(
            """
            INSERT OR IGNORE INTO stock_units
            (product, big_unit, big_unit_name, small_unit, small_unit_name, ratio)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (product, big, big, small, small, ratio),
        )
        conn.execute(
            "INSERT OR IGNORE INTO stock_minimums (product, min_big) VALUES (?, ?)",
            (product, 2),
        )
    conn.commit()
    conn.close()


def save_transaction_to_db(data):
    """Returns (True, "") if saved, or (False, error message)."""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            """
            INSERT INTO transactions
            (action, product, quantity, unit, price_per_unit,
             total_amount, amount_paid, customer)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.get("action"),
                data.get("product"),
                data.get("quantity"),
                data.get("unit"),
                data.get("price_per_unit"),
                data.get("total_amount", 0),
                data.get("amount_paid", 0),
                data.get("customer"),
            ),
        )
        conn.commit()
        conn.close()
        return True, ""
    except Exception as error:
        return False, f"Database error: {error}"


def save_payment_to_db(customer, amount):
    """Returns (True, "") if saved, or (False, error message)."""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT INTO payments (customer, amount) VALUES (?, ?)",
            (customer, amount),
        )
        conn.commit()
        conn.close()
        return True, ""
    except Exception as error:
        return False, f"Database error: {error}"


def get_customer_balance(customer):
    """What the customer still owes: unpaid part of sales minus later payments."""
    try:
        conn = sqlite3.connect(DB_PATH)
        owed = conn.execute(
            """
            SELECT COALESCE(SUM(total_amount - amount_paid), 0)
            FROM transactions
            WHERE action = 'sale' AND LOWER(customer) = LOWER(?)
            """,
            (customer,),
        ).fetchone()[0]
        paid_later = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE LOWER(customer) = LOWER(?)",
            (customer,),
        ).fetchone()[0]
        conn.close()
        return round(owed - paid_later, 2)
    except Exception:
        return 0


def get_all_customer_balances():
    """Customers who still owe money, biggest balance first."""
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            """
            SELECT customer, ROUND(SUM(owed), 2) AS balance FROM (
                SELECT customer, total_amount - amount_paid AS owed
                FROM transactions
                WHERE action = 'sale' AND customer IS NOT NULL AND customer != ''
                UNION ALL
                SELECT customer, -amount AS owed FROM payments
            )
            GROUP BY LOWER(customer)
            HAVING ROUND(SUM(owed), 2) > 0
            ORDER BY balance DESC
            """
        ).fetchall()
        conn.close()
        return rows
    except Exception:
        return []


def get_product_units(product):
    """Returns (big_unit_name, small_unit_name, ratio) or None."""
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            "SELECT big_unit_name, small_unit_name, ratio FROM stock_units WHERE product = ?",
            (product,),
        ).fetchone()
        conn.close()
        return row
    except Exception:
        return None


def set_product_units(product, big_unit_name, small_unit_name, ratio):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_units
            (product, big_unit, big_unit_name, small_unit, small_unit_name, ratio)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (product, big_unit_name, big_unit_name, small_unit_name, small_unit_name, ratio),
        )
        conn.commit()
        conn.close()
        return True
    except Exception:
        return False


def get_stock_level(product):
    """Returns (big_units, small_units), or (0, 0) if none."""
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            "SELECT big_units, small_units FROM stock_levels WHERE product = ?",
            (product,),
        ).fetchone()
        conn.close()
        return row if row else (0, 0)
    except Exception:
        return (0, 0)


def update_stock_level(product, big_units_change, small_units_change):
    """Change the stock of a product. Returns the new (big_units, small_units)."""
    try:
        current_big, current_small = get_stock_level(product)
        unit_config = get_product_units(product)
        if not unit_config:
            new_big = max(0, current_big + big_units_change)
            new_small = max(0, current_small + small_units_change)
        else:
            _, _, ratio = unit_config
            total_now = current_big * ratio + current_small
            total_change = big_units_change * ratio + small_units_change
            total_new = max(0, total_now + total_change)
            new_big = total_new // ratio
            new_small = total_new % ratio

        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT OR REPLACE INTO stock_levels (product, big_units, small_units) VALUES (?, ?, ?)",
            (product, new_big, new_small),
        )
        conn.commit()
        conn.close()
        return (new_big, new_small)
    except Exception:
        return (0, 0)


def apply_stock_change(data):
    """After a saved purchase or sale, move the stock. A first purchase of a
    new product creates its stock in the unit that was entered."""
    product = data.get("product")
    quantity = data.get("quantity") or 0
    unit = str(data.get("unit") or "").lower()
    action = data.get("action")

    config = get_product_units(product)
    if not config and action == "purchase":
        set_product_units(product, unit or "unit", unit or "unit", 1)
        config = get_product_units(product)
    if not config:
        return

    big_name = config[0].lower()
    sign = 1 if action == "purchase" else -1
    if unit == big_name:
        update_stock_level(product, sign * quantity, 0)
    else:
        update_stock_level(product, 0, sign * quantity)


def fmt_stock_level(product):
    try:
        unit_config = get_product_units(product)
        if not unit_config:
            return "Not set up"
        big_name, small_name, _ = unit_config
        big_units, small_units = get_stock_level(product)
        if big_name == small_name:
            return f"{fmt_qty(big_units)} {big_name}"
        return f"{fmt_qty(big_units)} {big_name}(s) and {fmt_qty(small_units)} {small_name}(s)"
    except Exception:
        return "Error getting stock level"


def validate_sale_against_stock(product, quantity, unit):
    """Returns (valid, error message)."""
    try:
        unit_config = get_product_units(product)
        if not unit_config:
            return False, (
                f"There is no stock recorded for '{product}' yet. "
                "Record a purchase of it first."
            )
        big_name, small_name, ratio = unit_config
        current_big, current_small = get_stock_level(product)
        total_small = current_big * ratio + current_small

        sale_small = quantity
        if str(unit).lower() == big_name.lower():
            sale_small = quantity * ratio

        if sale_small > total_small:
            return False, (
                f"Not enough stock. You have {fmt_stock_level(product)}, "
                f"but you are trying to sell {fmt_qty(quantity)} {unit}."
            )
        return True, ""
    except Exception as error:
        return False, f"Error checking stock: {error}"


def get_recent_transactions(limit=10):
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT id, action, product, quantity, unit, price_per_unit,
                       total_amount, amount_paid, customer
                FROM transactions ORDER BY id DESC LIMIT ?
            ) ORDER BY id ASC
            """,
            (limit,),
        ).fetchall()
        conn.close()
        return rows
    except Exception:
        return []


def get_minimum(product):
    """Low-stock level for a product, in big units (None if not set)."""
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            "SELECT min_big FROM stock_minimums WHERE product = ?", (product,)
        ).fetchone()
        conn.close()
        return row[0] if row else None
    except Exception:
        return None


def set_minimum(product, min_big):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT OR REPLACE INTO stock_minimums (product, min_big) VALUES (?, ?)",
            (product, min_big),
        )
        conn.commit()
        conn.close()
        return True
    except Exception:
        return False


def is_low_stock(product):
    """True if stock is below the low-stock level the trader set."""
    minimum = get_minimum(product)
    config = get_product_units(product)
    if minimum is None or not config:
        return False
    ratio = config[2]
    big, small = get_stock_level(product)
    return (big * ratio + small) < minimum * ratio


def low_stock_message(product):
    config = get_product_units(product)
    return (
        f"Low stock: {product.title()} is down to {fmt_stock_level(product)} "
        f"(warning level: below {fmt_qty(get_minimum(product))} {config[0]})."
    )


def get_all_stock():
    """Names of all products that have a stock record."""
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute("SELECT product FROM stock_levels ORDER BY product").fetchall()
        conn.close()
        return [row[0] for row in rows]
    except Exception:
        return []


# ---------------------------------------------------------------
# Reading the trader's message
# ---------------------------------------------------------------
def parse_transaction_with_gemini(text):
    """Returns (result, error). result is None if Gemini could not be used."""
    if not gemini_enabled:
        return None, "Gemini key not found in .streamlit/secrets.toml"

    prompt = f"""You read short messages from Nigerian market traders (English or Nigerian Pidgin) and extract ONE transaction.
Return one JSON object with exactly these fields:
- action: "sale" or "purchase"
- product: product name, for example "indomie"
- quantity: a number
- unit: unit such as carton, bag, sack, pack, piece, kg
- price_per_unit: a number in naira (k means thousand, so 5k = 5000; ctn means carton)
- customer: customer or supplier name, or "" if none
Do not guess. If a value is not in the message, use null (or "" for text).
Message: "{text}"
Return only the JSON."""

    last_error = "Gemini parsing failed"
    for attempt in range(2):  # the original try, plus one retry
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config={"response_mime_type": "application/json"},
            )
            if not response or not response.text:
                last_error = "empty answer from Gemini"
            else:
                data = json.loads(response.text)
                if isinstance(data, list) and len(data) == 1:
                    data = data[0]
                if not isinstance(data, dict):
                    last_error = "unexpected answer format from Gemini"
                else:
                    action = str(data.get("action") or "").strip().lower()
                    if action not in ("sale", "purchase"):
                        return None, "no clear sale or purchase found"
                    result = {
                        "action": action,
                        "product": str(data.get("product") or "").strip().lower(),
                        "quantity": to_number(data.get("quantity")) or 0,
                        "unit": str(data.get("unit") or "").strip().lower(),
                        "price_per_unit": to_number(data.get("price_per_unit")) or 0,
                        "customer": str(data.get("customer") or "").strip().title(),
                        "amount_paid": 0,
                    }
                    return result, ""
        except Exception as error:
            last_error = safe_error(error)
        if attempt == 0:
            time.sleep(2)
    return None, last_error


def backup_parser(text):
    """Simple rule-based reader, used only if Gemini is not available."""
    t = text.lower().replace("₦", " ").strip()
    for word, number in NUMBER_WORDS.items():
        t = re.sub(rf"\b{word}\b", str(number), t)

    result = {
        "action": "sale",
        "product": "",
        "quantity": 0,
        "unit": "",
        "price_per_unit": 0,
        "customer": "",
        "amount_paid": 0,
    }

    if re.search(r"\b(bought|buy|purchased|purchase)\b", t):
        result["action"] = "purchase"

    quantity_match = re.search(rf"(\d+(?:\.\d+)?)\s*({UNIT_PATTERN})\b", t)
    if quantity_match:
        result["quantity"] = float(quantity_match.group(1))
        result["unit"] = normalize_unit(quantity_match.group(2))
        after = t[quantity_match.end():]
        product_match = re.match(
            rf"\s*(?:of\s+)?([a-z][a-z ]*?)(?=\s+{STOP}\b|\s*@|\s+\d|,|\.|$)",
            after,
        )
        if product_match:
            result["product"] = product_match.group(1).strip()
    else:
        product_match = re.search(
            r"\b(?:sold|sell|bought|buy|purchased)\s+([a-z][a-z ]*?)\s+(?:to|from)\b", t
        )
        if product_match:
            result["product"] = product_match.group(1).strip()

    price_patterns = [
        r"\beach\s+\w+\s+(?:costs?|is|at)\s*(\d[\d,]*(?:\.\d+)?\s*k?)\b",
        r"(?:\beach|\bper\s+\w+|\bat|@|\bfor)\s*(\d[\d,]*(?:\.\d+)?\s*k?)\b",
        r"(\d[\d,]*(?:\.\d+)?\s*k?)\s*(?:naira\s*)?(?:each|per|a piece)\b",
    ]
    for pattern in price_patterns:
        price_match = re.search(pattern, t)
        if price_match:
            price = parse_money(price_match.group(1))
            if price:
                result["price_per_unit"] = price
                break

    customer_match = re.search(
        rf"\b(?:to|from)\s+((?!{STOP}\b)[a-z]+(?:\s+(?!{STOP}\b)[a-z]+)?)", t
    )
    if customer_match:
        result["customer"] = customer_match.group(1).strip().title()

    return result


def parse_payment_message(text):
    """Reads messages like 'Iya Tunde paid 25k'. Returns (customer, amount),
    or (None, None) if the message is not a payment."""
    t = text.lower().replace("₦", " ").strip()

    # A sale or purchase is never a payment message
    if re.search(r"\b(sold|sell|bought|buy|purchased|purchase)\b", t):
        return None, None

    patterns = [
        ("name", "amount", r"^(" + NAME + r")\s+(?:paid|gave)\s+(?:me\s+)?(" + MONEY + r")\b"),
        ("amount", "name", r"(?:received|got)\s+(" + MONEY + r")\s+from\s+(" + NAME + r")\b"),
        ("amount", "name", r"payment\s+(?:of\s+)?(" + MONEY + r")\s+from\s+(" + NAME + r")\b"),
        ("name", "amount", r"payment\s+from\s+(" + NAME + r")\s+(?:of\s+)?(" + MONEY + r")\b"),
    ]
    for first, second, pattern in patterns:
        match = re.search(pattern, t)
        if match:
            parts = {first: match.group(1), second: match.group(2)}
            name = parts["name"].strip()
            amount = parse_money(parts["amount"])
            if amount and name.split()[0] not in NOT_NAMES:
                return name.title(), amount
    return None, None


def process_payment_logic(text, result):
    """Python decides the total and the amount paid. Returns (result, error)."""
    t = text.lower().replace("₦", " ")
    quantity = result.get("quantity") or 0
    price = result.get("price_per_unit") or 0
    total = quantity * price

    if re.search(
        r"\b(fully paid|paid in full|paid full|full payment|payment completed|complete payment)\b", t
    ):
        paid = total
    elif re.search(r"\b(paid half|half paid|half payment)\b", t):
        paid = total / 2
    else:
        paid_match = re.search(
            r"(?:paid|payment of|deposited|deposit)\s*(?:me\s*)?(\d[\d,]*(?:\.\d+)?\s*k?)\b", t
        )
        paid = parse_money(paid_match.group(1)) if paid_match else 0
        paid = paid or 0

    if total > 0 and paid > total:
        return None, (
            f"The payment ({naira(paid)}) is more than the total ({naira(total)}). "
            "Please check the amounts and type the transaction again."
        )

    result["total_amount"] = total
    result["amount_paid"] = paid
    return result, ""


def parse_transaction(text):
    """Returns (result, notice). result is None if the message was rejected."""
    # A later payment, such as "Iya Tunde paid 25k"
    customer, amount = parse_payment_message(text)
    if customer and amount:
        return {"action": "payment", "customer": customer, "amount": amount}, None

    notice = None
    result, error = parse_transaction_with_gemini(text)
    if result is None:
        notice = (
            f"The AI reader was not available ({error}). "
            "I used the simple backup reader instead, so please check the details carefully."
        )
        result = backup_parser(text)

    result["unit"] = normalize_unit(result.get("unit"))
    result, payment_error = process_payment_logic(text, result)
    if result is None:
        return None, payment_error
    return result, notice


# ---------------------------------------------------------------
# The screen
# ---------------------------------------------------------------
def apply_style():
    st.markdown(
        """
        <style>
        .stApp { background: linear-gradient(180deg, #FFF8EC 0%, #FFFFFF 70%); }
        h1 { color: #0B7A4B; border-bottom: 5px solid #F5A623; padding-bottom: 0.4rem; }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #2E7D32 0%, #66BB6A 100%);
        }
        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] p { color: #FFFFFF; }
        [data-testid="stSidebar"] [role="radiogroup"] label {
            background: rgba(255,255,255,0.18);
            border: 1px solid rgba(255,255,255,0.3);
            border-radius: 10px;
            padding: 0.55rem 0.7rem;
            margin-bottom: 0.35rem;
            color: #FFFFFF;
        }
        [data-testid="stChatMessage"] {
            background-color: #FFFFFF;
            border: 1px solid #E3D9C3;
            border-radius: 14px;
            padding: 0.8rem;
        }
        div.stButton > button {
            background-color: #0B7A4B;
            color: #FFFFFF;
            border: 2px solid #0B7A4B;
            border-radius: 10px;
            font-weight: 600;
        }
        div.stButton > button:hover {
            background-color: #F5A623;
            border-color: #F5A623;
            color: #1B2A22;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def show_payment_confirmation(data):
    """Confirmation card for a later payment by a customer."""
    customer = data.get("customer", "")
    amount = data.get("amount", 0)
    balance = get_customer_balance(customer)
    valid = balance > 0 and amount <= balance

    with st.chat_message("assistant"):
        st.subheader("Confirm Payment")
        st.write("Please review the payment details below:")
        col1, col2 = st.columns(2)
        with col1:
            st.write(f"**Customer:** {customer}")
            st.write(f"**Payment:** {naira(amount)}")
        with col2:
            st.write(f"**Balance before:** {naira(balance)}")
            st.write(f"**Balance after:** {naira(balance - amount)}")

        if balance <= 0:
            st.warning(f"{customer} does not owe anything, so this payment cannot be saved.")
        elif amount > balance:
            st.warning(
                f"The payment ({naira(amount)}) is more than the balance owed "
                f"({naira(balance)}), so it cannot be saved."
            )

        col1, col2 = st.columns(2)
        with col1:
            if st.button("Save", key="pay_save_btn", disabled=not valid):
                saved, error = save_payment_to_db(customer, amount)
                if saved:
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "content": (
                                f"Saved: {customer} paid {naira(amount)}. "
                                f"Balance now: {naira(balance - amount)}."
                            ),
                        }
                    )
                    st.session_state.current_transaction = None
                    st.session_state.notice = None
                    st.rerun()
                else:
                    st.error(error)
        with col2:
            if st.button("Cancel", key="pay_cancel_btn"):
                st.session_state.messages.append(
                    {"role": "assistant", "content": "Payment cancelled. Nothing was saved."}
                )
                st.session_state.current_transaction = None
                st.session_state.notice = None
                st.rerun()


def show_edit_form(data):
    """Let the trader correct the details of the waiting transaction."""
    with st.chat_message("assistant"):
        st.subheader("Edit transaction")
        with st.form("edit_form"):
            product = st.text_input(
                "Product", value=str(data.get("product", "")), key="edit_product"
            )
            quantity = st.number_input(
                "Quantity", min_value=0.0, value=float(data.get("quantity") or 0),
                step=1.0, key="edit_quantity",
            )
            unit = st.text_input(
                "Unit (for example carton, bag, pack)",
                value=str(data.get("unit", "")), key="edit_unit",
            )
            price = st.number_input(
                "Price per unit (₦)", min_value=0.0,
                value=float(data.get("price_per_unit") or 0),
                step=100.0, key="edit_price",
            )
            customer = st.text_input(
                "Customer (optional)", value=str(data.get("customer", "")),
                key="edit_customer",
            )
            paid = st.number_input(
                "Amount paid (₦)", min_value=0.0,
                value=float(data.get("amount_paid") or 0),
                step=100.0, key="edit_paid",
            )
            col1, col2 = st.columns(2)
            with col1:
                apply_changes = st.form_submit_button("Apply changes", key="edit_apply")
            with col2:
                go_back = st.form_submit_button("Back", key="edit_back")

        if apply_changes:
            total = quantity * price
            if total > 0 and paid > total:
                st.error(
                    f"The amount paid ({naira(paid)}) is more than the total ({naira(total)})."
                )
            else:
                data["product"] = product.strip().lower()
                data["quantity"] = quantity
                data["unit"] = normalize_unit(unit)
                data["price_per_unit"] = price
                data["customer"] = customer.strip().title()
                data["total_amount"] = total
                data["amount_paid"] = paid
                st.session_state.editing = False
                st.rerun()
        elif go_back:
            st.session_state.editing = False
            st.rerun()


def show_transaction_confirmation(data):
    """Confirmation card for a sale or purchase."""
    if st.session_state.get("editing"):
        show_edit_form(data)
        return

    quantity = data.get("quantity") or 0
    price = data.get("price_per_unit") or 0
    paid = data.get("amount_paid") or 0
    total = data.get("total_amount") or quantity * price
    valid = bool(str(data.get("product", "")).strip()) and quantity > 0 and price > 0

    with st.chat_message("assistant"):
        st.subheader("Confirm Transaction")
        if st.session_state.notice:
            st.info(st.session_state.notice)
        st.write("Please review the details below:")

        col1, col2 = st.columns(2)
        with col1:
            st.write(f"**Action:** {data.get('action', '')}")
            st.write(f"**Product:** {data.get('product', '')}")
            st.write(f"**Quantity:** {fmt_qty(quantity)} {data.get('unit', '')}")
        with col2:
            st.write(f"**Price per unit:** {naira(price)}")
            config = get_product_units(data.get("product"))
            if (
                config
                and config[2] > 1
                and price > 0
                and str(data.get("unit", "")).lower() == config[0].lower()
            ):
                st.caption(f"That is {naira(price / config[2])} per {config[1]}")
            st.write(f"**Customer:** {data.get('customer', '')}")
            st.write(f"**Amount paid:** {naira(paid)}")
        st.write(f"**Total amount:** {naira(total)}")
        st.write(f"**Balance owed:** {naira(total - paid)}")

        if not valid:
            st.warning(
                "Some details are missing (product, quantity or price), "
                "so this cannot be saved yet. Please type the transaction again."
            )

        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("Save", key="save_btn", disabled=not valid):
                stock_ok, stock_error = True, ""
                if data.get("action") == "sale":
                    stock_ok, stock_error = validate_sale_against_stock(
                        data.get("product"), quantity, data.get("unit")
                    )
                if not stock_ok:
                    st.error(stock_error)
                else:
                    saved, error = save_transaction_to_db(data)
                    if saved:
                        apply_stock_change(data)
                        saved_message = (
                            f"Saved: {data.get('action')} of "
                            f"{fmt_qty(quantity)} {data.get('unit')} "
                            f"{data.get('product')}, total {naira(total)}.\n\n"
                            f"Stock left: {fmt_stock_level(data.get('product'))}"
                        )
                        if is_low_stock(data.get("product")):
                            saved_message += "\n\n⚠️ " + low_stock_message(data.get("product"))
                        st.session_state.messages.append(
                            {"role": "assistant", "content": saved_message}
                        )
                        st.session_state.current_transaction = None
                        st.session_state.notice = None
                        st.rerun()
                    else:
                        st.error(error)
        with col2:
            if st.button("Edit", key="edit_btn"):
                st.session_state.editing = True
                st.rerun()
        with col3:
            if st.button("Cancel", key="cancel_btn"):
                st.session_state.messages.append(
                    {"role": "assistant", "content": "Transaction cancelled. Nothing was saved."}
                )
                st.session_state.current_transaction = None
                st.session_state.notice = None
                st.rerun()


def get_dashboard_transaction_count():
    """Count saved transactions without changing any records."""
    conn = sqlite3.connect(DB_PATH)
    try:
        return conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    finally:
        conn.close()


def get_dashboard_sales_total():
    """Total value of saved sales, in naira."""
    conn = sqlite3.connect(DB_PATH)
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) FROM transactions WHERE action = 'sale'"
        ).fetchone()
        return float(row[0] or 0)
    finally:
        conn.close()


def get_product_activity(days=30):
    """Summarise saved sales and purchases for each product over a period."""
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            """
            SELECT product, action, quantity, unit
            FROM transactions
            WHERE date_created >= datetime('now', ?)
              AND action IN ('sale', 'purchase')
            """,
            (f"-{days} days",),
        ).fetchall()
        conn.close()

        activity = {}

        for product, action, quantity, unit in rows:
            product_key = product.strip().lower()

            if product_key not in activity:
                activity[product_key] = {
                    "product": product_key,
                    "sales": 0,
                    "purchases": 0,
                    "unit": unit,
                }

            config = get_product_units(product_key)

            if config:
                big_unit, small_unit, ratio = config
                unit = str(unit or "").lower()

                if unit == big_unit.lower():
                    quantity_in_small_units = float(quantity) * ratio
                elif unit == small_unit.lower():
                    quantity_in_small_units = float(quantity)
                else:
                    # Do not mix quantities expressed in unknown units.
                    continue

                activity[product_key]["unit"] = small_unit
            else:
                quantity_in_small_units = float(quantity)

            if action == "sale":
                activity[product_key]["sales"] += quantity_in_small_units
            elif action == "purchase":
                activity[product_key]["purchases"] += quantity_in_small_units

        return list(activity.values())

    except Exception:
        return []

def get_restock_summary(days=30, recent_limit=5):
    """Return purchase spending summary and recent restocks."""
    try:
        conn = sqlite3.connect(DB_PATH)

        # Total spending across all saved purchases
        total_spent = conn.execute(
            """
            SELECT COALESCE(SUM(total_amount), 0)
            FROM transactions
            WHERE action = 'purchase'
            """
        ).fetchone()[0]

        # Spending within the last 30 days
        recent_spending = conn.execute(
            """
            SELECT COALESCE(SUM(total_amount), 0)
            FROM transactions
            WHERE action = 'purchase'
              AND date_created >= datetime('now', ?)
            """,
            (f"-{days} days",),
        ).fetchone()[0]

        # Product with the highest cumulative purchase cost
        most_expensive = conn.execute(
            """
            SELECT product, SUM(total_amount) AS total_cost
            FROM transactions
            WHERE action = 'purchase'
            GROUP BY LOWER(product)
            ORDER BY total_cost DESC
            LIMIT 1
            """
        ).fetchone()

        # Five most recent purchases
        recent_purchases = conn.execute(
            """
            SELECT product, quantity, unit, customer,
                   total_amount, date_created
            FROM transactions
            WHERE action = 'purchase'
            ORDER BY id DESC
            LIMIT ?
            """,
            (recent_limit,),
        ).fetchall()

        conn.close()

        return {
            "total_spent": float(total_spent or 0),
            "recent_spending": float(recent_spending or 0),
            "most_expensive": most_expensive,
            "recent_purchases": recent_purchases,
        }

    except Exception:
        return {
            "total_spent": 0,
            "recent_spending": 0,
            "most_expensive": None,
            "recent_purchases": [],
        }

def render_dashboard():
    st.title("Business dashboard")
    st.caption("A quick look at how your business is doing.")

    # Get business information
    stock_products = get_all_stock()
    low_products = [name for name in stock_products if is_low_stock(name)]
    customer_balances = get_all_customer_balances()
    outstanding = sum(float(row[1] or 0) for row in customer_balances)
    transaction_count = get_dashboard_transaction_count()

    # Main business summary
    st.subheader("Business overview")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Products recorded", len(stock_products))
    col2.metric("Products running low", len(low_products))
    col3.metric("Outstanding debts", naira(outstanding))
    col4.metric("Saved transactions", transaction_count)

    st.divider()

    # Products that need attention
    st.subheader("Products that need attention")

    if low_products:
        for product in low_products:
            config = get_product_units(product)

            if config:
                big_name = config[0]
                current_stock = fmt_stock_level(product)
                minimum = get_minimum(product)

                st.warning(
                    f"**{product.title()}**: {current_stock}. "
                    f"Your warning level is {fmt_qty(minimum)} {big_name}(s)."
                )
            else:
                st.warning(f"**{product.title()}**: Low stock.")
    else:
        st.success("All recorded products are above their low-stock warning levels.")

    st.divider()

    # Product activity over the last 30 days
    st.subheader("Product activity")
    st.caption("Sales and purchases recorded in the last 30 days.")

    activity = get_product_activity(30)

    def format_activity_quantity(product, quantity):
        config = get_product_units(product)

        if config:
            big_name, small_name, ratio = config
            big_quantity = int(quantity // ratio)
            small_quantity = round(quantity % ratio, 2)

            if big_quantity and small_quantity:
                return (
                    f"{fmt_qty(big_quantity)} {big_name}(s), "
                    f"{fmt_qty(small_quantity)} {small_name}(s)"
                )
            elif big_quantity:
                return f"{fmt_qty(big_quantity)} {big_name}(s)"
            else:
                return f"{fmt_qty(small_quantity)} {small_name}(s)"

        return f"{fmt_qty(quantity)} unit(s)"

    sales = sorted(
        [item for item in activity if item["sales"] > 0],
        key=lambda item: item["sales"],
        reverse=True,
    )

    slowest_sales = sorted(
        [item for item in activity if item["sales"] > 0],
        key=lambda item: item["sales"],
    )

    purchases = sorted(
        [item for item in activity if item["purchases"] > 0],
        key=lambda item: item["purchases"],
        reverse=True,
    )

    col1, col2, col3 = st.columns(3)

    with col1:
        st.markdown("**Fastest-selling**")

        if sales:
            for item in sales[:3]:
                product = item["product"]
                quantity = format_activity_quantity(product, item["sales"])
                st.write(f"**{product.title()}**")
                st.caption(f"{quantity} sold")
        else:
            st.info("No sales recorded in this period.")

    with col2:
        st.markdown("**Slowest-selling**")

        if slowest_sales:
            for item in slowest_sales[:3]:
                product = item["product"]
                quantity = format_activity_quantity(product, item["sales"])
                st.write(f"**{product.title()}**")
                st.caption(f"{quantity} sold")
        else:
            st.info("No sales recorded in this period.")

    with col3:
        st.markdown("**Most purchased**")

        if purchases:
            for item in purchases[:3]:
                product = item["product"]
                quantity = format_activity_quantity(product, item["purchases"])
                st.write(f"**{product.title()}**")
                st.caption(f"{quantity} purchased")
        else:
            st.info("No purchases recorded in this period.")

    # Products without sales in the selected period
    products_without_sales = [
        product for product in stock_products
        if not any(
            item["product"] == product.lower() and item["sales"] > 0
            for item in activity
        )
    ]

    if products_without_sales:
        st.caption(
            "No sales recorded in the last 30 days: "
            + ", ".join(product.title() for product in products_without_sales)
        )

    st.divider()

        # Restock summary
    st.divider()
    st.subheader("Restock summary")
    st.caption("See how much you have spent buying stock.")

    restock = get_restock_summary()

    col1, col2 = st.columns(2)

    with col1:
        st.metric(
            "Total spent on stock",
            naira(restock["total_spent"])
        )

    with col2:
        st.metric(
            "Spent in the last 30 days",
            naira(restock["recent_spending"])
        )

    most_expensive = restock["most_expensive"]

    if most_expensive:
        st.info(
            f"**Highest restocking cost:** "
            f"{most_expensive[0].title()} "
            f"({naira(most_expensive[1])} spent in total)"
        )
    else:
        st.caption("No purchases have been recorded yet.")

    st.markdown("**Recent purchases**")

    recent_purchases = restock["recent_purchases"]

    if recent_purchases:
        for purchase in recent_purchases:
            product, quantity, unit, supplier, total, date_created = purchase

            with st.container(border=True):
                col1, col2 = st.columns([3, 1])

                with col1:
                    st.write(f"**{product.title()}**")
                    st.caption(
                        f"{fmt_qty(quantity)} {unit}(s)"
                        + (f" · Supplier: {supplier}" if supplier else "")
                    )
                    st.caption(f"Date: {date_created}")

                with col2:
                    st.write(f"**{naira(total)}**")
    else:
        st.info("Your saved purchases will appear here.")
    
    # Recent sales and purchases
    st.subheader("Recent sales and purchases")
    st.caption("Your five most recent saved transactions.")

    recent = get_recent_transactions(5)

    if recent:
        recent = list(reversed(recent))

        for row in recent:
            action = row[1].title()
            product = row[2].title()
            quantity = fmt_qty(row[3])
            unit = row[4]
            total = naira(row[6])
            paid = naira(row[7])
            customer = row[8] or ""

            with st.container(border=True):
                col1, col2 = st.columns([3, 1])

                with col1:
                    st.write(f"**{action}: {product}**")
                    st.caption(
                        f"{quantity} {unit}(s)"
                        + (f" · {customer}" if customer else "")
                    )

                with col2:
                    st.write(f"**{total}**")
                    st.caption(f"Paid: {paid}")

    else:
        st.info(
            "No saved transactions yet. "
            "Go to Chat to record your first sale or purchase."
        )


def render_chat():
    st.title("MarketBook chat")
    st.caption("Enter a sale, purchase or customer payment in plain language.")

    prompt = st.chat_input(
        "Enter a transaction (e.g., 'sold 3 ctn indomie 5k each to Iya Tunde')"
    )
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        st.session_state.editing = False
        parsed, notice = parse_transaction(prompt)
        if parsed:
            st.session_state.current_transaction = parsed
            st.session_state.notice = notice
        else:
            st.session_state.current_transaction = None
            st.session_state.notice = None
            st.session_state.messages.append(
                {"role": "assistant", "content": notice or
                 "Sorry, I could not understand that transaction. Please try again."}
            )

    # Keep the existing chronological message order.
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    data = st.session_state.current_transaction
    if data:
        if data.get("action") == "payment":
            show_payment_confirmation(data)
        else:
            show_transaction_confirmation(data)


def render_current_stock():
    st.title("Current stock")
    products = get_all_stock()
    if products:
        st.dataframe(
            [{"Product": name.title(), "Available stock": fmt_stock_level(name),
              "Status": "Low stock" if is_low_stock(name) else "In stock"}
             for name in products],
            use_container_width=True, hide_index=True,
        )
    else:
        st.info("No stock recorded yet. Record a purchase in the Chat section.")


def render_low_stock_settings():
    st.title("Set low-stock levels")
    products = get_all_stock()
    if not products:
        st.info("Record a purchase first. Products will appear here.")
        return
    chosen = st.selectbox("Choose a product", products, key="min_product")
    chosen_config = get_product_units(chosen)
    big_name = chosen_config[0] if chosen_config else "unit"
    current_min = get_minimum(chosen)
    new_min = st.number_input(
        f"Warn me when stock falls below (in {big_name}s)", min_value=0.0,
        value=float(current_min or 0), step=1.0, key=f"min_value_{chosen}",
    )
    if st.button("Save low-stock level", key="min_save_btn"):
        if set_minimum(chosen, new_min):
            st.success(f"Warning level updated for {chosen.title()}.")
            st.rerun()
        else:
            st.error("The warning level could not be saved.")


def render_customer_debts():
    st.title("Who owes me")
    balances = get_all_customer_balances()
    if balances:
        st.metric("Total outstanding", naira(sum(float(row[1] or 0) for row in balances)))
        st.dataframe(
            [{"Customer": name, "Outstanding balance": naira(balance)} for name, balance in balances],
            use_container_width=True, hide_index=True,
        )
    else:
        st.success("Nobody currently owes anything.")


def render_saved_transactions():
    st.title("Saved transactions")
    rows = get_recent_transactions(25)
    if rows:
        st.dataframe(
            [{"ID": row[0], "Type": row[1].title(), "Product": row[2].title(),
              "Quantity": f"{fmt_qty(row[3])} {row[4]}",
              "Price each": f"{naira(row[5])} per {row[4]}", "Total": naira(row[6]),
              "Paid": naira(row[7]), "Customer": row[8] or ""}
             for row in rows],
            use_container_width=True, hide_index=True,
        )
    else:
        st.info("Nothing has been saved yet.")


def main():
    apply_style()
    init_db()
    init_sample_data()

    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "current_transaction" not in st.session_state:
        st.session_state.current_transaction = None
    if "notice" not in st.session_state:
        st.session_state.notice = None
    if "editing" not in st.session_state:
        st.session_state.editing = False
    if "marketbook_page" not in st.session_state:
        st.session_state.marketbook_page = "Dashboard"

    with st.sidebar:
        st.markdown("## MarketBook")
        st.caption("Business tools")
        page = st.radio(
            "Go to",
            ["Dashboard", "Chat", "Current Stock", "Set Low-Stock Level",
             "Who Owes Me", "Saved Transactions"],
            key="marketbook_page", label_visibility="collapsed",
        )
        st.divider()
        stock_products = get_all_stock()
        low_products = [name for name in stock_products if is_low_stock(name)]
        if low_products:
            st.warning(f"{len(low_products)} product(s) need attention.")

    if page == "Dashboard":
        render_dashboard()
    elif page == "Chat":
        render_chat()
    elif page == "Current Stock":
        render_current_stock()
    elif page == "Set Low-Stock Level":
        render_low_stock_settings()
    elif page == "Who Owes Me":
        render_customer_debts()
    elif page == "Saved Transactions":
        render_saved_transactions()


if __name__ == "__main__":
    main()