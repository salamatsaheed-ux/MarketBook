#!/usr/bin/env python3
"""
Test the customer debt and payment functionality
"""

import sys
import os
import unittest
import sqlite3
import tempfile

# Add the parent directory to sys.path so we can import app functions
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

class CustomerDebtTests(unittest.TestCase):
    """Test customer debt and payment functionality"""
    
    def setUp(self):
        """Set up test fixtures"""
        # Create a temporary database for testing
        self.temp_db = tempfile.NamedTemporaryFile(delete=False, suffix='.db')
        self.temp_db.close()
        
        # Set the DB_PATH to our temporary database
        import app
        app.DB_PATH = self.temp_db.name
        
        # Initialize the database
        app.init_db()
        
        # Import the functions we want to test
        self.save_transaction_to_db = app.save_transaction_to_db
        self.save_payment_to_db = app.save_payment_to_db
        self.get_customer_balance = app.get_customer_balance
        self.get_all_customer_balances = app.get_all_customer_balances
        self.parse_payment_message = app.parse_payment_message
        
    def tearDown(self):
        """Clean up test fixtures"""
        os.unlink(self.temp_db.name)
    
    def test_save_payment_to_db(self):
        """Test saving a payment to the database"""
        # First create a sale
        sale_data = {
            "action": "sale",
            "product": "indomie",
            "quantity": 3,
            "unit": "cartons",
            "price_per_unit": 5000,
            "total_amount": 15000,
            "amount_paid": 0,
            "customer": "Iya Tunde"
        }
        saved, error = self.save_transaction_to_db(sale_data)
        self.assertTrue(saved, f"Failed to save sale: {error}")
        
        # Now save a payment
        saved, error = self.save_payment_to_db("Iya Tunde", 5000)
        self.assertTrue(saved, f"Failed to save payment: {error}")
        
        # Check the balance
        balance = self.get_customer_balance("Iya Tunde")
        self.assertEqual(balance, 10000)  # 15000 - 5000
    
    def test_get_customer_balance_with_no_transactions(self):
        """Test getting balance for customer with no transactions"""
        balance = self.get_customer_balance("Nonexistent Customer")
        self.assertEqual(balance, 0)
    
    def test_get_all_customer_balances(self):
        """Test getting all customer balances"""
        # Create a sale
        sale_data = {
            "action": "sale",
            "product": "indomie",
            "quantity": 3,
            "unit": "cartons",
            "price_per_unit": 5000,
            "total_amount": 15000,
            "amount_paid": 0,
            "customer": "Iya Tunde"
        }
        saved, error = self.save_transaction_to_db(sale_data)
        self.assertTrue(saved, f"Failed to save sale: {error}")
        
        # Create a payment
        saved, error = self.save_payment_to_db("Iya Tunde", 5000)
        self.assertTrue(saved, f"Failed to save payment: {error}")
        
        # Get all balances
        balances = self.get_all_customer_balances()
        self.assertEqual(len(balances), 1)
        self.assertEqual(balances[0][0], "Iya Tunde")  # customer name
        self.assertEqual(balances[0][1], 10000)       # balance
        
        # Add another customer with zero balance (should not appear)
        sale_data2 = {
            "action": "sale",
            "product": "rice",
            "quantity": 2,
            "unit": "bags",
            "price_per_unit": 80000,
            "total_amount": 160000,
            "amount_paid": 160000,  # Fully paid
            "customer": "Mama Bisi"
        }
        saved, error = self.save_transaction_to_db(sale_data2)
        self.assertTrue(saved, f"Failed to save sale: {error}")
        
        # Get all balances again
        balances = self.get_all_customer_balances()
        self.assertEqual(len(balances), 1)  # Still only one customer with non-zero balance
        self.assertEqual(balances[0][0], "Iya Tunde")
    
    def test_parse_payment_message_simple_case(self):
        """Test parsing simple payment message"""
        customer, amount = self.parse_payment_message("Iya Tunde paid 25k")
        self.assertEqual(customer, "Iya Tunde")
        self.assertEqual(amount, 25000)
    
    def test_parse_payment_message_different_formats(self):
        """Test parsing different payment message formats"""
        # Test "paid by" format
        customer, amount = self.parse_payment_message("Payment by Iya Tunde of 15k")
        self.assertEqual(customer, "Iya Tunde")
        self.assertEqual(amount, 15000)
        
        # Test "paid from" format
        customer, amount = self.parse_payment_message("Iya Tunde paid 30000")
        self.assertEqual(customer, "Iya Tunde")
        self.assertEqual(amount, 30000)
    
    def test_parse_payment_message_non_payment(self):
        """Test that non-payment messages return None"""
        customer, amount = self.parse_payment_message("Sold 3 cartons of indomie to Iya Tunde")
        self.assertIsNone(customer)
        self.assertIsNone(amount)

def run_tests():
    """Run all customer debt tests"""
    print("Running customer debt tests...")
    unittest.main(argv=[''], exit=False, verbosity=2)

if __name__ == "__main__":
    run_tests()