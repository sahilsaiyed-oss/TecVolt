import os
from decimal import Decimal
from fastapi.testclient import TestClient
from app.database import SessionLocal
from app.main import app
from app.models import Product


client = TestClient(app)


def create_test_product(slug="test-product"):
    db = SessionLocal()
    try:
        product = Product(
            name="Test Product",
            slug=slug,
            description="A test electronics product.",
            price=Decimal("1499.00"),
            stock=10,
            image_url="/static/images/product.svg",
            product_type="physical",
            category="Accessories",
        )
        db.add(product)
        db.commit()
        db.refresh(product)
        return {"id": product.id}
    finally:
        db.close()


def authenticated_user(email="techvolt@example.com", password="StrongPass123"):
    os.environ["EMAIL_MODE"] = "development"
    signup = client.post("/api/auth/signup", data={
        "full_name": "TechVolt Buyer",
        "email": email,
        "password": password,
    })
    assert signup.status_code == 200
    otp_request = client.post("/api/auth/request-otp", data={"email": email})
    assert otp_request.status_code == 200
    otp = otp_request.json().get("development_otp")
    verify = client.post("/api/auth/verify-otp", data={"email": email, "otp": otp})
    assert verify.status_code == 200
    return verify


def test_home_catalog_and_product_detail():
    response = client.get("/")
    assert response.status_code == 200
    assert b"PREMIUM TECH ESSENTIALS" in response.content
    assert b"Upgrade the way you work" in response.content
    assert b"Our Top Picks" in response.content
    assert b"/static/images/techvolt-hero.webp" in response.content
    catalogue = client.get("/api/products").json()
    assert catalogue == []
    assert b"No products are available." in response.content
    create_test_product()
    detail = client.get("/product/test-product")
    assert detail.status_code == 200


def test_unified_auth_card_and_customer_navbar(monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "development")
    guest = TestClient(app)
    home = guest.get("/")
    login = guest.get("/login")
    assert b"TechVolt" in home.content
    assert b"Products" in home.content and b"Cart" in home.content
    assert b"Login" in home.content and b"Sign Up" in home.content
    assert b'data-auth-tab="login"' in login.content
    assert b'data-auth-tab="signup"' in login.content
    assert login.content.count(b'id="otp-verify-form"') == 1
    assert b"Forgot Password?" in login.content
    for panel in ("otp-login", "signup", "otp-verify", "forgot", "forgot-reset"):
        assert f'data-auth-panel="{panel}" hidden'.encode() in login.content
    assert b".auth-form[hidden]{display:none}" in guest.get("/static/css/styles.css").content
    for path in (
        "/", "/products", "/product/wireless-headphones", "/about", "/contact",
        "/cart", "/checkout", "/login",
    ):
        page = guest.get(path)
        assert page.status_code == 200
        assert b'class="navbar"' in page.content
    signup = guest.post("/api/auth/signup", data={
        "full_name": "Navbar Customer",
        "email": "navbar-customer@example.com",
        "password": "StrongPass123",
    })
    otp = guest.post("/api/auth/request-otp", data={
        "email": signup.json()["email"],
    }).json()["development_otp"]
    assert guest.post("/api/auth/verify-otp", data={
        "email": signup.json()["email"], "otp": otp,
    }).status_code == 200
    for path in ("/account", "/account/orders"):
        page = guest.get(path)
        assert page.status_code == 200
        assert b'class="navbar"' in page.content
    assert guest.get("/admin", follow_redirects=False).headers["location"] == "/admin/login"
    assert guest.get("/api/admin/orders").status_code == 401


def test_smtp_missing_configuration_does_not_create_deliverable_otp(monkeypatch):
    from app.main import SessionLocal
    from app.models import OtpCode

    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_USERNAME", "")
    monkeypatch.setenv("SMTP_PASSWORD", "")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "")
    buyer = TestClient(app)
    signup = buyer.post("/api/auth/signup", data={
        "full_name": "SMTP Test Customer",
        "email": "smtp-missing-config@example.com",
        "password": "StrongPass123",
    })
    assert signup.status_code == 200

    response = buyer.post("/api/auth/request-otp", data={
        "email": signup.json()["email"],
    })
    assert response.status_code == 500
    assert "SMTP_USERNAME" in response.json()["detail"]

    db = SessionLocal()
    try:
        assert db.query(OtpCode).filter_by(email=signup.json()["email"]).count() == 0
    finally:
        db.close()


def test_customer_navbar_visible_with_admin_session():
    admin_browser = TestClient(app)
    login = admin_browser.post("/admin/login", data={
        "username": "admin",
        "password": "admin123",
    }, follow_redirects=False)
    assert login.status_code == 302

    home = admin_browser.get("/")
    assert b'class="site-header"' in home.content
    assert b'href="/login">Login</a>' in home.content
    assert b'href="/login">Sign Up</a>' in home.content

    customer_login = admin_browser.get("/login")
    assert b'class="site-header"' in customer_login.content
    assert b'data-auth-tab="login"' in customer_login.content
    assert b'data-auth-tab="signup"' in customer_login.content

    admin_dashboard = admin_browser.get("/admin")
    assert admin_dashboard.status_code == 200
    assert b'class="site-header"' not in admin_dashboard.content


def test_buy_now_and_cart_continue_after_otp(monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "development")
    product = create_test_product("buy-now-product")

    buyer = TestClient(app)
    buy = buyer.get(f"/buy/{product['id']}", follow_redirects=False)
    assert buy.status_code == 302 and buy.headers["location"] == "/login"
    signup = buyer.post("/api/auth/signup", data={
        "full_name": "Buy Now Tester",
        "email": "buy-now-otp@example.com",
        "password": "StrongPass123",
    })
    assert signup.status_code == 200
    otp = buyer.post("/api/auth/request-otp", data={"email": signup.json()["email"]}).json()["development_otp"]
    verified = buyer.post("/api/auth/verify-otp", data={
        "email": signup.json()["email"], "otp": otp,
    })
    assert verified.status_code == 200
    assert verified.json()["redirect"] == "/checkout"
    assert buyer.get("/checkout").status_code == 200

    cart_guest = TestClient(app)
    unauthenticated_add = cart_guest.post("/api/cart/add", data={
        "product_id": product["id"], "quantity": 1,
    })
    assert unauthenticated_add.status_code == 401
    pending = cart_guest.post("/api/auth/pending-action", data={
        "action": "cart", "product_id": product["id"],
    })
    assert pending.status_code == 200
    signup = cart_guest.post("/api/auth/signup", data={
        "full_name": "Cart OTP Tester",
        "email": "cart-otp@example.com",
        "password": "StrongPass123",
    })
    otp = cart_guest.post(
        "/api/auth/request-otp", data={"email": signup.json()["email"]}
    ).json()["development_otp"]
    verified = cart_guest.post("/api/auth/verify-otp", data={
        "email": signup.json()["email"], "otp": otp,
    })
    assert verified.json()["redirect"] == "/cart"
    cart = cart_guest.get("/api/cart").json()
    assert cart["item_count"] == 1
    assert len(cart["items"]) == 1


def test_admin_orders_filters():
    from app.main import SessionLocal
    from app.models import Customer, Order, Payment

    client.post("/admin/login", data={
        "username": "admin",
        "password": "admin123",
    }, follow_redirects=False)
    page = client.get("/admin/orders")
    assert page.status_code == 200
    assert b"orders-payment-filter" in page.content
    assert b"orders-method-filter" in page.content
    assert b"orders-status-filter" in page.content

    db = SessionLocal()
    customer = Customer(
        full_name="Filter Test Customer",
        email="orders-filter@example.com",
        phone="9876543210",
        address="1 Filter Street",
        city="Ahmedabad",
        state="Gujarat",
        postal_code="380001",
    )
    db.add(customer)
    db.flush()
    verified = Order(
        order_number="TV-FILTER-VERIFIED",
        customer_id=customer.id,
        status="Delivered",
        total_amount="1200.00",
    )
    pending = Order(
        order_number="TV-FILTER-PENDING",
        customer_id=customer.id,
        status="Payment Pending",
        total_amount="900.00",
    )
    db.add_all([verified, pending])
    db.flush()
    db.add(Payment(
        order_id=verified.id,
        provider="razorpay_test",
        status="Verified",
        amount="1200.00",
    ))
    db.commit()
    verified_id, pending_id = verified.id, pending.id
    db.close()

    try:
        verified_rows = client.get(
            "/api/admin/orders", params={"payment_filter": "Verified"}
        ).json()
        assert [row["id"] for row in verified_rows] == [verified_id]
        razorpay_rows = client.get(
            "/api/admin/orders", params={"method_filter": "razorpay_test"}
        ).json()
        assert [row["id"] for row in razorpay_rows] == [verified_id]
        pending_rows = client.get(
            "/api/admin/orders", params={"payment_filter": "Pending"}
        ).json()
        assert [row["id"] for row in pending_rows] == [pending_id]
        missing_payment_rows = client.get(
            "/api/admin/orders", params={"method_filter": "unknown"}
        ).json()
        assert [row["id"] for row in missing_payment_rows] == [pending_id]
        numeric_id_rows = client.get(
            "/api/admin/orders", params={"search": str(pending_id)}
        ).json()
        assert [row["id"] for row in numeric_id_rows] == [pending_id]
        status_rows = client.get(
            "/api/admin/orders", params={"status_filter": "Payment Pending"}
        ).json()
        assert [row["id"] for row in status_rows] == [pending_id]
    finally:
        db = SessionLocal()
        db.query(Payment).filter(
            Payment.order_id.in_([verified_id, pending_id])
        ).delete(synchronize_session=False)
        db.query(Order).filter(
            Order.id.in_([verified_id, pending_id])
        ).delete(synchronize_session=False)
        db.query(Customer).filter(Customer.email == "orders-filter@example.com").delete()
        db.commit()
        db.close()


def test_signup_password_login_logout_and_forgot_password(monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "development")
    client.post("/admin/logout")
    authenticated_user("password-flow@example.com")
    signed_in_home = client.get("/")
    assert b"My Orders" in signed_in_home.content
    assert b"Logout" in signed_in_home.content
    assert b"Sign Up" not in signed_in_home.content
    logout = client.post("/logout", follow_redirects=False)
    assert logout.status_code == 302
    login = client.post("/api/auth/password-login", data={
        "email": "password-flow@example.com",
        "password": "StrongPass123",
    })
    assert login.status_code == 200
    forgot = client.post("/api/auth/forgot-password", data={
        "email": "password-flow@example.com",
    })
    assert forgot.status_code == 200
    reset = client.post("/api/auth/reset-password", data={
        "email": "password-flow@example.com",
        "otp": forgot.json()["development_otp"],
        "new_password": "NewStrongPass123",
        "confirm_password": "NewStrongPass123",
    })
    assert reset.status_code == 200
    client.post("/logout")
    relogin = client.post("/api/auth/password-login", data={
        "email": "password-flow@example.com",
        "password": "NewStrongPass123",
    })
    assert relogin.status_code == 200


def test_cart_buy_now_and_physical_checkout(monkeypatch):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "")
    authenticated_user("checkout-flow@example.com")
    product = create_test_product("checkout-product")
    add = client.post("/api/cart/add", data={
        "product_id": product["id"], "quantity": 2,
    })
    assert add.status_code == 200
    cart = client.get("/api/cart")
    assert cart.status_code == 200
    assert cart.json()["item_count"] == 2

    buy = client.get(f"/buy/{product['id']}", follow_redirects=False)
    assert buy.status_code == 302
    checkout = client.post("/api/checkout", data={
        "full_name": "TechVolt Buyer",
        "email": "checkout-flow@example.com",
        "phone": "9876543210",
        "address": "12 Test Technology Road",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "postal_code": "380001",
        "payment_method": "razorpay_test",
    })
    assert checkout.status_code == 503
    assert "Razorpay Test" in checkout.json()["detail"]


def test_razorpay_order_signature_and_duplicate_verification(monkeypatch):
    import hashlib
    import hmac
    import sys
    import types

    class FakeOrders:
        def create(self, payload):
            assert payload["currency"] == "INR"
            assert payload["amount"] > 0
            return {"id": "order_techvolt_test"}

    class FakeClient:
        def __init__(self, auth):
            self.order = FakeOrders()

    monkeypatch.setitem(sys.modules, "razorpay", types.SimpleNamespace(Client=FakeClient))
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_example")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test-secret")
    authenticated_user("razorpay-flow@example.com")
    product = create_test_product("razorpay-product")
    client.post("/api/cart/add", data={"product_id": product["id"], "quantity": 1})
    checkout = client.post("/api/checkout", data={
        "full_name": "Razorpay Buyer",
        "email": "razorpay-flow@example.com",
        "phone": "9876543210",
        "address": "15 Gadget Lane",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "postal_code": "380001",
        "payment_method": "razorpay_test",
    })
    assert checkout.status_code == 200
    order_id = checkout.json()["order_id"]
    payment_id = "pay_techvolt_test"
    signature = hmac.new(
        b"test-secret",
        f"order_techvolt_test|{payment_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    verified = client.post(f"/api/payments/{order_id}/verify", data={
        "razorpay_order_id": "order_techvolt_test",
        "razorpay_payment_id": payment_id,
        "razorpay_signature": signature,
    })
    assert verified.status_code == 200
    assert verified.json()["status"] == "Verified"
    duplicate = client.post(f"/api/payments/{order_id}/verify", data={
        "razorpay_order_id": "order_techvolt_test",
        "razorpay_payment_id": payment_id,
        "razorpay_signature": signature,
    })
    assert duplicate.status_code == 200
    client.post("/admin/login", data={
        "username": "admin", "password": "admin123",
    }, follow_redirects=False)
    approved = client.post(f"/api/admin/orders/{order_id}/approve")
    assert approved.status_code == 200
    created = client.post(f"/api/admin/orders/{order_id}/shipment")
    assert created.status_code == 200
    assert created.json()["courier"] == "Mock Courier"
    shipment_id = created.json()["id"]
    awb = created.json()["awb_number"]
    shipment_page = client.get("/admin/shipments")
    assert shipment_page.status_code == 200
    assert b"Shipment ID" in shipment_page.content
    assert b"Current checkpoint" in shipment_page.content
    assert b"Next checkpoint" in shipment_page.content
    assert b"Last checkpoint" not in shipment_page.content
    assert b"Pickup scheduled" not in shipment_page.content
    assert shipment_page.content.count(b'class="timeline-item"') == 3
    tracking = client.get(f"/api/tracking/{awb}")
    assert tracking.status_code == 200
    assert tracking.json()["shipment"]["provider"] == "mock"
    assert len(tracking.json()["timeline"]) == 3
    assert "next_checkpoint_eta" in tracking.json()["shipment"]
    expected_statuses = [
        "Picked up from seller", "Departed origin facility", "Reached sorting hub",
        "Departed sorting hub", "Reached destination city", "Out for Delivery", "Delivered",
    ]
    for expected in expected_statuses:
        advanced = client.post(f"/api/admin/shipments/{shipment_id}/advance")
        assert advanced.status_code == 200
        assert advanced.json()["shipment_status"] == expected
    delivered_page = client.get(f"/tracking/{awb}")
    assert delivered_page.status_code == 200
    assert b"Simulated Tracking" in delivered_page.content
    assert b"not live courier" in delivered_page.content.lower()
    final_tracking = client.get(f"/api/tracking/{awb}").json()
    assert final_tracking["order_status"] == "Delivered"
    assert final_tracking["shipment"]["tracking_status"] == "Delivered"
    assert len(final_tracking["timeline"]) == 10
    assert len({event["status"] for event in final_tracking["timeline"]}) == 10
    assert client.post(f"/api/admin/shipments/{shipment_id}/advance").status_code == 400
    assert client.post(f"/api/admin/orders/{order_id}/status", params={
        "status_value": "Shipped",
    }).status_code == 400


def test_demo_payment_is_removed():
    response = client.post("/api/payments/999/demo-complete")
    assert response.status_code == 404
    checkout_page = client.get("/checkout")
    assert checkout_page.status_code in {200, 302, 401, 403}
    if checkout_page.status_code == 200:
        assert b"Demo Payment" not in checkout_page.content


def test_admin_login_protection_product_crud_and_shipment(monkeypatch):
    anonymous = TestClient(app)
    dashboard_redirect = anonymous.get("/admin", follow_redirects=False)
    assert dashboard_redirect.status_code == 303
    assert dashboard_redirect.headers["location"] == "/admin/login"
    login_redirect = anonymous.get("/admin/login", follow_redirects=False)
    assert login_redirect.status_code == 302
    assert login_redirect.headers["location"] == "/login"
    login_page = anonymous.get("/login")
    assert b"Email or Admin ID" in login_page.content
    assert anonymous.get("/api/admin/orders").status_code == 401
    login = client.post("/admin/login", data={
        "username": "admin",
        "password": "admin123",
    }, follow_redirects=False)
    assert login.status_code == 302
    dashboard = client.get("/admin")
    assert dashboard.status_code == 200
    assert b"Store" in dashboard.content

    create = client.post("/api/admin/courses", data={
        "name": "Test Gadget",
        "slug": "test-gadget",
        "description": "A temporary physical gadget.",
        "price": "1499",
        "category": "Accessories",
        "stock": "10",
        "product_type": "physical",
        "sku": "TV-TEST-001",
        "specifications": "USB-C|Lightweight",
    })
    assert create.status_code == 200
    product_id = create.json()["id"]
    update = client.post(f"/api/admin/courses/{product_id}/update", data={
        "name": "Updated Gadget",
        "description": "Updated physical gadget.",
        "category": "Accessories",
        "price": "1599",
        "stock": "8",
        "sku": "TV-TEST-002",
        "specifications": "Bluetooth|USB-C",
        "is_active": "1",
    })
    assert update.status_code == 200
    toggle = client.post(f"/api/admin/courses/{product_id}/toggle")
    assert toggle.status_code == 200
    delete = client.post(f"/api/admin/courses/{product_id}/delete")
    assert delete.status_code == 200


def test_admin_store_preview_blocks_checkout():
    client.post("/admin/login", data={"username": "admin", "password": "admin123"},
                follow_redirects=False)
    preview = client.get("/store-preview", follow_redirects=False)
    assert preview.status_code == 302
    homepage = client.get("/")
    assert homepage.status_code == 200
    assert b"Admin Store Preview" in homepage.content
    assert b"purchasing is disabled" in homepage.content
    returned = client.get("/admin")
    assert returned.status_code == 200
    assert b"Admin Store Preview" not in client.get("/").content
    client.get("/store-preview", follow_redirects=False)
    assert b"Admin Store Preview" in client.get("/").content
    guest = TestClient(app)
    assert b"Admin Store Preview" not in guest.get("/").content
    client.get("/admin")


def test_admin_product_image_upload_and_validation():
    import base64
    from pathlib import Path

    client.post("/admin/login", data={
        "username": "admin", "password": "admin123",
    }, follow_redirects=False)
    admin_page = client.get("/admin/courses")
    assert b"Product image" in admin_page.content
    assert b"image-preview" in admin_page.content
    image = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/rQAAAABJRU5ErkJggg=="
    )
    create = client.post("/api/admin/courses", data={
        "name": "Upload Test Product",
        "slug": "upload-test-product",
        "description": "Image upload test.",
        "price": "1200",
        "product_type": "physical",
        "stock": "2",
    }, files={"thumbnail": ("test.png", image, "image/png")})
    assert create.status_code == 200
    product_id = create.json()["id"]
    from app.main import SessionLocal
    from app.models import Product
    db = SessionLocal()
    product = db.query(Product).filter(Product.id == product_id).first()
    image_url = product.image_url
    db.close()
    assert image_url.startswith("/static/uploads/")
    assert client.get(image_url).status_code == 200
    uploaded_urls = [image_url]
    update = client.post(f"/api/admin/courses/{product_id}/update", data={
        "name": "Upload Test Product",
        "description": "Image replaced.",
        "price": "1200",
        "discount_price": "",
    }, files={
        "thumbnail": ("replacement.png", image, "image/png"),
    })
    assert update.status_code == 200, update.text
    db = SessionLocal()
    product = db.query(Product).filter(Product.id == product_id).first()
    uploaded_urls.append(product.image_url)
    db.close()
    product_page = client.get("/product/upload-test-product")
    assert product_page.status_code == 200
    assert uploaded_urls[-1].split("/")[-1].encode() in product_page.content
    invalid = client.post(f"/api/admin/courses/{product_id}/update", data={
        "name": "Upload Test Product",
        "description": "Bad upload.",
        "price": "1200",
    }, files={"thumbnail": ("unsafe.svg", b"<svg></svg>", "image/svg+xml")})
    assert invalid.status_code == 400
    too_large = client.post(f"/api/admin/courses/{product_id}/update", data={
        "name": "Upload Test Product",
        "description": "Oversize upload.",
        "price": "1200",
    }, files={"thumbnail": (
        "too-large.png", b"\x89PNG\r\n\x1a\n" + b"x" * (5 * 1024 * 1024),
        "image/png",
    )})
    assert too_large.status_code == 400
    client.post(f"/api/admin/courses/{product_id}/delete")
    for image_path in uploaded_urls:
        uploaded = Path("app/static") / image_path.removeprefix("/static/")
        if uploaded.exists():
            uploaded.unlink()


def test_contact_form_and_tracking_pages():
    contact = client.post("/api/contact", data={
        "name": "Store Visitor",
        "email": "visitor@example.com",
        "subject": "Product question",
        "message": "Please provide more product availability information.",
    })
    assert contact.status_code == 200
    tracking = client.get("/tracking", follow_redirects=False)
    assert tracking.status_code in {200, 302}
