#!/usr/bin/env python3
"""
Test script for payment logic validation
"""

def test_parse_transaction_logic():
    """Test the payment logic without Gemini API"""
    
    def mock_parsed_data_no_payment():
        """Simulate Gemini returning no payment info"""
        return {
            "action": "sale",
            "product": "Indomie",
            "quantity": 3,
            "unit": "cartons",
            "price_per_unit": 5000,
            "customer": "Iya Tunde",
            "amount_paid": None  # Gemini didn't extract payment info
        }
    
    def mock_parsed_data_partial_payment():
        """Simulate Gemini returning partial payment info"""
        return {
            "action": "sale",
            "product": "Indomie",
            "quantity": 3,
            "unit": "cartons",
            "price_per_unit": 5000,
            "customer": "Iya Tunde",
            "amount_paid": 5000  # Partial payment
        }
    
    def mock_parsed_data_invalid_payment():
        """Simulate Gemini returning invalid payment info"""
        return {
            "action": "sale",
            "product": "Indomie",
            "quantity": 3,
            "unit": "cartons",
            "price_per_unit": 5000,
            "customer": "Iya Tunde",
            "amount_paid": -1000  # Invalid negative payment
        }
    
    def process_payment_logic(result):
        """Apply our payment logic to parsed data"""
        if result is not None:
            # Calculate total amount in Python (quantity × price_per_unit)
            quantity = result.get("quantity", 0)
            price_per_unit = result.get("price_per_unit", 0)
            total_amount = quantity * price_per_unit
            
            # Handle amount_paid logic
            amount_paid = result.get("amount_paid")
            
            # If amount_paid is None or not provided, set it to 0
            if amount_paid is None:
                amount_paid = 0
            # Ensure amount_paid is a valid non-negative number
            elif not isinstance(amount_paid, (int, float)) or isinstance(amount_paid, bool) or amount_paid < 0:
                amount_paid = 0
            # Ensure amount_paid does not exceed total_amount
            elif amount_paid > total_amount:
                amount_paid = total_amount
                
            # Update the result with validated values
            result["amount_paid"] = amount_paid
            
            # Explicitly set total_amount (calculated in Python)
            result["total_amount"] = total_amount
        
        return result
    
    # Test Case 1: No payment mentioned
    print("Test Case 1: No payment mentioned")
    result1 = mock_parsed_data_no_payment()
    print(f"Before processing: amount_paid = {result1['amount_paid']}")
    processed_result1 = process_payment_logic(result1)
    print(f"After processing: amount_paid = {processed_result1['amount_paid']}")
    print(f"Expected: 0")
    print()
    
    # Test Case 2: Partial payment mentioned
    print("Test Case 2: Partial payment mentioned")
    result2 = mock_parsed_data_partial_payment()
    print(f"Before processing: amount_paid = {result2['amount_paid']}")
    processed_result2 = process_payment_logic(result2)
    print(f"After processing: amount_paid = {processed_result2['amount_paid']}")
    print(f"Expected: 5000")
    print()
    
    # Test Case 3: Invalid payment mentioned
    print("Test Case 3: Invalid payment mentioned")
    result3 = mock_parsed_data_invalid_payment()
    print(f"Before processing: amount_paid = {result3['amount_paid']}")
    processed_result3 = process_payment_logic(result3)
    print(f"After processing: amount_paid = {processed_result3['amount_paid']}")
    print(f"Expected: 0 (because negative payment is invalid)")
    print()
    
    # Test Case 4: Full payment (we'd need to add logic to detect "fully paid" phrases)
    print("Test Case 4: Full payment scenario")
    result4 = {
        "action": "sale",
        "product": "Indomie",
        "quantity": 3,
        "unit": "cartons",
        "price_per_unit": 5000,
        "customer": "Iya Tunde",
        "amount_paid": None
    }
    print(f"Before processing: amount_paid = {result4['amount_paid']}")
    # In a real implementation, we'd check for phrases like "fully paid" in the original text
    # For now, we just apply the same logic
    processed_result4 = process_payment_logic(result4)
    print(f"After processing: amount_paid = {processed_result4['amount_paid']}")
    print(f"Expected: 0 (since no explicit payment mentioned)")
    print()

if __name__ == "__main__":
    test_parse_transaction_logic()