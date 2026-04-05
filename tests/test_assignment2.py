import os
import time
import uuid
import pytest
import requests
import pymongo
from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────
BASE_URL    = "http://localhost:8000"
USER_V1_URL = "http://localhost:5002"
USER_V2_URL = "http://localhost:5003"

MONGO_USERNAME = os.getenv("MONGO_USERNAME", "admin")
MONGO_PASSWORD = os.getenv("MONGO_PASSWORD", "admin123")
DATABASE_NAME  = os.getenv("DATABASE_NAME", "aware_db")


# ─────────────────────────────────────────
# Helper
# ─────────────────────────────────────────
def unique_email(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:6]}@example.com"


# ─────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────
@pytest.fixture(scope="module")
def mongo_client():
    client = pymongo.MongoClient(
        host="localhost",
        port=27017,
        username=MONGO_USERNAME,
        password=MONGO_PASSWORD,
        authSource="admin"
    )
    yield client
    client.close()


# ─────────────────────────────────────────
# TC_01 – User Creation and Retrieval
# Requirement: REQ-1.1
# ─────────────────────────────────────────
def test_TC01_user_creation_and_retrieval(mongo_client):
    """TC_01: Create a user via API Gateway and verify in MongoDB."""

    email = unique_email("anas")

    payload = {
        "firstName": "Anas",
        "lastName": "ElFali",
        "emails": [email],
        "deliveryAddress": {
            "street": "123 Concordia St",
            "city": "Montreal",
            "state": "QC",
            "postalCode": "H3G1M8",
            "country": "Canada"
        }
    }

    # Step 1: POST /users/
    response = requests.post(f"{BASE_URL}/users/", json=payload)
    assert response.status_code == 201, \
        f"Expected 201, got {response.status_code}: {response.text}"

    created_user = response.json()
    user_id = created_user["userId"]

    # Step 2: Verify fields in response
    assert created_user["firstName"] == "Anas"
    assert created_user["lastName"] == "ElFali"
    assert email in created_user["emails"]

    # Step 3: Verify user exists in MongoDB
    db = mongo_client[DATABASE_NAME]
    user_in_db = db["users"].find_one({"userId": user_id})
    assert user_in_db is not None, "User not found in MongoDB"
    assert user_in_db["emails"] == [email]

    print(f"\n[TC_01] PASS – User created with ID: {user_id}")


# ─────────────────────────────────────────
# TC_02 – Order Creation with Existing User
# Requirement: REQ-1.2, REQ-3.1
# ─────────────────────────────────────────
def test_TC02_order_creation_with_existing_user(mongo_client):
    """TC_02: Create a user then place an order referencing that user."""

    email_tc02 = unique_email("mikelange")

    # Step 1: Create user
    user_payload = {
        "firstName": "Mikelange",
        "lastName": "Tester",
        "emails": [email_tc02],
        "deliveryAddress": {
            "street": "456 Order Ave",
            "city": "Montreal",
            "state": "QC",
            "postalCode": "H1A1A1",
            "country": "Canada"
        }
    }
    user_response = requests.post(f"{BASE_URL}/users/", json=user_payload)
    assert user_response.status_code == 201, \
        f"User creation failed: {user_response.text}"
    user_id = user_response.json()["userId"]

    # Step 2: Create order referencing that user
    order_payload = {
        "userId": user_id,
        "userEmails": [email_tc02],
        "deliveryAddress": {
            "street": "456 Order Ave",
            "city": "Montreal",
            "state": "QC",
            "postalCode": "H1A1A1",
            "country": "Canada"
        },
        "orderStatus": "under process",
        "items": [
            {"itemId": "item-001", "quantity": 1, "price": 999.99},
            {"itemId": "item-002", "quantity": 2, "price": 29.99}
        ]
    }
    order_response = requests.post(f"{BASE_URL}/orders/", json=order_payload)
    assert order_response.status_code == 201, \
        f"Order creation failed: {order_response.text}"

    created_order = order_response.json()
    order_id = created_order["orderId"]

    # Step 3: Verify order in MongoDB
    db = mongo_client[DATABASE_NAME]
    order_in_db = db["orders"].find_one({"orderId": order_id})
    assert order_in_db is not None, "Order not found in MongoDB"
    assert order_in_db["userEmails"] == [email_tc02]
    assert order_in_db["orderStatus"] == "under process"

    print(f"\n[TC_02] PASS – Order created with ID: {order_id} for user: {user_id}")


# ─────────────────────────────────────────
# TC_03 – Event-Driven User Update Propagation
# Requirement: REQ-2.1, REQ-3.1
# ─────────────────────────────────────────
def test_TC03_event_driven_update_propagation(mongo_client):
    """TC_03: Update user email and verify RabbitMQ propagates change to orders."""

    email_before = unique_email("event.before")
    email_after  = unique_email("event.after")

    # Step 1: Create user
    user_payload = {
        "firstName": "Event",
        "lastName": "Driven",
        "emails": [email_before],
        "deliveryAddress": {
            "street": "789 Rabbit St",
            "city": "Montreal",
            "state": "QC",
            "postalCode": "H2X1X1",
            "country": "Canada"
        }
    }
    user_response = requests.post(f"{BASE_URL}/users/", json=user_payload)
    assert user_response.status_code == 201, \
        f"User creation failed: {user_response.text}"
    user_id = user_response.json()["userId"]

    # Step 2: Create order for that user
    order_payload = {
        "userId": user_id,
        "userEmails": [email_before],
        "deliveryAddress": {
            "street": "789 Rabbit St",
            "city": "Montreal",
            "state": "QC",
            "postalCode": "H2X1X1",
            "country": "Canada"
        },
        "orderStatus": "under process",
        "items": [
            {"itemId": "item-book-01", "quantity": 1, "price": 19.99}
        ]
    }
    order_response = requests.post(f"{BASE_URL}/orders/", json=order_payload)
    assert order_response.status_code == 201, \
        f"Order creation failed: {order_response.text}"
    order_id = order_response.json()["orderId"]

    # Step 3: Update user email via PUT
    update_payload = {
        "emails": [email_after],
        "deliveryAddress": {
            "street": "789 Rabbit St",
            "city": "Montreal",
            "state": "QC",
            "postalCode": "H2X1X1",
            "country": "Canada"
        }
    }
    update_response = requests.put(f"{BASE_URL}/users/{user_id}", json=update_payload)
    assert update_response.status_code == 200, \
        f"User update failed: {update_response.text}"

    # Step 4: Wait for RabbitMQ event propagation
    time.sleep(3)

    # Step 5: Verify order email was updated in MongoDB
    db = mongo_client[DATABASE_NAME]
    order_in_db = db["orders"].find_one({"orderId": order_id})
    assert order_in_db is not None, "Order not found in MongoDB"
    assert order_in_db["userEmails"] == [email_after], \
        f"Expected updated email in order, got: {order_in_db['userEmails']}"

    print(f"\n[TC_03] PASS – Order {order_id} email synced via RabbitMQ")


# ─────────────────────────────────────────
# TC_04 – API Gateway Strangler Pattern Routing
# Requirement: REQ-1.3
# ─────────────────────────────────────────
def test_TC04_strangler_pattern_routing():
    """TC_04: Verify Kong routes traffic correctly between v1 and v2."""

    # Step 1: Verify v1 is reachable directly
    response_v1 = requests.get(f"{USER_V1_URL}/")
    assert response_v1.status_code == 200, "User Service v1 not reachable"

    # Step 2: Verify v2 is reachable directly
    response_v2 = requests.get(f"{USER_V2_URL}/")
    assert response_v2.status_code == 200, "User Service v2 not reachable"

    # Step 3: Send 10 requests through Kong and verify all succeed
    total_requests = 10
    success_count = 0

    for i in range(total_requests):
        payload = {
            "firstName": "RouteTest",
            "lastName": f"User{i}",
            "emails": [unique_email(f"route{i}")],
            "deliveryAddress": {
                "street": "1 Route St",
                "city": "Montreal",
                "state": "QC",
                "postalCode": "H1H1H1",
                "country": "Canada"
            }
        }
        response = requests.post(f"{BASE_URL}/users/", json=payload)
        if response.status_code == 201:
            success_count += 1

    # All 10 requests should succeed through Kong gateway
    assert success_count == total_requests, \
        f"Only {success_count}/{total_requests} requests succeeded through Kong"

    print(f"\n[TC_04] PASS – {success_count}/{total_requests} requests "
          f"routed successfully through Kong API Gateway")