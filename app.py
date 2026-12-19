import json
import os
import re
import sqlite3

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


# ---------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------
def naira(amount):
    return f"₦{amount:,.0f}"


def fmt_qty(value):
    value = float(value)
    return str(int(value)) if value.is_integer() else str(value)


def fmt_stock_level(product):
    """Format current stock level for a product."""
    try:
        unit_config = get_product_units(product)
        if not unit_config:
            return "Not configured"
        
        big_unit_name, small_unit_name, ratio = unit_config
        big_units, small_units = get_stock_level(product)
        return f"{big_units} {big_unit_name}(s) and {small_units} {small_unit_name}(s)"
    except Exception:
        return "Error getting stock level"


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
    
    # Create stock_units table for product unit configurations
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_units (
            product TEXT PRIMARY KEY,
            big_unit TEXT NOT NULL,
            big_unit_name TEXT NOT NULL,
            small_unit TEXT NOT NULL,
            small_unit_name TEXT NOT NULL,
            ratio INTEGER NOT NULL  -- how many small units in one big unit
        )
        """
    )
    
    # Create stock_levels table for tracking current stock
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_levels (
            product TEXT PRIMARY KEY,
            big_units INTEGER NOT NULL DEFAULT 0,
            small_units INTEGER NOT NULL DEFAULT 0
        )
        """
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


def get_product_units(product):
    """Get unit configuration for a product. Returns (big_unit_name, small_unit_name, ratio) or None."""
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            """
            SELECT big_unit_name, small_unit_name, ratio
            FROM stock_units
            WHERE product = ?
            """,
            (product,)
        ).fetchone()
        conn.close()
        return row  # Returns None if not found, or (big_unit_name, small_unit_name, ratio)
    except Exception:
        return None


def set_product_units(product, big_unit_name, small_unit_name, ratio):
    """Set unit configuration for a product."""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_units
            (product, big_unit, big_unit_name, small_unit, small_unit_name, ratio)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (product, big_unit_name, big_unit_name, small_unit_name, small_unit_name, ratio)
        )
        conn.commit()
        conn.close()
        return True
    except Exception:
        return False


def get_stock_level(product):
    """Get current stock level for a product. Returns (big_units, small_units) or (0, 0)."""
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            """
            SELECT big_units, small_units
            FROM stock_levels
            WHERE product = ?
            """,
            (product,)
        ).fetchone()
        conn.close()
        return row if row else (0, 0)
    except Exception:
        return (0, 0)


def update_stock_level(product, big_units_change, small_units_change):
    """Update stock level for a product. Returns new (big_units, small_units)."""
    try:
        conn = sqlite3.connect(DB_PATH)
        
        # First, get current stock levels
        current_big, current_small = get_stock_level(product)
        
        # Get unit configuration
        unit_config = get_product_units(product)
        if not unit_config:
            # If no unit config, just apply changes directly
            new_big = max(0, current_big + big_units_change)
            new_small = max(0, current_small + small_units_change)
        else:
            big_unit_name, small_unit_name, ratio = unit_config
            # Convert everything to small units for calculation
            total_current_small_units = current_big * ratio + current_small
            total_change_small_units = big_units_change * ratio + small_units_change
            total_new_small_units = max(0, total_current_small_units + total_change_small_units)
            
            # Convert back to big and small units
            new_big = total_new_small_units // ratio
            new_small = total_new_small_units % ratio
        
        # Update or insert stock level
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_levels
            (product, big_units, small_units)
            VALUES (?, ?, ?)
            """,
            (product, new_big, new_small)
        )
        conn.commit()
        conn.close()
        return (new_big, new_small)
    except Exception:
        return (0, 0)


def validate_sale_against_stock(product, quantity, unit):
    """Check if there's enough stock for a sale. Returns (valid, error_message)."""
    try:
        # Get unit configuration
        unit_config = get_product_units(product)
        if not unit_config:
            return False, f"Product '{product}' has not been set up with unit configuration yet."
        
        big_unit_name, small_unit_name, ratio = unit_config
        
        # Get current stock
        current_big, current_small = get_stock_level(product)
        total_small_units = current_big * ratio + current_small
        
        # Convert sale quantity to small units for comparison
        sale_small_units = quantity
        if unit.lower() == big_unit_name.lower():
            sale_small_units = quantity * ratio
        
        if sale_small_units > total_small_units:
            return False, (
                f"Not enough stock. You have {current_big} {big_unit_name}(s) and {current_small} {small_unit_name}(s) "
                f"(total {total_small_units} {small_unit_name}s), but trying to sell {quantity} {unit}(s)."
            )
        
        return True, ""
    except Exception as e:
        return False, f"Error validating stock: {str(e)}"


def get_recent_transactions(limit=10):
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            """
            SELECT id, action, product, quantity, unit, total_amount,
                   amount_paid, customer
            FROM transactions ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        conn.close()
        return rows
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

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        if not response or not response.text:
            return None, "empty answer from Gemini"
        data = json.loads(response.text)
        if isinstance(data, list) and len(data) == 1:
            data = data[0]
        if not isinstance(data, dict):
            return None, "unexpected answer format from Gemini"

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
        return None, safe_error(error)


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

    # Quantity, unit and product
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

    # Price per unit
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

    # Customer or supplier name (one or two words)
    customer_match = re.search(
        rf"\b(?:to|from)\s+((?!{STOP}\b)[a-z]+(?:\s+(?!{STOP}\b)[a-z]+)?)", t
    )
    if customer_match:
        result["customer"] = customer_match.group(1).strip().title()

    return result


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
def init_sample_data():
    """Initialize sample product unit configurations for testing."""
    # Set up spaghetti: 1 bag = 20 packs
    set_product_units("spaghetti", "bag", "pack", 20)
    # Can add more products here as needed


def main():
    st.title("MarketBook - Stock & Sales Tracker")

    init_db()
    init_sample_data()

    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "current_transaction" not in st.session_state:
        st.session_state.current_transaction = None
    if "notice" not in st.session_state:
        st.session_state.notice = None

    # 1. Handle new chat input first, so this run already shows the result
    prompt = st.chat_input(
        "Enter a transaction (e.g., 'sold 3 ctn indomie 5k each to Iya Tunde')"
    )
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        parsed, notice = parse_transaction(prompt)
        if parsed:
            st.session_state.current_transaction = parsed
            st.session_state.notice = notice
        else:
            st.session_state.current_transaction = None
            st.session_state.notice = None
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": notice
                    or "Sorry, I could not understand that transaction. Please try again.",
                }
            )

    # 2. Show the chat history (oldest first)
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    # 3. Show ONE confirmation card while a transaction is waiting
    data = st.session_state.current_transaction
    if data:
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
                    # For sales, validate against available stock first
                    if data.get("action") == "sale":
                        valid_stock, stock_error = validate_sale_against_stock(
                            data.get("product"), 
                            data.get("quantity"), 
                            data.get("unit")
                        )
                        if not valid_stock:
                            st.error(stock_error)
                            st.stop()
                    
                    saved, error = save_transaction_to_db(data)
                    if saved:
                        # Update stock levels
                        product = data.get("product")
                        quantity = data.get("quantity")
                        unit = data.get("unit")
                        
                        # Get unit configuration
                        unit_config = get_product_units(product)
                        if unit_config:
                            big_unit_name, small_unit_name, ratio = unit_config
                            
                            # Calculate changes to stock
                            if data.get("action") == "purchase":
                                # Add to stock
                                if unit.lower() == big_unit_name.lower():
                                    update_stock_level(product, quantity, 0)
                                else:  # small unit
                                    update_stock_level(product, 0, quantity)
                            else:  # sale
                                # Subtract from stock
                                if unit.lower() == big_unit_name.lower():
                                    update_stock_level(product, -quantity, 0)
                                else:  # small unit
                                    update_stock_level(product, 0, -quantity)
                        
                        # Get current stock level for display
                        stock_info = fmt_stock_level(product)
                        
                        st.session_state.messages.append(
                            {
                                "role": "assistant",
                                "content": (
                                    f"Saved: {data.get('action')} of "
                                    f"{fmt_qty(quantity)} {data.get('unit')} "
                                    f"{data.get('product')}, total {naira(total)}.\n"
                                    f"Stock left: {stock_info}"
                                ),
                            }
                        )
                        st.session_state.current_transaction = None
                        st.session_state.notice = None
                        st.rerun()
                    else:
                        st.error(error)
            with col2:
                if st.button("Edit", key="edit_btn"):
                    st.info("Editing is coming soon.")
            with col3:
                if st.button("Cancel", key="cancel_btn"):
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "content": "Transaction cancelled. Nothing was saved.",
                        }
                    )
                    st.session_state.current_transaction = None
                    st.session_state.notice = None
                    st.rerun()

    # 4. Sidebar: the last saved transactions (proves that saving works)
    with st.sidebar:
        st.header("Saved transactions")
        rows = get_recent_transactions(10)
        if rows:
            st.table(
                [
                    {
                        "ID": row[0],
                        "Type": row[1],
                        "Product": row[2],
                        "Qty": f"{fmt_qty(row[3])} {row[4]}",
                        "Total": naira(row[5]),
                        "Paid": naira(row[6]),
                        "Customer": row[7] or "",
                    }
                    for row in rows
                ]
            )
        else:
            st.write("Nothing saved yet.")


if __name__ == "__main__":
    main()