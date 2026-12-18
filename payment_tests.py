#!/usr/bin/env python3
"""
Test the actual payment-processing logic used by app.py
"""

import sys
import os
import unittest
from io import StringIO
import tempfile

# Add the parent directory to sys.path so we can import app functions
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

class MockStreamlit:
    """Mock Streamlit to capture error messages"""
    def __init__(self):
        self.error_messages = []
    
    def error(self, message):
        self.error_messages.append(message)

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

class PaymentLogicTests(unittest.TestCase):
    """Test the actual payment processing logic"""
    
    def setUp(self):
        """Set up test fixtures"""
        # Create a temporary module to mock Streamlit
        self.test_module = type('test_module', (), {})()
        self.test_module.st = MockStreamlit()
        
        # Patch the app module's st reference
        import app
        self.original_st = app.st
        app.st = self.test_module.st
        
        # Import the actual function
        self.process_payment_logic = app.process_payment_logic
    
    def tearDown(self):
        """Clean up test fixtures"""
        # Restore original st reference
        import app
        app.st = self.original_st
    
    def test_no_payment_mentioned(self):
        """Test that missing payment defaults to 0"""
        test_data = create_test_data()
        test_data["amount_paid"] = None  # Simulate no payment mentioned
        text = "sold 3 ctn indomie 5k each to Iya Tunde"
        
        result = self.process_payment_logic(text, test_data)
        
        self.assertIsNotNone(result)
        self.assertEqual(result["amount_paid"], 0)
        self.assertEqual(result["total_amount"], 15000)  # 3 * 5000
    
    def test_partial_payment_preserved(self):
        """Test that partial payment is preserved"""
        test_data = create_test_data()
        test_data["amount_paid"] = 5000  # Partial payment
        text = "sold 3 ctn indomie 5k each to Iya Tunde, paid 5000"
        
        result = self.process_payment_logic(text, test_data)
        
        self.assertIsNotNone(result)
        self.assertEqual(result["amount_paid"], 5000)
        self.assertEqual(result["total_amount"], 15000)
    
    def test_explicit_full_payment(self):
        """Test that explicit full payment equals transaction total"""
        test_data = create_test_data()
        test_data["amount_paid"] = None  # No payment extracted
        text = "sold 3 ctn indomie 5k each to Iya Tunde, fully paid"
        
        result = self.process_payment_logic(text, test_data)
        
        self.assertIsNotNone(result)
        self.assertEqual(result["amount_paid"], 15000)  # Should equal total
        self.assertEqual(result["total_amount"], 15000)
    
    def test_negative_payment_rejected(self):
        """Test that negative payment is rejected"""
        test_data = create_test_data()
        test_data["amount_paid"] = -1000  # Invalid negative payment
        text = "sold 3 ctn indomie 5k each to Iya Tunde"
        
        result = self.process_payment_logic(text, test_data)
        
        self.assertIsNone(result)  # Should be rejected
        self.assertTrue(len(self.test_module.st.error_messages) > 0)
        self.assertIn("Invalid amount_paid value", self.test_module.st.error_messages[0])
    
    def test_excessive_payment_rejected(self):
        """Test that payment exceeding total is rejected"""
        test_data = create_test_data()
        test_data["amount_paid"] = 20000  # Excessive payment
        text = "sold 3 ctn indomie 5k each to Iya Tunde"
        
        result = self.process_payment_logic(text, test_data)
        
        self.assertIsNone(result)  # Should be rejected
        self.assertTrue(len(self.test_module.st.error_messages) > 0)
        self.assertIn("exceeds total amount", self.test_module.st.error_messages[0])
    
    def test_purchase_no_payment(self):
        """Test purchase with no payment mentioned"""
        test_data = create_test_data(action="purchase", product="rice", 
                                   quantity=2, price_per_unit=80000)
        test_data["amount_paid"] = None
        text = "bought 2 bags of rice at 80k each"
        
        result = self.process_payment_logic(text, test_data)
        
        self.assertIsNotNone(result)
        self.assertEqual(result["amount_paid"], 0)
        self.assertEqual(result["total_amount"], 160000)  # 2 * 80000
    
    def test_paid_in_full_phrase(self):
        """Test 'paid in full' phrase recognition"""
        test_data = create_test_data()
        test_data["amount_paid"] = None
        text = "sold 3 ctn indomie 5k each to Iya Tunde, paid in full"
        
        result = self.process_payment_logic(text, test_data)
        
        self.assertIsNotNone(result)
        self.assertEqual(result["amount_paid"], 15000)  # Should equal total
        self.assertEqual(result["total_amount"], 15000)

def run_tests():
    """Run all payment logic tests"""
    print("Running payment logic tests...")
    unittest.main(argv=[''], exit=False, verbosity=2)

if __name__ == "__main__":
    run_tests()