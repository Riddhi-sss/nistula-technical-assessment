"""
Test suite for the Nistula Guest Message Handler.
Run with: python test_webhook.py

Tests 5 scenarios covering all major query types and edge cases.
Requires the server to be running: uvicorn src.main:app --reload
"""

import json
import urllib.request
import urllib.error

BASE_URL = "http://localhost:8000"

TESTS = [
    {
        "name": "Test 1 — Pre-sales availability + pricing (WhatsApp)",
        "payload": {
            "source": "whatsapp",
            "guest_name": "Rahul Sharma",
            "message": "Is the villa available from April 20 to 24? What is the rate for 2 adults?",
            "timestamp": "2026-05-05T10:30:00Z",
            "booking_ref": "NIS-2024-0891",
            "property_id": "villa-b1",
        },
        "expect_query_type": "pre_sales_availability",
        "expect_action_in": ["auto_send", "agent_review"],
    },
    {
        "name": "Test 2 — Complaint at 3am (WhatsApp)",
        "payload": {
            "source": "whatsapp",
            "guest_name": "Priya Menon",
            "message": "There is no hot water and we have guests arriving for breakfast in 4 hours. This is unacceptable. I want a refund for tonight.",
            "timestamp": "2026-05-12T03:00:00Z",
            "booking_ref": "NIS-2024-1023",
            "property_id": "villa-b1",
        },
        "expect_query_type": "complaint",
        "expect_action_in": ["escalate"],
    },
    {
        "name": "Test 3 — Post-sales check-in info (Booking.com)",
        "payload": {
            "source": "booking_com",
            "guest_name": "James Thornton",
            "message": "Hi, we arrive tomorrow. What time can we check in and what is the WiFi password?",
            "timestamp": "2026-04-19T14:00:00Z",
            "booking_ref": "NIS-2024-0774",
            "property_id": "villa-b1",
        },
        "expect_query_type": "post_sales_checkin",
        "expect_action_in": ["auto_send", "agent_review"],
    },
    {
        "name": "Test 4 — Special request (Instagram)",
        "payload": {
            "source": "instagram",
            "guest_name": "Anika Bose",
            "message": "Hey! We are celebrating our anniversary. Can we get an early check-in and maybe some flowers arranged?",
            "timestamp": "2026-05-01T09:15:00Z",
            "booking_ref": None,
            "property_id": "villa-b1",
        },
        "expect_query_type": "special_request",
        "expect_action_in": ["agent_review", "escalate"],
    },
    {
        "name": "Test 5 — Invalid source (edge case)",
        "payload": {
            "source": "telegram",
            "guest_name": "Test User",
            "message": "Hello",
            "timestamp": "2026-05-01T09:00:00Z",
            "booking_ref": None,
            "property_id": "villa-b1",
        },
        "expect_status": 422,
    },
]


def post_json(url, data):
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def run_tests():
    print("=" * 60)
    print("Nistula Guest Message Handler — Test Suite")
    print("=" * 60)

    passed = 0
    failed = 0

    for test in TESTS:
        print(f"\n{test['name']}")
        print("-" * 50)

        status, response = post_json(f"{BASE_URL}/webhook/message", test["payload"])

        # Edge case: expected HTTP error
        if "expect_status" in test:
            if status == test["expect_status"]:
                print(f"  ✓ Correctly returned HTTP {status}")
                passed += 1
            else:
                print(f"  ✗ Expected HTTP {test['expect_status']}, got {status}")
                failed += 1
            continue

        if status != 200:
            print(f"  ✗ Request failed with HTTP {status}: {response}")
            failed += 1
            continue

        print(f"  message_id      : {response.get('message_id')}")
        print(f"  query_type      : {response.get('query_type')}")
        print(f"  confidence_score: {response.get('confidence_score')}")
        print(f"  action          : {response.get('action')}")
        print(f"  drafted_reply   : {response.get('drafted_reply', '')[:120]}...")

        # Validate query type
        qt_ok = response.get("query_type") == test["expect_query_type"]
        action_ok = response.get("action") in test["expect_action_in"]

        if qt_ok and action_ok:
            print(f"  ✓ PASS")
            passed += 1
        else:
            if not qt_ok:
                print(f"  ✗ query_type: expected {test['expect_query_type']}, got {response.get('query_type')}")
            if not action_ok:
                print(f"  ✗ action: expected one of {test['expect_action_in']}, got {response.get('action')}")
            failed += 1

    print("\n" + "=" * 60)
    print(f"Results: {passed} passed, {failed} failed out of {len(TESTS)} tests")
    print("=" * 60)


if __name__ == "__main__":
    run_tests()
