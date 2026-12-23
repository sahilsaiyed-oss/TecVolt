import hashlib
import hmac
import os
import secrets
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import httpx

from sqlalchemy.orm import Session

from app.models import Payment, Shipment, TrackingEvent


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        salt, digest = password_hash.split("$", 1)
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt.encode(), 100_000
        ).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, AttributeError):
        return False


def create_mock_payment(order, db: Session):
    payment = order.payment
    payment.provider = "mock"
    payment.gateway_order_id = f"MOCK_ORDER_{order.order_number}"
    db.commit()
    return {
        "mode": "mock",
        "gateway_order_id": payment.gateway_order_id,
        "amount": float(payment.amount),
        "currency": "INR",
    }


def complete_mock_payment(order, success: bool, db: Session):
    payment = order.payment
    if payment.status in ("Paid", "Failed"):
        return payment.status

    if success:
        payment.status = "Paid"
        payment.payment_id = f"MOCK_PAY_{uuid.uuid4().hex[:12].upper()}"
        order.status = "Pending"
    else:
        payment.status = "Failed"
        order.status = "Payment Failed"
    db.commit()
    return payment.status


def verify_real_payment(order, razorpay_order_id: str, payment_id: str,
                        signature: str) -> bool:
    secret = os.getenv("RAZORPAY_KEY_SECRET", "")
    if not secret:
        return False
    message = f"{razorpay_order_id}|{payment_id}"
    expected = hmac.new(
        secret.encode(), message.encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def create_mock_shipment(order, db: Session):
    existing = db.query(Shipment).filter(Shipment.order_id == order.id).first()
    if existing:
        return existing

    now = datetime.utcnow()
    suffix = uuid.uuid4().hex[:10].upper()
    origin_city = os.getenv("SHIPMENT_ORIGIN_CITY", "Ahmedabad").strip() or "Ahmedabad"
    shipment = Shipment(
        order_id=order.id,
        courier_name="Mock Courier",
        shipment_id=f"VC-SHP-{suffix}",
        awb_number=f"VC{uuid.uuid4().hex[:12].upper()}",
        tracking_url=f"/track/{order.order_number}",
        tracking_status="Shipment Created",
        provider="mock",
        origin_city=origin_city,
        destination_city=order.customer.city,
        destination_address=order.customer.address,
        pickup_at=now + timedelta(hours=12),
        estimated_delivery_at=now + timedelta(days=4),
        vehicle_type="Line-haul truck and delivery van",
        vehicle_reference=f"TV-MOCK-{uuid.uuid4().hex[:6].upper()}",
        simulated_stage=1,
    )
    db.add(shipment)
    db.flush()
    db.add_all([
        TrackingEvent(
            shipment_id=shipment.id,
            status="Order Confirmed",
            description="Payment verified and the order was confirmed by TechVolt.",
            event_at=order.created_at,
        ),
        TrackingEvent(
            shipment_id=shipment.id,
            status="Shipment Created",
            description=f"Mock Courier created shipment {shipment.shipment_id}.",
            event_at=now,
        ),
        TrackingEvent(
            shipment_id=shipment.id,
            status="Pickup Scheduled",
            description=f"Seller pickup is scheduled for {shipment.pickup_at:%d %b %Y, %I:%M %p}.",
            event_at=now,
        ),
    ])
    order.status = "Shipment Created"
    db.commit()
    db.refresh(shipment)
    return shipment


def create_shiprocket_shipment(order, db: Session):
    existing = db.query(Shipment).filter(Shipment.order_id == order.id).first()
    if existing:
        return existing

    email = os.getenv("SHIPROCKET_EMAIL", "")
    password = os.getenv("SHIPROCKET_PASSWORD", "")
    base_url = os.getenv(
        "SHIPROCKET_API_BASE_URL",
        "https://apiv2.shiprocket.in/v1/external",
    )
    if not email or not password:
        raise RuntimeError("Shiprocket credentials are not configured")

    with httpx.Client(timeout=15) as client:
        login = client.post(
            f"{base_url}/auth/login",
            json={"email": email, "password": password},
        )
        login.raise_for_status()
        token = login.json()["token"]
        response = client.post(
            f"{base_url}/orders/create/adhoc",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "order_id": order.order_number,
                "order_date": order.created_at.strftime("%Y-%m-%d"),
                "billing_customer_name": order.customer.full_name,
                "billing_email": order.customer.email,
                "billing_phone": order.customer.phone,
                "billing_address": order.customer.address,
                "billing_city": order.customer.city,
                "billing_state": order.customer.state,
                "billing_pincode": order.customer.postal_code,
                "shipping_is_billing": True,
                "payment_method": "Prepaid",
                "sub_total": float(order.total_amount),
                "length": 10,
                "breadth": 10,
                "height": 5,
                "weight": 0.5,
                "order_items": [
                    {
                        "name": item.product.name,
                        "sku": f"VC-{item.product.id}",
                        "units": item.quantity,
                        "selling_price": float(item.unit_price),
                    }
                    for item in order.items
                ],
            },
        )
        response.raise_for_status()
        data = response.json()

    shipment = Shipment(
        order_id=order.id,
        courier_name=data.get("courier_name") or "Shiprocket",
        shipment_id=str(data["shipment_id"]),
        awb_number=str(data["awb_code"]),
        tracking_url=data.get("awb_assign_date"),
        tracking_status="Shipment Created",
        provider="shiprocket",
    )
    db.add(shipment)
    db.flush()
    db.add(TrackingEvent(
        shipment_id=shipment.id,
        status="Shipment Created",
        description="Shipment created through Shiprocket.",
    ))
    order.status = "Shipment Created"
    db.commit()
    db.refresh(shipment)
    return shipment
