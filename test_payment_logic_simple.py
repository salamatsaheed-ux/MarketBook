#!/usr/bin/env python3
"""
Simple test script for payment logic validation
"""

# Test data structures
test_cases = [
    {
        "name": "No payment mentioned",
        "input": {
            "amount_paid": None
        },
        "expected": 0
    },
    {
        "name": "Partial payment",
        "input": {
            "amount_paid": 5000
        },
        "expected": 5000
    },
    {
        "name": "Invalid negative payment",
        "input": {
            "amount_paid": -1000
        },
        "expected": "Error"
    },
    {
        "name": "Overpayment",
        "input": {
            "amount_paid": 20000
        },
        "expected": "Error"
    }
]

print("Payment Logic Test Cases:")
for case in test_cases:
    print(f"- {case['name']}: {case['input']} -> Expected: {case['expected']}")