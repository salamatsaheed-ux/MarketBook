#!/usr/bin/env python3
"""
Simple test for the payment-processing logic
"""

import sys
import os

# Add the parent directory to sys.path so we can import app functions
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Import the actual function from app.py
from app import process_payment_logic

def create_test_data(action="sale", product="indomie", quantity=3, unit="cartons", 
                    price_per_unit=5000, customer="Iya Tunde", amount_paid=0):
    """Create test data similar to what parsers would return"""
    return {
        "action": action,
        "product": product,
        "quantity": quantity,
        "unit": unit,
        "price_per_unit": price_per_unit,
        "customer": customer,
        "amount_paid": amount_paid
    }

def test_payment_logic():
    """Test the payment logic with various scenarios"""
    print("Testing payment logic...")
    
    # Test 1: No payment mentioned (should default to 0)
    print("\n1. No payment mentioned:")
    test_data1 = create_test_data()
    test_data1["amount_paid"] = None
    result1 = process_payment_logic("sold 3 ctn indomie 5k each to Iya Tunde", test_data1)
    if result1 and result1["amount_paid"] == 0:
        print("   ✓ PASS: amount_paid = 0")
    else:
        print("   ✗ FAIL: amount_paid should be 0")
    
    # Test 2: Partial payment (should be preserved)
    print("\n2. Partial payment:")
    test_data2 = create_test_data()
    test_data2["amount_paid"] = 5000
    result2 = process_payment_logic("sold 3 ctn indomie 5k each to Iya Tunde, paid 5000", test_data2)
    if result2 and result2["amount_paid"] == 5000:
        print("   ✓ PASS: amount_paid = 5000")
    else:
        print("   ✗ FAIL: amount_paid should be 5000")
    
    # Test 3: Fully paid explicitly (should equal total)
    print("\n3. Fully paid:")
    test_data3 = create_test_data()
    test_data3["amount_paid"] = None
    result3 = process_payment_logic("sold 3 ctn indomie 5k each to Iya Tunde, fully paid", test_data3)
    if result3 and result3["amount_paid"] == 15000:  # 3 * 5000
        print("   ✓ PASS: amount_paid = 15000")
    else:
        print("   ✗ FAIL: amount_paid should be 15000")
    
    # Test 4: Negative payment (should be rejected)
    print("\n4. Negative payment:")
    test_data4 = create_test_data()
    test_data4["amount_paid"] = -1000
    result4 = process_payment_logic("sold 3 ctn indomie 5k each to Iya Tunde", test_data4)
    if result4 is None:
        print("   ✓ PASS: Rejected negative payment")
    else:
        print("   ✗ FAIL: Should reject negative payment")
    
    # Test 5: Excessive payment (should be rejected)
    print("\n5. Excessive payment:")
    test_data5 = create_test_data()
    test_data5["amount_paid"] = 20000
    result5 = process_payment_logic("sold 3 ctn indomie 5k each to Iya Tunde", test_data5)
    if result5 is None:
        print("   ✓ PASS: Rejected excessive payment")
    else:
        print("   ✗ FAIL: Should reject excessive payment")
    
    # Test 6: Purchase with no payment
    print("\n6. Purchase with no payment:")
    test_data6 = create_test_data(action="purchase", product="rice", 
                                 quantity=2, price_per_unit=80000)
    test_data6["amount_paid"] = None
    result6 = process_payment_logic("bought 2 bags of rice at 80k each", test_data6)
    if result6 and result6["amount_paid"] == 0:
        print("   ✓ PASS: amount_paid = 0 for purchase")
    else:
        print("   ✗ FAIL: amount_paid should be 0 for purchase")
    
    # Test 7: Paid in full phrase
    print("\n7. Paid in full phrase:")
    test_data7 = create_test_data()
    test_data7["amount_paid"] = None
    result7 = process_payment_logic("sold 3 ctn indomie 5k each to Iya Tunde, paid in full", test_data7)
    if result7 and result7["amount_paid"] == 15000:
        print("   ✓ PASS: amount_paid = 15000")
    else:
        print("   ✗ FAIL: amount_paid should be 15000")

if __name__ == "__main__":
    test_payment_logic()