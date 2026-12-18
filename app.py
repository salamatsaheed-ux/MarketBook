import streamlit as st
from google import genai
import re
import json
import sqlite3
import os
from datetime import datetime

# Get the absolute path for the database
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'marketbook.db')

# Configure the Gemini API
try:
    client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
    gemini_enabled = True
except Exception as e:
    gemini_enabled = False

def init_db():
    """Initialize the SQLite database and create the transactions table"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # Create transactions table
    c.execute('''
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
    ''')
    
    conn.commit()
    conn.close()

def save_transaction_to_db(transaction_data):
    """Save a transaction to the SQLite database"""
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        
        # Insert the transaction using parameterized query
        c.execute('''
            INSERT INTO transactions 
            (action, product, quantity, unit, price_per_unit, total_amount, amount_paid, customer)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            transaction_data.get('action'),
            transaction_data.get('product'),
            transaction_data.get('quantity'),
            transaction_data.get('unit'),
            transaction_data.get('price_per_unit'),
            transaction_data.get('total_amount', 0),  # Use calculated total_amount
            transaction_data.get('amount_paid'),
            transaction_data.get('customer')
        ))
        
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        st.error(f"Database error: {str(e)}")
        return False

def parse_transaction_with_gemini(text):
    """Parse transaction using Gemini API"""
    if not gemini_enabled:
        return None
    
    try:
        prompt = f"""
        Parse this transaction and return a JSON object with these fields:
        - action: "sale" or "purchase"
        - product: product name
        - quantity: number
        - unit: unit of measurement
        - price_per_unit: price per unit
        - customer: customer name (if applicable)
        - amount_paid: amount paid (if mentioned)
        
        Text: "{text}"
        
        Return only valid JSON, nothing else.
        """
        
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config={"response_mime_type": "application/json"}
        )
        
        # Check if response is valid
        if not response or not response.text:
            st.error("Received empty response from AI service")
            return None
            
        # Parse the JSON response
        parsed_data = json.loads(response.text)
        
        # Validate that response is a dictionary
        if not isinstance(parsed_data, dict):
            st.error("Invalid response format from AI service")
            return None
        
        # Validate required fields and their types/values
        if "action" not in parsed_data or parsed_data["action"] not in ["sale", "purchase"]:
            st.error("Invalid action field. Must be 'sale' or 'purchase'")
            return None
            
        if "product" not in parsed_data or not isinstance(parsed_data["product"], str) or not parsed_data["product"].strip():
            st.error("Invalid product field. Must be a non-empty string")
            return None
            
        if not isinstance(parsed_data.get("quantity"), (int, float)) or isinstance(parsed_data.get("quantity"), bool) or parsed_data["quantity"] <= 0:
            st.error("Invalid quantity field. Must be a positive number")
            return None
            
        if "unit" not in parsed_data or not isinstance(parsed_data["unit"], str) or not parsed_data["unit"].strip():
            st.error("Invalid unit field. Must be a non-empty string")
            return None
            
        if not isinstance(parsed_data.get("price_per_unit"), (int, float)) or isinstance(parsed_data.get("price_per_unit"), bool) or parsed_data["price_per_unit"] < 0:  
            st.error("Invalid price_per_unit field. Must be a non-negative number")
            return None
                
        return parsed_data
    except json.JSONDecodeError:
        # Handle invalid JSON responses
        st.error("Invalid JSON response from AI service")
        return None
    except Exception as e:
        # Handle other API errors without exposing API key
        error_msg = str(e)
        if "GEMINI_API_KEY" in error_msg:
            # Don't expose the API key in error messages
            st.error("API authentication error. Please check your API key.")
        elif "quota" in error_msg.lower():
            st.error("API quota exceeded. Please try again later.")
        elif "safety" in error_msg.lower():
            st.error("Content blocked by safety filters. Please rephrase your input.")
        else:
            st.error("An error occurred with the AI service.")
        return None

def backup_parser(text):
    """Simple rule-based parser for common abbreviations"""
    # Convert common abbreviations
    text = text.lower()
    text = text.replace("ctn", "cartons")
    text = text.replace("k", "000")  # e.g., "5k" becomes "5000"
    
    # Try to extract basic information
    result = {
        "action": "sale",
        "product": "",
        "quantity": 0,
        "unit": "",
        "price_per_unit": 0,
        "customer": "",
        "amount_paid": 0
    }
    
    # Simple pattern matching
    if "sold" in text:
        result["action"] = "sale"
    elif "bought" in text or "purchased" in text:
        result["action"] = "purchase"
    
    # Extract quantity and unit
    quantity_match = re.search(r'(\d+)\s*(\w+)', text)
    if quantity_match:
        result["quantity"] = int(quantity_match.group(1))
        result["unit"] = quantity_match.group(2)
    
    # Extract price
    price_match = re.search(r'(\d+)k', text)
    if price_match:
        result["price_per_unit"] = int(price_match.group(1)) * 1000
    
    # Extract customer name (simple pattern)
    customer_match = re.search(r'to\s+([a-zA-Z]+)', text)
    if customer_match:
        result["customer"] = customer_match.group(1)
    
    return result

def process_payment_logic(text, result):
    """Process payment logic for parsed transaction data"""
    if result is not None:
        # Calculate total amount in Python (quantity × price_per_unit)
        quantity = result.get("quantity", 0)
        price_per_unit = result.get("price_per_unit", 0)
        total_amount = quantity * price_per_unit
        
        # Handle amount_paid logic - do not trust Gemini's amount_paid value on its own
        amount_paid = None
        
        # Check for explicit payment amount in the original text
        import re
        # Look for patterns like "paid 5000", "₦5000 paid", etc.
        payment_matches = re.findall(r'(?:paid|payment of|payment)\s*[₦]?(?:\s*)(\d+(?:,\d{3})*(?:\.\d+)?)', text.lower())
        if payment_matches:
            try:
                # Extract the numeric value (handle commas and decimals)
                payment_str = payment_matches[0].replace(',', '')
                amount_paid = float(payment_str)
            except ValueError:
                amount_paid = None
        
        # Check for explicit full payment phrases in the original text
        full_payment_indicators = ["fully paid", "paid in full", "payment completed", "complete payment"]
        is_fully_paid = any(phrase in text.lower() for phrase in full_payment_indicators)
        
        # If explicitly marked as fully paid, set amount_paid to total
        if is_fully_paid:
            amount_paid = total_amount
        # If no payment amount was explicitly stated, set it to 0
        elif amount_paid is None:
            amount_paid = 0
        # Validate amount_paid - must be a valid non-negative number
        elif not isinstance(amount_paid, (int, float)) or isinstance(amount_paid, bool) or amount_paid < 0:
            st.error("Invalid amount_paid value. Must be a non-negative number.")
            return None
        # Validate amount_paid does not exceed total_amount
        elif amount_paid > total_amount:
            st.error(f"Payment amount (₦{amount_paid}) exceeds total amount (₦{total_amount}).")
            return None
            
        # Update the result with validated values
        result["amount_paid"] = amount_paid
        
        # Explicitly set total_amount (calculated in Python)
        result["total_amount"] = total_amount
    
    return result

def parse_transaction(text):
    """Main parsing function that tries Gemini first, then backup parser"""
    # Try Gemini first
    result = parse_transaction_with_gemini(text)
    
    # If Gemini fails, use backup parser
    if result is None:
        result = backup_parser(text)
    
    # Process payment logic for both Gemini and backup parser results
    result = process_payment_logic(text, result)
    
    return result

def main():
    st.title("MarketBook - Stock & Sales Tracker")
    
    # Initialize the database
    init_db()
    
    # Initialize session state
    if 'messages' not in st.session_state:
        st.session_state.messages = []
    if 'current_transaction' not in st.session_state:
        st.session_state.current_transaction = None
    if 'show_confirmation' not in st.session_state:
        st.session_state.show_confirmation = False
    
    # Display chat messages
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    
    # Display confirmation card if needed
    if st.session_state.show_confirmation and st.session_state.current_transaction:
        with st.chat_message("assistant"):
            st.subheader("Confirm Transaction")
            st.write("Please review the details below:")
            
            parsed_data = st.session_state.current_transaction
            if parsed_data:
                col1, col2 = st.columns(2)
                with col1:
                    st.write("**Action:**", parsed_data.get("action", ""))
                    st.write("**Product:**", parsed_data.get("product", ""))
                    st.write("**Quantity:**", parsed_data.get("quantity", 0))
                    st.write("**Unit:**", parsed_data.get("unit", ""))
                with col2:
                    st.write("**Price per unit:** ₦", parsed_data.get("price_per_unit", 0))
                    st.write("**Customer:**", parsed_data.get("customer", ""))
                    st.write("**Amount paid:** ₦", parsed_data.get("amount_paid", 0))
                
                # Calculate total
                total = parsed_data.get("quantity", 0) * parsed_data.get("price_per_unit", 0)
                st.write("**Total amount:** ₦", total)
            else:
                st.write("Sorry, I couldn't parse this transaction.")
            
            # Action buttons
            col1, col2, col3 = st.columns(3)
            with col1:
                if st.button("Save"):
                    # Save the transaction to the database
                    if save_transaction_to_db(parsed_data):
                        st.success("Transaction saved successfully!")
                        save_message = {
                            "role": "assistant", 
                            "content": f"Saved: {parsed_data.get('action')} of {parsed_data.get('product')}"
                        }
                        st.session_state.messages.append(save_message)
                        st.session_state.current_transaction = None
                        st.session_state.show_confirmation = False
                    else:
                        st.error("Failed to save transaction to database.")
            
            with col2:
                if st.button("Edit"):
                    st.info("Editing functionality would go here")
            
            with col3:
                if st.button("Cancel"):
                    st.info("Transaction cancelled")
                    st.session_state.current_transaction = None
                    st.session_state.show_confirmation = False
    
    # Chat input
    if prompt := st.chat_input("Enter a transaction (e.g., 'sold 3 ctn indomie 5k each to Iya Tunde')"):
        # Add user message to history first
        user_message = {"role": "user", "content": prompt}
        st.session_state.messages.append(user_message)
        
        # Parse the transaction
        parsed_data = parse_transaction(prompt)
        st.session_state.current_transaction = parsed_data
        st.session_state.show_confirmation = True
        
        # Create confirmation message content
        if parsed_data:
            confirmation_content = f"**Confirm Transaction**\n\nPlease review the details below:\n\n"
            confirmation_content += f"**Action:** {parsed_data.get('action', '')}\n"
            confirmation_content += f"**Product:** {parsed_data.get('product', '')}\n"
            confirmation_content += f"**Quantity:** {parsed_data.get('quantity', 0)} {parsed_data.get('unit', '')}\n"
            confirmation_content += f"**Price per unit:** ₦{parsed_data.get('price_per_unit', 0)}\n"
            confirmation_content += f"**Customer:** {parsed_data.get('customer', '')}\n"
            confirmation_content += f"**Amount paid:** ₦{parsed_data.get('amount_paid', 0)}\n"
            total = parsed_data.get("quantity", 0) * parsed_data.get("price_per_unit", 0)
            confirmation_content += f"**Total amount:** ₦{total}"
        else:
            confirmation_content = "Sorry, I couldn't parse this transaction."
        
        # Add assistant message to history
        assistant_message = {"role": "assistant", "content": confirmation_content}
        st.session_state.messages.append(assistant_message)
        
        # Now display both messages
        with st.chat_message("user"):
            st.markdown(prompt)

if __name__ == "__main__":
    main()