import hashlib
import os
import secrets
import smtplib
import uuid
import hmac
import logging
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Form, HTTPException, Request, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import or_
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.database import Base, SessionLocal, engine, get_db
from app.models import (
    Admin, CartItem, Customer, Enrollment, OtpCode, Order, OrderItem,
    Payment, PaymentAttempt, ContactSubmission, CourseModule, CourseLesson,
    Product, Shipment, TrackingEvent, User,
)
from app.services import (
    complete_mock_payment, create_mock_payment, create_mock_shipment,
    hash_password, verify_password,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")
logger = logging.getLogger("techvolt.otp")

app = FastAPI(title="TechVolt", version="2.0.0")
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SECRET_KEY", "techvolt-demo-secret"))
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


COURSES = [
    {
        "name": "Wireless Headphones",
        "slug": "wireless-headphones",
        "description": "Immersive over-ear wireless headphones with balanced sound, long battery life, and comfortable all-day cushioning.",
        "price": "2999.00", "category": "Audio",
        "specifications": "Bluetooth 5.3|40 mm drivers|30-hour battery|Noise isolation|USB-C charging",
        "sku": "TV-AUDIO-001", "image_url": "/static/images/product.svg",
    },
    {
        "name": "Mechanical Keyboard",
        "slug": "mechanical-keyboard",
        "description": "A compact mechanical keyboard designed for responsive typing, customisable backlighting, and reliable gaming performance.",
        "price": "4499.00", "category": "Accessories",
        "specifications": "75% layout|Hot-swappable switches|RGB backlight|USB-C|Multi-device wireless",
        "sku": "TV-KEY-001", "image_url": "/static/images/product.svg",
    },
    {
        "name": "Smart Watch",
        "slug": "smart-watch",
        "description": "A feature-rich smart watch for daily fitness tracking, notifications, and practical health insights.",
        "price": "3499.00", "category": "Wearables",
        "specifications": "1.43-inch AMOLED|Heart-rate tracking|Sleep tracking|IP68|7-day battery",
        "sku": "TV-WEAR-001", "image_url": "/static/images/product.svg",
    },
]

SIMULATED_JOURNEY = [
    ("Pickup Scheduled", "The seller pickup has been arranged."),
    ("Picked up from seller", "The parcel was collected from the TechVolt dispatch point."),
    ("Departed origin facility", "The parcel departed the origin sorting facility."),
    ("Reached sorting hub", "The parcel reached a regional sorting hub."),
    ("Departed sorting hub", "The parcel left the regional sorting hub."),
    ("Reached destination city", "The parcel reached the destination-city delivery facility."),
    ("Out for Delivery", "The parcel is with a Mock Courier delivery associate."),
    ("Delivered", "The parcel was marked delivered in this simulated tracking flow."),
]


def add_tracking_event(shipment: Shipment, status: str, description: str,
                       db: Session):
    last_event = db.query(TrackingEvent).filter(
        TrackingEvent.shipment_id == shipment.id
    ).order_by(TrackingEvent.event_at.desc(), TrackingEvent.id.desc()).first()
    event_at = datetime.utcnow()
    if last_event and event_at <= last_event.event_at:
        event_at = last_event.event_at + timedelta(microseconds=1)
    event = TrackingEvent(
        shipment_id=shipment.id,
        status=status,
        description=description,
        event_at=event_at,
    )
    db.add(event)
    return event


def shipment_tracking_details(shipment: Shipment):
    order = shipment.order
    stage = max(0, min(shipment.simulated_stage or 0, len(SIMULATED_JOURNEY)))
    last_event = max(
        shipment.timeline,
        key=lambda event: (event.event_at, event.id),
        default=None,
    )
    origin = shipment.origin_city or os.getenv("SHIPMENT_ORIGIN_CITY", "Ahmedabad")
    destination = shipment.destination_city or order.customer.city
    address = shipment.destination_address or order.customer.address
    if stage <= 1:
        current_location = f"TechVolt dispatch point, {origin}"
    elif stage <= 3:
        current_location = f"{origin} origin facility"
    elif stage <= 5:
        current_location = "Regional sorting hub"
    elif stage == 6:
        current_location = f"{destination} delivery facility"
    elif stage == 7:
        current_location = "Local delivery hub"
    else:
        current_location = address
    next_checkpoint = (
        SIMULATED_JOURNEY[stage][0]
        if stage < len(SIMULATED_JOURNEY) else "Journey complete"
    )
    estimated_delivery = shipment.estimated_delivery_at or (
        shipment.created_at + timedelta(days=4)
    )
    return {
        "origin_city": origin,
        "destination_city": destination,
        "destination_address": address,
        "route": f"{origin} -> Sorting Hub -> {destination} -> Local Delivery Hub -> Customer Address",
        "current_location": current_location,
        "next_checkpoint": next_checkpoint,
        "last_checkpoint_at": last_event.event_at if last_event else shipment.created_at,
        "next_checkpoint_eta": (
            shipment.pickup_at if stage == 1 and shipment.pickup_at else
            last_event.event_at + timedelta(hours=8)
            if stage < len(SIMULATED_JOURNEY) and last_event else None
        ),
        "estimated_delivery_at": estimated_delivery,
        "delivery_window": "9:00 AM - 6:00 PM",
        "vehicle_type": shipment.vehicle_type or "Line-haul truck and delivery van",
        "vehicle_reference": shipment.vehicle_reference or "Simulated vehicle reference",
        "progress": round(stage * 100 / len(SIMULATED_JOURNEY)),
        "parcel_items": [
            {
                "name": item.product.name,
                "quantity": item.quantity,
                "weight": item.product.weight,
            }
            for item in order.items
        ],
    }


def smtp_configuration():
    host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    try:
        port = int(os.getenv("SMTP_PORT", "587").strip())
    except ValueError:
        raise HTTPException(status_code=500, detail="SMTP_PORT must be a valid port")
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()
    from_email = os.getenv("SMTP_FROM_EMAIL", "").strip()
    if not username:
        raise HTTPException(status_code=500, detail="SMTP_USERNAME is not configured")
    if not password:
        raise HTTPException(status_code=500, detail="SMTP_PASSWORD is not configured")
    if not from_email:
        raise HTTPException(status_code=500, detail="SMTP_FROM_EMAIL is not configured")
    return host, port, username, password, from_email


def send_otp_email(recipient: str, otp: str, purpose: str = "account verification"):
    host, port, username, password, from_email = smtp_configuration()
    subject = (
        "Your TechVolt password reset code"
        if purpose == "password reset"
        else "Your TechVolt verification code"
    )
    action = (
        "reset your TechVolt password"
        if purpose == "password reset"
        else "verify your TechVolt account or login"
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = from_email
    message["To"] = recipient
    message.set_content(
        f"Hello,\n\nYour TechVolt OTP is {otp}.\n\n"
        f"Use this code to {action}. It expires in 5 minutes.\n\n"
        "Do not share this OTP with anyone.\n\n"
        "TechVolt Security"
    )
    message.add_alternative(
        f"""<!doctype html>
<html><body style="margin:0;background:#f4f7fb;font-family:Segoe UI,Arial,sans-serif;color:#172033">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:32px 16px">
<table role="presentation" width="520" cellpadding="0" cellspacing="0" style="max-width:520px;background:#fff;border-radius:12px;padding:32px">
<tr><td><div style="font-size:22px;font-weight:800;color:#397bc1">TechVolt</div>
<h1 style="font-size:24px;margin-top:24px">Your security code</h1>
<p>Use this code to {action}. It expires in 5 minutes.</p>
<div style="margin:24px 0;padding:18px;border-radius:10px;background:#eef4fb;color:#245f9e;font-size:32px;font-weight:800;text-align:center;letter-spacing:8px">{otp}</div>
<p style="color:#667085;font-size:14px"><strong>Security warning:</strong> Do not share this OTP with anyone.</p>
</td></tr></table></td></tr></table></body></html>""",
        subtype="html",
    )
    try:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            if os.getenv("SMTP_TLS", "true").strip().lower() in {"1", "true", "yes"}:
                server.starttls()
                server.ehlo()
            server.login(username, password)
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        logger.exception("Gmail SMTP OTP delivery failed")
        raise HTTPException(status_code=502, detail="Email delivery failed") from exc


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(products)")
        }
        additions = {
            "category": "VARCHAR(100) NOT NULL DEFAULT 'General'",
            "discount_price": "NUMERIC(10,2)",
            "instructor": "VARCHAR(150) NOT NULL DEFAULT 'TechVolt'",
            "language": "VARCHAR(50) NOT NULL DEFAULT 'English'",
            "banner_url": "VARCHAR(255) NOT NULL DEFAULT '/static/images/course-placeholder.svg'",
            "sku": "VARCHAR(100)",
            "specifications": "TEXT NOT NULL DEFAULT ''",
            "weight": "NUMERIC(10,3)",
            "length": "NUMERIC(10,2)",
            "breadth": "NUMERIC(10,2)",
            "height": "NUMERIC(10,2)",
        }
        for name, definition in additions.items():
            if name not in columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE products ADD COLUMN {name} {definition}"
                )
        user_columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(users)")
        }
        if "password_hash" not in user_columns:
            connection.exec_driver_sql("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)")
        if "is_verified" not in user_columns:
            connection.exec_driver_sql("ALTER TABLE users ADD COLUMN is_verified INTEGER NOT NULL DEFAULT 1")
        shipment_columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(shipments)")
        }
        shipment_additions = {
            "origin_city": "VARCHAR(100) NOT NULL DEFAULT 'Ahmedabad'",
            "destination_city": "VARCHAR(100) NOT NULL DEFAULT ''",
            "destination_address": "TEXT NOT NULL DEFAULT ''",
            "pickup_at": "DATETIME",
            "estimated_delivery_at": "DATETIME",
            "vehicle_type": "VARCHAR(100) NOT NULL DEFAULT ''",
            "vehicle_reference": "VARCHAR(100) NOT NULL DEFAULT ''",
            "simulated_stage": "INTEGER NOT NULL DEFAULT 0",
        }
        for name, definition in shipment_additions.items():
            if name not in shipment_columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE shipments ADD COLUMN {name} {definition}"
                )
    db = SessionLocal()
    try:
        for course in COURSES:
            product = db.query(Product).filter(Product.slug == course["slug"]).first()
            if not product:
                db.add(Product(
                    name=course["name"], slug=course["slug"],
                    description=course["description"], price=Decimal(course["price"]),
                    stock=50, image_url=course["image_url"], level="New",
                    duration="In stock", module_count=0,
                    learning_outcomes="", prerequisites="", curriculum="",
                    projects="", product_type="physical", is_active=1,
                    category=course["category"], sku=course["sku"],
                    specifications=course["specifications"], weight=Decimal("0.500"),
                    length=Decimal("20"), breadth=Decimal("15"), height=Decimal("10"),
                ))

        username = os.getenv("ADMIN_USERNAME", "admin")
        password = os.getenv("ADMIN_PASSWORD", "admin123")
        if not db.query(Admin).filter(Admin.username == username).first():
            db.add(Admin(username=username, password_hash=hash_password(password)))
        db.commit()
    finally:
        db.close()


# Immediate initialization also supports direct TestClient usage.
startup()


def current_user(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Login required")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        request.session.clear()
        raise HTTPException(status_code=401, detail="Login required")
    return user


def safe_local_redirect(destination):
    if not isinstance(destination, str) or not destination.startswith("/"):
        return None
    if destination.startswith("//") or "\\" in destination or any(
        ord(character) < 32 for character in destination
    ):
        if request.session.get("store_preview"):
            raise HTTPException(status_code=403, detail="Payments are disabled in Admin Store Preview")
        return None
    parsed = urlsplit(destination)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith("/") or parsed.path.startswith("//"):
        return None
    return destination


def finish_customer_login(request: Request, user: User, db: Session):
    request.session["user_id"] = user.id
    request.session["user_email"] = user.email
    pending_action = request.session.pop("pending_action", None)
    post_login_action = request.session.pop("post_login_action", None)
    action = pending_action or post_login_action
    redirect = safe_local_redirect(
        request.session.pop("post_login_redirect", None)
    ) or "/account"
    if not isinstance(action, str):
        return redirect
    kind, separator, raw_product_id = action.partition(":")
    if not separator or kind not in {"buy", "cart"} or not raw_product_id.isdecimal():
        return redirect
    product = db.query(Product).filter(
        Product.id == int(raw_product_id),
        Product.product_type == "physical",
        Product.is_active == 1,
    ).first()
    if not product:
        return redirect
    if kind == "buy":
        request.session["buy_now"] = {"product_id": product.id, "quantity": 1}
        sync_cart_session(request, user.id, db)
        return "/checkout"
    cart_item = db.query(CartItem).filter_by(
        user_id=user.id, product_id=product.id,
    ).first()
    if not cart_item:
        db.add(CartItem(user_id=user.id, product_id=product.id, quantity=1))
        db.commit()
    sync_cart_session(request, user.id, db)
    return "/cart"


def require_admin(request: Request):
    if not request.session.get("admin_id"):
        if request.method == "GET" and (
            request.url.path == "/admin" or request.url.path.startswith("/admin/")
        ):
            raise HTTPException(
                status_code=303,
                detail="Admin login required",
                headers={"Location": "/admin/login"},
            )
        raise HTTPException(status_code=401, detail="Admin login required")


def session_cart(request: Request):
    return request.session.get("cart", {})


def sync_cart_session(request: Request, user_id: int, db: Session):
    cart_items = db.query(CartItem).filter(CartItem.user_id == user_id).all()
    request.session["cart"] = {
        str(item.product_id): item.quantity
        for item in cart_items
    }


def enroll_paid_digital_items(order: Order, user: User, db: Session):
    for item in order.items:
        if item.product.product_type != "digital":
            continue
        enrollment = db.query(Enrollment).filter(
            Enrollment.user_id == user.id,
            Enrollment.product_id == item.product.id,
        ).first()
        if not enrollment:
            db.add(Enrollment(
                user_id=user.id,
                product_id=item.product.id,
                status="Enrolled",
            ))


def complete_order_payment(order: Order, user: User, status: str, db: Session):
    order.payment.status = status
    order.status = "Paid"
    enroll_paid_digital_items(order, user, db)
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()


@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    products = db.query(Product).filter(
        Product.product_type == "physical", Product.is_active == 1
    ).all()
    return templates.TemplateResponse("store/index.html", {
        "request": request, "courses": products, "products": products,
        "cart_count": sum(session_cart(request).values()),
        "user": db.query(User).filter(User.id == request.session.get("user_id")).first()
        if request.session.get("user_id") else None,
    })


@app.get("/courses", response_class=HTMLResponse)
def courses(request: Request, db: Session = Depends(get_db)):
    items = db.query(Product).filter(Product.product_type == "physical", Product.is_active == 1).all()
    return templates.TemplateResponse("store/courses.html", {
        "request": request, "courses": items,
        "cart_count": sum(session_cart(request).values()),
    })


@app.get("/course/{slug}", response_class=HTMLResponse)
def course_detail(slug: str, request: Request, db: Session = Depends(get_db)):
    course = db.query(Product).filter(
        Product.slug == slug, Product.is_active == 1,
        Product.product_type == "physical",
    ).first()
    if not course:
        raise HTTPException(status_code=404, detail="Product not found")
    return templates.TemplateResponse("store/product.html", {
        "request": request, "course": course,
        "cart_count": sum(session_cart(request).values()),
    })


@app.get("/products", response_class=HTMLResponse)
def products_page(request: Request, db: Session = Depends(get_db)):
    return courses(request, db)


@app.get("/product/{slug}", response_class=HTMLResponse)
def product_detail(slug: str, request: Request, db: Session = Depends(get_db)):
    return course_detail(slug, request, db)


@app.get("/api/products")
def products_api(db: Session = Depends(get_db)):
    return [
        {
            "id": p.id, "title": p.name, "slug": p.slug, "description": p.description,
            "price": float(p.price), "level": p.level, "duration": p.duration,
            "module_count": p.module_count, "image_url": p.image_url,
            "product_type": p.product_type, "active": bool(p.is_active),
        }
        for p in db.query(Product).filter(
            Product.is_active == 1, Product.product_type == "physical"
        ).all()
    ]


@app.get("/api/courses")
def courses_api(db: Session = Depends(get_db)):
    return [
        {"id": p.id, "title": p.name, "slug": p.slug, "price": float(p.price),
         "level": p.level, "duration": p.duration, "module_count": p.module_count,
         "description": p.description, "image_url": p.image_url}
        for p in db.query(Product).filter(
            Product.product_type == "physical", Product.is_active == 1
        ).all()
    ]


@app.post("/api/auth/request-otp")
def request_otp(request: Request, email: str = Form(...), db: Session = Depends(get_db)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Account changes are disabled in Admin Store Preview")
    email = email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email address")
    latest = db.query(OtpCode).filter(OtpCode.email == email).order_by(OtpCode.created_at.desc()).first()
    now = datetime.utcnow()
    if latest and latest.resend_allowed_at > now:
        seconds = int((latest.resend_allowed_at - now).total_seconds())
        raise HTTPException(status_code=429, detail=f"Please wait {seconds} seconds before requesting another OTP")

    otp = f"{secrets.randbelow(900000) + 100000}"
    code_hash = hashlib.sha256(otp.encode()).hexdigest()
    otp_record = OtpCode(
        email=email, code_hash=code_hash,
        expires_at=now + timedelta(minutes=5),
        resend_allowed_at=now + timedelta(seconds=30),
    )
    db.add(otp_record)
    db.commit()

    mode = os.getenv("EMAIL_MODE", "smtp").strip().lower()
    sent = False
    if mode == "smtp":
        try:
            send_otp_email(email, otp)
            sent = True
        except HTTPException:
            db.delete(otp_record)
            db.commit()
            raise
    return {
        "message": "OTP generated",
        "development_otp": otp if mode == "development" else None,
        "email_sent": sent,
    }


@app.post("/api/auth/verify-otp")
def verify_otp(request: Request, email: str = Form(...), otp: str = Form(...),
               db: Session = Depends(get_db)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Account changes are disabled in Admin Store Preview")
    email = email.strip().lower()
    record = db.query(OtpCode).filter(OtpCode.email == email).order_by(OtpCode.created_at.desc()).first()
    if not record:
        raise HTTPException(status_code=400, detail="Request an OTP first")
    if record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="OTP has expired")
    if record.attempts >= 5:
        raise HTTPException(status_code=429, detail="Maximum OTP attempts exceeded")
    record.attempts += 1
    if not secrets.compare_digest(record.code_hash, hashlib.sha256(otp.encode()).hexdigest()):
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid OTP")

    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(status_code=400, detail="No account found. Please sign up first.")
    if hasattr(user, "is_verified"):
        user.is_verified = 1
    db.delete(record)
    db.commit()
    redirect = finish_customer_login(request, user, db)
    return {"message": "Logged in", "email": user.email, "redirect": redirect}


@app.post("/api/auth/pending-action")
def pending_action(request: Request, action: str = Form(...),
                   product_id: int = Form(0)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Account changes are disabled in Admin Store Preview")
    if action == "cart" and product_id > 0:
        request.session["pending_action"] = f"cart:{product_id}"
    elif action == "buy" and product_id > 0:
        request.session["pending_action"] = f"buy:{product_id}"
    else:
        raise HTTPException(status_code=400, detail="Invalid pending action")
    return {"message": "Action saved"}


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    destination = safe_local_redirect(request.query_params.get("next"))
    if destination:
        request.session["post_login_redirect"] = destination
    if request.session.get("user_id"):
        destination = safe_local_redirect(
            request.session.pop("post_login_redirect", None)
        ) or "/account"
        return RedirectResponse(destination, status_code=302)
    return templates.TemplateResponse("auth/login.html", {"request": request})


@app.post("/api/auth/signup")
def signup(request: Request, full_name: str = Form(...), email: str = Form(...),
           password: str = Form(...), db: Session = Depends(get_db)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Account changes are disabled in Admin Store Preview")
    email = email.strip().lower()
    full_name = full_name.strip()
    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Enter your full name")
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email address")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    existing = db.query(User).filter(User.email == email).first()
    if existing and getattr(existing, "is_verified", 1):
        raise HTTPException(status_code=400, detail="An account already exists for this email")
    if existing:
        user = existing
        user.full_name = full_name
        user.password_hash = hash_password(password)
    else:
        user = User(
            email=email, full_name=full_name,
            password_hash=hash_password(password), is_verified=0,
        )
        db.add(user)
        db.flush()
    request.session["signup_user_id"] = user.id
    db.commit()
    return {"message": "OTP verification required", "email": email}


@app.post("/api/auth/password-login")
def password_login(request: Request, email: str = Form(...), password: str = Form(...),
                   db: Session = Depends(get_db)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Account changes are disabled in Admin Store Preview")
    email = email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not user.password_hash or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not getattr(user, "is_verified", 1):
        raise HTTPException(status_code=403, detail="Verify your email before logging in")
    redirect = finish_customer_login(request, user, db)
    return {"message": "Logged in", "redirect": redirect}


@app.post("/api/auth/forgot-password")
def forgot_password(request: Request, email: str = Form(...), db: Session = Depends(get_db)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Account changes are disabled in Admin Store Preview")
    email = email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not user.password_hash:
        return {"message": "If the account is eligible, a reset OTP has been sent"}
    # OTP delivery reuses the existing request-otp rules and service.
    latest = db.query(OtpCode).filter(OtpCode.email == email).order_by(OtpCode.created_at.desc()).first()
    now = datetime.utcnow()
    if latest and latest.resend_allowed_at > now:
        seconds = int((latest.resend_allowed_at - now).total_seconds())
        raise HTTPException(status_code=429, detail=f"Please wait {seconds} seconds before retrying")
    otp = f"{secrets.randbelow(900000) + 100000}"
    db.add(OtpCode(
        email=email, code_hash=hashlib.sha256(otp.encode()).hexdigest(),
        expires_at=now + timedelta(minutes=5),
        resend_allowed_at=now + timedelta(seconds=30),
    ))
    db.commit()
    mode = os.getenv("EMAIL_MODE", "smtp").strip().lower()
    if mode == "smtp":
        try:
            send_otp_email(email, otp, "password reset")
        except HTTPException:
            db.query(OtpCode).filter(OtpCode.email == email).delete()
            db.commit()
            raise
    return {
        "message": "If the account is eligible, a reset OTP has been sent",
        "development_otp": otp if mode == "development" else None,
    }


@app.post("/api/auth/reset-password")
def reset_password(request: Request, email: str = Form(...), otp: str = Form(...),
                   new_password: str = Form(...),
                   confirm_password: str = Form(...),
                   db: Session = Depends(get_db)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Account changes are disabled in Admin Store Preview")
    email = email.strip().lower()
    record = db.query(OtpCode).filter(OtpCode.email == email).order_by(OtpCode.created_at.desc()).first()
    if not record:
        raise HTTPException(status_code=400, detail="Request a password reset first")
    if record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="OTP has expired")
    if record.attempts >= 5:
        raise HTTPException(status_code=429, detail="Maximum OTP attempts exceeded")
    record.attempts += 1
    if not secrets.compare_digest(record.code_hash, hashlib.sha256(otp.encode()).hexdigest()):
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid OTP")
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if new_password != confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match")
    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(status_code=400, detail="Account not found")
    user.password_hash = hash_password(new_password)
    db.delete(record)
    db.commit()
    return {"message": "Password updated"}


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=302)


@app.get("/account", response_class=HTMLResponse)
def account(request: Request, db: Session = Depends(get_db),
            user: User = Depends(current_user)):
    enrollments = db.query(Enrollment).filter(Enrollment.user_id == user.id).all()
    orders = db.query(Order).join(Customer).filter(Customer.email == user.email).order_by(Order.created_at.desc()).all()
    return templates.TemplateResponse("account/dashboard.html", {
        "request": request, "user": user, "enrollments": enrollments,
        "orders": orders, "cart_count": sum(session_cart(request).values()),
    })


@app.get("/account/courses", response_class=HTMLResponse)
def my_courses(request: Request, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    return RedirectResponse("/account/orders", status_code=302)


@app.get("/account/courses/{product_id}", response_class=HTMLResponse)
def learning_page(product_id: int, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    return RedirectResponse("/account/orders", status_code=302)


@app.post("/api/cart/add")
def add_cart(request: Request, product_id: int = Form(...), quantity: int = Form(1),
             db: Session = Depends(get_db), user: User = Depends(current_user)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Purchasing is disabled in Admin Store Preview")
    product = db.query(Product).filter(
        Product.id == product_id, Product.is_active == 1,
        Product.product_type == "physical",
    ).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if quantity < 1:
        raise HTTPException(status_code=400, detail="Quantity must be at least 1")
    if quantity > product.stock:
        raise HTTPException(status_code=400, detail="Requested quantity exceeds stock")

    cart_item = db.query(CartItem).filter(
        CartItem.user_id == user.id, CartItem.product_id == product.id
    ).first()
    if cart_item:
        cart_item.quantity += quantity
    else:
        db.add(CartItem(user_id=user.id, product_id=product.id, quantity=quantity))
    db.commit()

    sync_cart_session(request, user.id, db)
    cart_count = sum(request.session.get("cart", {}).values())
    return {"cart_count": cart_count, "message": "Added to cart"}


@app.get("/api/cart")
def cart_api(request: Request, checkout: bool = False, db: Session = Depends(get_db),
             user: User = Depends(current_user)):
    if checkout and request.session.get("buy_now"):
        buy_now = request.session["buy_now"]
        product = db.query(Product).filter(
            Product.id == buy_now.get("product_id"),
            Product.is_active == 1,
            Product.product_type == "physical",
        ).first()
        items = []
        if product:
            items = [SimpleNamespace(
                product=product,
                product_id=product.id,
                quantity=max(1, int(buy_now.get("quantity", 1))),
            )]
    else:
        items = db.query(CartItem).join(Product).filter(
            CartItem.user_id == user.id,
            Product.is_active == 1,
            Product.product_type == "physical",
        ).all()
    response_items = []
    subtotal = Decimal("0")
    for item in items:
        line = Decimal(str(item.product.price)) * item.quantity
        subtotal += line
        response_items.append({
            "product_id": item.product.id, "name": item.product.name,
            "image_url": item.product.image_url, "price": float(item.product.price),
            "quantity": item.quantity, "line_total": float(line),
            "stock": item.product.stock, "product_type": item.product.product_type,
        })
    return {"items": response_items, "subtotal": float(subtotal),
            "total": float(subtotal), "item_count": sum(item.quantity for item in items)}


@app.post("/api/cart/update")
def update_cart(request: Request, product_id: int = Form(...), quantity: int = Form(...),
                db: Session = Depends(get_db), user: User = Depends(current_user)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Cart changes are disabled in Admin Store Preview")
    item = db.query(CartItem).filter(
        CartItem.user_id == user.id, CartItem.product_id == product_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Cart item not found")
    if quantity <= 0:
        db.delete(item)
    elif item.product.product_type != "physical" or not item.product.is_active:
        db.delete(item)
        db.commit()
        raise HTTPException(status_code=404, detail="Product is unavailable")
    elif quantity > item.product.stock:
        raise HTTPException(status_code=400, detail="Quantity exceeds available stock")
    else:
        item.quantity = quantity
    db.commit()
    sync_cart_session(request, user.id, db)
    return {"message": "Cart updated", "cart_count": sum(request.session["cart"].values())}


@app.post("/api/cart/remove")
def remove_cart(request: Request, product_id: int = Form(...), db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Cart changes are disabled in Admin Store Preview")
    item = db.query(CartItem).filter(
        CartItem.user_id == user.id, CartItem.product_id == product_id
    ).first()
    if item:
        db.delete(item)
        db.commit()
    sync_cart_session(request, user.id, db)
    return {"message": "Item removed", "cart_count": sum(request.session["cart"].values())}


@app.get("/cart", response_class=HTMLResponse)
def cart_page(request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == request.session.get("user_id")).first()
    if not user:
        request.session["post_login_redirect"] = "/cart"
        return RedirectResponse("/login?next=%2Fcart", status_code=302)
    return templates.TemplateResponse("store/cart.html", {
        "request": request, "user": user, "cart_count": sum(session_cart(request).values()),
    })


@app.get("/checkout", response_class=HTMLResponse)
def checkout_page(request: Request, db: Session = Depends(get_db)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Checkout is disabled in Admin Store Preview")
    user = db.query(User).filter(User.id == request.session.get("user_id")).first()
    if not user:
        request.session["post_login_redirect"] = "/checkout"
        return RedirectResponse("/login?next=%2Fcheckout", status_code=302)
    buy_now = request.session.get("buy_now")
    if buy_now:
        product = db.query(Product).filter(
            Product.id == buy_now.get("product_id"),
            Product.is_active == 1,
            Product.product_type == "physical",
        ).first()
        count = 1 if product and product.stock >= 1 else 0
    else:
        count = db.query(CartItem).join(Product).filter(
        CartItem.user_id == user.id,
        Product.is_active == 1,
        Product.product_type == "physical",
        ).count()
    if not count:
        return RedirectResponse("/cart", status_code=302)
    return templates.TemplateResponse("store/checkout.html", {
        "request": request, "user": user, "cart_count": sum(session_cart(request).values()),
        "razorpay_available": bool(
            os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_test_")
            and os.getenv("RAZORPAY_KEY_SECRET")
        ),
    })


@app.get("/buy/{product_id}")
def buy_now(product_id: int, request: Request, db: Session = Depends(get_db)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Purchasing is disabled in Admin Store Preview")
    if not request.session.get("user_id"):
        request.session["post_login_action"] = f"buy:{product_id}"
        return RedirectResponse("/login", status_code=302)
    user = db.query(User).filter(User.id == request.session["user_id"]).first()
    product = db.query(Product).filter(
        Product.id == product_id, Product.is_active == 1,
        Product.product_type == "physical",
    ).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if product.stock < 1:
        raise HTTPException(status_code=400, detail="Product is out of stock")
    request.session["buy_now"] = {"product_id": product.id, "quantity": 1}
    request.session.pop("pending_action", None)
    request.session.pop("post_login_action", None)
    sync_cart_session(request, user.id, db)
    return RedirectResponse("/checkout", status_code=302)


@app.post("/api/checkout")
def checkout(request: Request, full_name: str = Form(...),
             email: str = Form(...), phone: str = Form(...),
             address: str = Form(""), city: str = Form(""),
             state: str = Form(""), postal_code: str = Form(""),
             payment_method: str = Form("razorpay_test"),
             db: Session = Depends(get_db), user: User = Depends(current_user)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Checkout is disabled in Admin Store Preview")
    payment_method = "razorpay_test"
    full_name = full_name.strip()
    phone = phone.strip()
    postal_code = postal_code.strip()
    address = address.strip()
    city = city.strip()
    state = state.strip()
    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Enter a valid full name")
    if not phone.isdigit() or len(phone) not in {10, 12}:
        raise HTTPException(status_code=400, detail="Enter a valid Indian phone number")
    if not postal_code.isdigit() or len(postal_code) != 6:
        raise HTTPException(status_code=400, detail="Enter a valid 6-digit Indian pincode")
    if len(address) < 5 or len(city) < 2 or len(state) < 2:
        raise HTTPException(status_code=400, detail="Complete the shipping address")

    key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
    secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    if payment_method == "razorpay_test":
        if not key_id or not secret or not key_id.startswith("rzp_test_"):
            raise HTTPException(
                status_code=503,
                detail="Razorpay Test Mode requires a test key ID and secret in .env.",
            )

    buy_now = request.session.get("buy_now")
    if buy_now:
        product_id = buy_now.get("product_id")
        product = db.query(Product).filter(
            Product.id == product_id,
            Product.is_active == 1,
            Product.product_type == "physical",
        ).first()
        if not product:
            request.session.pop("buy_now", None)
            raise HTTPException(status_code=400, detail="Selected product is unavailable")
        if product.stock < 1:
            raise HTTPException(status_code=400, detail=f"Not enough stock for {product.name}")
        items = [SimpleNamespace(product=product, quantity=buy_now.get("quantity", 1))]
        stale_cart_items = []
    else:
        all_cart_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
        items = [
            item for item in all_cart_items
            if item.product and item.product.product_type == "physical" and item.product.is_active
        ]
        stale_cart_items = [item for item in all_cart_items if item not in items]
    if stale_cart_items:
        for item in stale_cart_items:
            db.delete(item)
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="Unavailable products were removed from your cart. Review your cart and try again.",
        )
    if not items:
        raise HTTPException(status_code=400, detail="Cart is empty")
    subtotal = Decimal("0")
    for item in items:
        if item.quantity > item.product.stock:
            raise HTTPException(status_code=400, detail=f"Not enough stock for {item.product.name}")
        subtotal += Decimal(str(item.product.price)) * item.quantity
    subtotal = subtotal.quantize(Decimal("0.01"))
    try:
        max_order_amount = Decimal(os.getenv("RAZORPAY_MAX_ORDER_AMOUNT", "500000"))
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail="RAZORPAY_MAX_ORDER_AMOUNT must be a valid amount"
        ) from exc
    if subtotal < Decimal("1.00"):
        raise HTTPException(status_code=400, detail="Razorpay orders must be at least Rs. 1.00")
    if subtotal > max_order_amount:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Order total Rs. {subtotal:,.2f} exceeds the configured Razorpay "
                f"per-transaction limit of Rs. {max_order_amount:,.2f}. No order was placed."
            ),
        )
    if email.strip().lower() != user.email.lower():
        raise HTTPException(status_code=400, detail="Checkout email must match your signed-in account")

    customer = Customer(
        full_name=full_name, email=email, phone=phone,
        address=address or "Digital order", city=city or "Not required",
        state=state or "Not required", postal_code=postal_code or "000000",
    )
    db.add(customer)
    db.flush()
    order_number = f"TV-{uuid.uuid4().hex[:10].upper()}"
    order = Order(order_number=order_number, customer_id=customer.id,
                  status="Payment Pending", total_amount=subtotal)
    db.add(order)
    db.flush()
    for item in items:
        db.add(OrderItem(order_id=order.id, product_id=item.product.id,
                         quantity=item.quantity, unit_price=item.product.price))
    payment = Payment(
        order_id=order.id,
        provider=payment_method,
        status="Pending",
        amount=subtotal,
        currency="INR",
    )
    db.add(payment)
    if payment_method == "razorpay_test":
        try:
            import razorpay
            client = razorpay.Client(auth=(key_id, secret))
            gateway_order = client.order.create({
                "amount": int(subtotal * 100),
                "currency": "INR",
                "receipt": order_number,
            })
            payment.gateway_order_id = gateway_order["id"]
            db.add(PaymentAttempt(
                order_id=order.id, gateway_order_id=gateway_order["id"],
                status="Pending", amount=subtotal, provider="razorpay_test",
            ))
            db.commit()
            return {
                "order_id": order.id, "order_number": order.order_number,
                "payment_mode": "razorpay",
                "payment": {
                    "gateway_order_id": gateway_order["id"],
                    "amount": float(subtotal),
                    "currency": "INR",
                    "key_id": key_id,
                },
            }
        except Exception as exc:
            db.rollback()
            if "amount exceeds maximum amount allowed" in str(exc).casefold():
                logger.warning(
                    "Razorpay rejected order amount above the account limit; total=%s",
                    subtotal,
                )
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "This order exceeds the Razorpay account's current "
                        "per-transaction limit. No order was placed. Check the "
                        "merchant limit or configure RAZORPAY_MAX_ORDER_AMOUNT."
                    ),
                ) from None
            logger.error("Razorpay Test order creation failed (%s)", type(exc).__name__)
            raise HTTPException(
                status_code=502,
                detail="Razorpay could not create the payment order. No order was placed; please try again.",
            ) from None

    db.commit()
    db.refresh(order)
    return {
        "order_id": order.id, "order_number": order.order_number,
        "payment_mode": "configuration_required",
        "payment": None,
    }


@app.post("/api/payments/{order_id}/event")
def payment_event(request: Request, order_id: int, event: str = Form(...),
                  db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Payments are disabled in Admin Store Preview")
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order or order.customer.email.lower() != user.email.lower():
        raise HTTPException(status_code=404, detail="Order not found")
    if not order.payment or order.payment.provider != "razorpay_test":
        raise HTTPException(status_code=400, detail="Order is not a Razorpay Test payment")
    if order.payment.status in {"Verified", "Paid"}:
        return {"status": order.payment.status}
    attempt = db.query(PaymentAttempt).filter(
        PaymentAttempt.order_id == order.id,
        PaymentAttempt.gateway_order_id == order.payment.gateway_order_id,
    ).order_by(PaymentAttempt.created_at.desc()).first()
    if event == "failed":
        order.payment.status = "Failed"
        if attempt:
            attempt.status = "Failed"
    elif event == "cancelled":
        if order.payment.status == "Pending":
            order.payment.status = "Failed"
        if attempt:
            attempt.status = "Cancelled"
    else:
        raise HTTPException(status_code=400, detail="Invalid payment event")
    db.commit()
    return {"status": order.payment.status}


@app.post("/api/payments/{order_id}/verify")
def verify_razorpay_payment(
    order_id: int,
    request: Request,
    razorpay_order_id: str = Form(...),
    razorpay_payment_id: str = Form(...),
    razorpay_signature: str = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order or order.customer.email != user.email:
        raise HTTPException(status_code=404, detail="Order not found")
    if not order.payment or order.payment.status in {"Verified", "Paid"}:
        if order.payment and order.payment.status in {"Verified", "Paid"}:
            return {"status": order.payment.status, "order_number": order.order_number}
        raise HTTPException(status_code=400, detail="Payment is not eligible")
    if order.payment.provider != "razorpay_test":
        raise HTTPException(status_code=400, detail="Order is not a Razorpay Test payment")
    if razorpay_order_id != order.payment.gateway_order_id:
        raise HTTPException(status_code=400, detail="Razorpay order does not match")
    expected_paise = int(Decimal(str(order.payment.amount)) * 100)
    secret = os.getenv("RAZORPAY_KEY_SECRET", "")
    if not secret:
        raise HTTPException(status_code=500, detail="Razorpay secret is not configured")
    message = f"{razorpay_order_id}|{razorpay_payment_id}"
    expected_signature = hmac.new(
        secret.encode(), message.encode(), hashlib.sha256
    ).hexdigest()
    if not secrets.compare_digest(expected_signature, razorpay_signature):
        order.payment.status = "Failed"
        attempt = db.query(PaymentAttempt).filter(
            PaymentAttempt.gateway_order_id == razorpay_order_id
        ).order_by(PaymentAttempt.created_at.desc()).first()
        if attempt:
            attempt.status = "Failed"
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid payment signature")

    order.payment.status = "Verified"
    order.payment.payment_id = razorpay_payment_id
    order.status = "Pending Approval"
    attempt = db.query(PaymentAttempt).filter(
        PaymentAttempt.gateway_order_id == razorpay_order_id
    ).order_by(PaymentAttempt.created_at.desc()).first()
    if attempt:
        attempt.payment_id = razorpay_payment_id
        attempt.status = "Verified"
    else:
        db.add(PaymentAttempt(
            order_id=order.id, gateway_order_id=razorpay_order_id,
            payment_id=razorpay_payment_id, status="Verified",
            amount=order.payment.amount, provider="razorpay_test",
        ))
    for item in order.items:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        if not product or not product.is_active or product.stock < item.quantity:
            db.rollback()
            raise HTTPException(status_code=409, detail="Stock changed before payment verification")
        product.stock -= item.quantity
    enroll_paid_digital_items(order, user, db)
    buy_now = request.session.pop("buy_now", None)
    if not buy_now:
        db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    sync_cart_session(request, user.id, db)
    db.commit()
    return {"status": "Verified", "order_number": order.order_number}


@app.post("/api/payments/{order_id}/retry")
def retry_payment(order_id: int, request: Request, payment_method: str = Form(None),
                  db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    if request.session.get("store_preview"):
        raise HTTPException(status_code=403, detail="Payments are disabled in Admin Store Preview")
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order or order.customer.email != user.email:
        raise HTTPException(status_code=404, detail="Order not found")
    if not order.payment or order.payment.status in {"Paid", "Verified", "Demo Completed"}:
        raise HTTPException(status_code=400, detail="This order does not require retry")
    payment_method = "razorpay_test"
    if payment_method == "razorpay_test":
        key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
        secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
        if not key_id.startswith("rzp_test_") or not secret:
            raise HTTPException(status_code=503, detail="Razorpay Test credentials are not configured")
        try:
            import razorpay
            client = razorpay.Client(auth=(key_id, secret))
            gateway_order = client.order.create({
                "amount": int(order.payment.amount * 100),
                "currency": order.payment.currency,
                "receipt": order.order_number,
            })
        except Exception as exc:
            logger.exception("Razorpay Test retry order creation failed")
            raise HTTPException(status_code=502, detail="Could not create Razorpay retry order") from exc
        order.payment.provider = "razorpay_test"
        order.payment.gateway_order_id = gateway_order["id"]
        order.payment.status = "Pending"
        order.status = "Payment Pending"
        db.add(PaymentAttempt(
            order_id=order.id,
            gateway_order_id=gateway_order["id"],
            status="Pending",
            amount=order.payment.amount,
            provider="razorpay_test",
        ))
        db.commit()
        return {
            "order_id": order.id,
            "order_number": order.order_number,
            "payment_mode": "razorpay",
            "payment": {
                "gateway_order_id": gateway_order["id"],
                "amount": float(order.payment.amount),
                "currency": order.payment.currency,
                "key_id": key_id,
            },
        }



@app.get("/confirmation/{order_number}", response_class=HTMLResponse)
def confirmation(order_number: str, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    order = db.query(Order).filter(
        Order.order_number == order_number, Order.customer_id == user.id
    ).first()
    if not order:
        order = db.query(Order).join(Customer).filter(
            Order.order_number == order_number, Customer.email == user.email
        ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return templates.TemplateResponse("store/confirmation.html", {
        "request": request, "order": order, "user": user,
        "cart_count": 0,
    })


@app.get("/account/orders", response_class=HTMLResponse)
def my_orders(request: Request, db: Session = Depends(get_db),
              user: User = Depends(current_user)):
    orders = db.query(Order).join(Customer).filter(Customer.email == user.email).order_by(Order.created_at.desc()).all()
    return templates.TemplateResponse("account/orders.html", {
        "request": request, "user": user, "orders": orders,
        "shipment_details": {
            order.id: shipment_tracking_details(order.shipment)
            for order in orders if order.shipment
        },
        "cart_count": sum(session_cart(request).values()),
        "razorpay_available": bool(
            os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_test_")
            and os.getenv("RAZORPAY_KEY_SECRET")
        ),
    })


@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    if request.session.get("admin_id"):
        return RedirectResponse("/admin", status_code=302)
    return templates.TemplateResponse("admin/login.html", {"request": request})


@app.post("/admin/login")
def admin_login(request: Request, username: str = Form(...), password: str = Form(...),
                db: Session = Depends(get_db)):
    admin = db.query(Admin).filter(Admin.username == username).first()
    if not admin or not verify_password(password, admin.password_hash):
        return templates.TemplateResponse("admin/login.html", {
            "request": request, "error": "Invalid username or password",
        }, status_code=401)
    request.session["admin_id"] = admin.id
    request.session["admin_username"] = admin.username
    return RedirectResponse("/admin", status_code=302)


@app.post("/admin/logout")
def admin_logout(request: Request):
    request.session.pop("admin_id", None)
    request.session.pop("admin_username", None)
    request.session.pop("store_preview", None)
    return RedirectResponse("/admin/login", status_code=302)


@app.get("/store-preview")
def store_preview(request: Request):
    if not request.session.get("admin_id"):
        raise HTTPException(status_code=401, detail="Admin login required")
    request.session["store_preview"] = True
    return RedirectResponse("/", status_code=302)


@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, db: Session = Depends(get_db),
                    _: None = Depends(require_admin)):
    request.session.pop("store_preview", None)
    orders = db.query(Order).order_by(Order.created_at.desc()).all()
    customers = db.query(User).filter(User.is_verified == 1).count()
    products = db.query(Product).filter(Product.is_active == 1).count()
    revenue = sum(
        float(o.total_amount) for o in orders
        if o.payment and o.payment.status in {"Paid", "Verified"}
    )
    pending = len([o for o in orders if o.status in ("Pending", "Payment Pending", "Pending Approval")])
    approved = len([o for o in orders if o.status in ("Approved", "Processing", "Shipment Created")])
    rejected = len([o for o in orders if o.status == "Rejected"])
    shipped = len([o for o in orders if o.status in ("Shipped", "In Transit", "Out for Delivery")])
    delivered = len([o for o in orders if o.status == "Delivered"])
    return templates.TemplateResponse("admin/dashboard.html", {
        "request": request, "orders": orders,
        "admin_username": request.session.get("admin_username"),
        "total_orders": len(orders), "total_customers": customers,
        "total_courses": products, "total_products": products, "revenue": revenue,
        "pending_orders": pending, "approved_orders": approved,
        "rejected_orders": rejected, "shipped_orders": shipped,
        "delivered_orders": delivered,
    })


@app.get("/admin/orders", response_class=HTMLResponse)
def admin_orders_page(request: Request, db: Session = Depends(get_db),
                      _: None = Depends(require_admin)):
    orders = db.query(Order).order_by(Order.created_at.desc()).all()
    return templates.TemplateResponse("admin/orders.html", {
        "request": request,
        "orders": orders,
        "admin_username": request.session.get("admin_username"),
    })


@app.get("/admin/orders/{order_id}", response_class=HTMLResponse)
def admin_order_detail(order_id: int, request: Request, db: Session = Depends(get_db),
                       _: None = Depends(require_admin)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return templates.TemplateResponse("admin/order_detail.html", {
        "request": request, "order": order,
        "shipment_details": shipment_tracking_details(order.shipment) if order.shipment else None,
        "admin_username": request.session.get("admin_username"),
    })


@app.post("/api/admin/orders/{order_id}/approve")
def approve_order(order_id: int, db: Session = Depends(get_db),
                  _: None = Depends(require_admin)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if not order.payment or order.payment.status not in {"Paid", "Verified"}:
        raise HTTPException(status_code=400, detail="Payment must be paid before approval")
    if order.status == "Rejected":
        raise HTTPException(status_code=400, detail="Rejected orders cannot be approved")
    if order.shipment:
        return {
            "status": order.status,
            "shipment_id": order.shipment.shipment_id,
            "awb_number": order.shipment.awb_number,
        }

    order.status = "Approved"
    db.commit()
    return {"status": "Approved"}


@app.post("/api/admin/orders/{order_id}/shipment")
def generate_shipment(order_id: int, db: Session = Depends(get_db),
                      _: None = Depends(require_admin)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if not order.payment or order.payment.status not in {"Paid", "Verified"}:
        raise HTTPException(status_code=400, detail="Payment must be verified before shipment")
    if order.status not in {"Approved", "Processing"}:
        raise HTTPException(status_code=400, detail="Approve or process the order before generating shipment")
    if order.shipment:
        return {
            "status": "existing",
            "id": order.shipment.id,
            "shipment_id": order.shipment.shipment_id,
            "awb_number": order.shipment.awb_number,
            "courier": order.shipment.courier_name,
        }
    if os.getenv("COURIER_MODE", "mock").strip().lower() == "shiprocket":
        try:
            shipment = create_shiprocket_shipment(order, db)
        except Exception as exc:
            logger.exception("Shipment creation failed")
            raise HTTPException(status_code=502, detail="Courier shipment creation failed") from exc
    else:
        shipment = create_mock_shipment(order, db)
    return {
        "status": "created",
        "id": shipment.id,
        "shipment_id": shipment.shipment_id,
        "awb_number": shipment.awb_number,
        "courier": shipment.courier_name,
    }


@app.post("/api/admin/shipments/{shipment_id}/advance")
def advance_mock_shipment(shipment_id: int, db: Session = Depends(get_db),
                           _: None = Depends(require_admin)):
    shipment = db.query(Shipment).filter(Shipment.id == shipment_id).first()
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")
    order = shipment.order
    if not order.payment or order.payment.status not in {"Paid", "Verified"}:
        raise HTTPException(status_code=400, detail="Verified payment is required to advance tracking")
    if order.status in {"Rejected", "Cancelled", "Delivered"}:
        raise HTTPException(status_code=400, detail="This order is not eligible for tracking updates")
    if shipment.provider != "mock":
        raise HTTPException(status_code=400, detail="Only Mock Courier tracking can be advanced here")
    stage = max(0, shipment.simulated_stage or 0)
    if stage >= len(SIMULATED_JOURNEY):
        raise HTTPException(status_code=400, detail="The simulated delivery journey is complete")
    checkpoint, description = SIMULATED_JOURNEY[stage]
    order_status = {
        "Pickup Scheduled": "Shipment Created",
        "Picked up from seller": "Shipped",
        "Departed origin facility": "Shipped",
        "Reached sorting hub": "In Transit",
        "Departed sorting hub": "In Transit",
        "Reached destination city": "In Transit",
        "Out for Delivery": "Out for Delivery",
        "Delivered": "Delivered",
    }[checkpoint]
    shipment.tracking_status = checkpoint
    shipment.simulated_stage = stage + 1
    order.status = order_status
    add_tracking_event(
        shipment, checkpoint, f"{description} Simulated Mock Courier update.", db
    )
    db.commit()
    return {
        "shipment_status": shipment.tracking_status,
        "order_status": order.status,
        "progress": shipment_tracking_details(shipment)["progress"],
    }


@app.post("/api/admin/orders/{order_id}/reject")
def reject_order(order_id: int, reason: str = "Rejected by administrator",
                 db: Session = Depends(get_db), _: None = Depends(require_admin)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.shipment:
        raise HTTPException(status_code=400, detail="An order with a shipment cannot be rejected")
    order.status = "Rejected"
    order.rejection_reason = reason
    db.commit()
    return {"status": "Rejected"}


@app.post("/api/admin/orders/{order_id}/status")
def update_order_status(order_id: int, status_value: str,
                        db: Session = Depends(get_db), _: None = Depends(require_admin)):
    allowed = {
        "Pending", "Approved", "Processing", "Rejected", "Shipment Created",
        "Shipped", "In Transit", "Out for Delivery", "Delivered", "Cancelled",
    }
    if status_value not in allowed:
        raise HTTPException(status_code=400, detail="Invalid order status")
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    shipment_statuses = {
        "Shipment Created", "Shipped", "In Transit", "Out for Delivery", "Delivered",
    }
    if order.status in {"Rejected", "Cancelled", "Delivered"}:
        raise HTTPException(status_code=400, detail="This order is closed")
    if status_value in {"Approved", "Processing"} and (
        not order.payment or order.payment.status not in {"Paid", "Verified"}
    ):
        raise HTTPException(status_code=400, detail="Payment must be verified before processing")
    if status_value == "Rejected":
        if order.shipment:
            raise HTTPException(status_code=400, detail="An order with a shipment cannot be rejected")
        order.status = "Rejected"
        order.rejection_reason = "Rejected by administrator"
        db.commit()
        return {"status": order.status}
    if status_value in shipment_statuses:
        if not order.shipment:
            raise HTTPException(status_code=400, detail="Generate a shipment before updating shipment status")
        if not order.payment or order.payment.status not in {"Paid", "Verified"}:
            raise HTTPException(status_code=400, detail="Payment must be verified before shipment updates")
        current = order.status
        allowed_next = {
            "Shipment Created": {"Shipped", "In Transit", "Out for Delivery", "Delivered"},
            "Shipped": {"In Transit", "Out for Delivery", "Delivered"},
            "In Transit": {"Out for Delivery", "Delivered"},
            "Out for Delivery": {"Delivered"},
            "Delivered": set(),
        }
        if status_value != current and status_value not in allowed_next.get(current, set()):
            raise HTTPException(
                status_code=400,
                detail=f"Cannot move shipment from {current} to {status_value}",
            )
    elif order.shipment and status_value not in {"Cancelled"}:
        raise HTTPException(
            status_code=400,
            detail="Use shipment statuses after a shipment has been created",
        )
    elif status_value == "Approved" and order.status not in {
        "Pending Approval", "Paid", "Approved",
    }:
        raise HTTPException(status_code=400, detail="Only paid pending orders can be approved")
    elif status_value == "Processing" and order.status not in {
        "Approved", "Processing",
    }:
        raise HTTPException(status_code=400, detail="Approve the order before processing")
    elif status_value == "Pending" and order.payment and order.payment.status in {"Paid", "Verified"}:
        raise HTTPException(status_code=400, detail="Paid orders cannot return to pending")
    elif status_value == "Cancelled" and order.shipment:
        raise HTTPException(status_code=400, detail="An order with a shipment cannot be cancelled")
    order.status = status_value
    if order.shipment:
        order.shipment.tracking_status = status_value
        stage_for_status = {
            "Shipment Created": 1,
            "Shipped": 3,
            "In Transit": 6,
            "Out for Delivery": 7,
            "Delivered": len(SIMULATED_JOURNEY),
        }
        if status_value in shipment_statuses:
            order.shipment.simulated_stage = max(
                order.shipment.simulated_stage or 0,
                stage_for_status[status_value],
            )
            if status_value != current:
                add_tracking_event(
                    order.shipment,
                    status_value,
                    f"Shipment status updated by Admin in the simulated Mock Courier tracking flow.",
                    db,
                )
    db.commit()
    return {"status": status_value}


@app.get("/api/admin/orders")
def admin_orders(search: str = "", status_filter: str = "", payment_filter: str = "",
                 method_filter: str = "",
                 db: Session = Depends(get_db), _: None = Depends(require_admin)):
    query = db.query(Order)
    if payment_filter or method_filter:
        query = query.outerjoin(Order.payment)
    if status_filter:
        query = query.filter(Order.status == status_filter)
    if payment_filter:
        if payment_filter == "Pending":
            query = query.filter(or_(
                Payment.status == payment_filter,
                Payment.id.is_(None),
            ))
        else:
            query = query.filter(Payment.status == payment_filter)
    if method_filter:
        if method_filter == "unknown":
            query = query.filter(Payment.id.is_(None))
        else:
            query = query.filter(Payment.provider == method_filter)
    if search:
        search_filters = [
            Order.order_number.ilike(f"%{search}%"),
            Customer.full_name.ilike(f"%{search}%"),
            Customer.email.ilike(f"%{search}%"),
        ]
        if search.isdecimal():
            search_filters.append(Order.id == int(search))
        query = query.join(Customer).filter(or_(*search_filters))
    return [
        {"id": o.id, "order_number": o.order_number, "status": o.status,
         "total": float(o.total_amount),
         "customer": o.customer.full_name,
         "payment_status": o.payment.status if o.payment else "Pending",
         "payment_method": o.payment.provider if o.payment else "unknown",
         "item_count": sum(item.quantity for item in o.items),
         "date": o.created_at.isoformat()}
        for o in query.order_by(Order.created_at.desc()).all()
    ]


@app.get("/admin/courses", response_class=HTMLResponse)
def admin_courses(request: Request, db: Session = Depends(get_db),
                  _: None = Depends(require_admin)):
    products = db.query(Product).filter(
        Product.product_type == "physical"
    ).order_by(Product.id).all()
    return templates.TemplateResponse("admin/courses.html", {
        "request": request, "products": products,
        "admin_username": request.session.get("admin_username"),
    })


@app.post("/api/admin/courses")
def admin_create_course(name: str = Form(...), slug: str = Form(...),
                        description: str = Form(...), price: Decimal = Form(...),
                        level: str = Form("Beginner"), duration: str = Form("10 weeks"),
                        product_type: str = Form("physical"), stock: int = Form(999),
                        category: str = Form("General"),
                        instructor: str = Form("TechVolt"),
                        language: str = Form("English"),
                        sku: str = Form(""), specifications: str = Form(""),
                        weight: Decimal = Form(None), length: Decimal = Form(None),
                        breadth: Decimal = Form(None), height: Decimal = Form(None),
                        thumbnail: UploadFile = File(None),
                        db: Session = Depends(get_db), _: None = Depends(require_admin)):
    if product_type != "physical":
        raise HTTPException(status_code=400, detail="Only physical products can be created")
    if db.query(Product).filter(Product.slug == slug).first():
        raise HTTPException(status_code=400, detail="Slug already exists")
    product = Product(
        name=name, slug=slug, description=description, price=price, stock=stock,
        image_url="/static/images/product.svg", level=level,
        duration=duration, module_count=10, learning_outcomes="",
        prerequisites="", curriculum="", projects="", product_type=product_type,
        is_active=1,
        category=category, instructor=instructor, language=language,
        sku=sku or None, specifications=specifications,
        weight=weight, length=length, breadth=breadth, height=height,
    )
    thumbnail_url = save_course_upload(thumbnail)
    if thumbnail_url:
        product.image_url = thumbnail_url
    db.add(product)
    db.commit()
    return {"id": product.id, "name": product.name}


@app.post("/api/admin/courses/{product_id}/edit")
def admin_edit_course(product_id: int, name: str = Form(...),
                      description: str = Form(...), price: Decimal = Form(...),
                      level: str = Form(...), duration: str = Form(...),
                      stock: int = Form(...), db: Session = Depends(get_db),
                      _: None = Depends(require_admin)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    product.name = name
    product.description = description
    product.price = price
    product.level = level
    product.duration = duration
    product.stock = stock
    db.commit()
    return {"message": "Updated"}


@app.post("/api/admin/courses/{product_id}/toggle")
def admin_toggle_course(product_id: int, db: Session = Depends(get_db),
                        _: None = Depends(require_admin)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    product.is_active = 0 if product.is_active else 1
    db.commit()
    return {"active": bool(product.is_active)}


def save_course_upload(upload: UploadFile):
    if not upload or not upload.filename:
        return None
    allowed = {
        ".jpg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
        ".jpeg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
        ".png": ("image/png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
        ".webp": ("image/webp", lambda data: (
            len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        )),
    }
    extension = os.path.splitext(upload.filename.lower())[1]
    if extension not in allowed:
        raise HTTPException(status_code=400, detail="Only JPG, PNG, and WebP images are allowed")
    content = upload.file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image exceeds 5 MB")
    content_type, validate_signature = allowed[extension]
    if not content or not validate_signature(content):
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid image")
    if upload.content_type not in {None, "application/octet-stream", content_type}:
        raise HTTPException(status_code=400, detail="Image content type does not match its format")
    upload.file.seek(0)
    upload_directory = Path(__file__).resolve().parent / "static" / "uploads"
    upload_directory.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{extension}"
    path = upload_directory / filename
    with open(path, "wb") as target:
        target.write(content)
    return f"/static/uploads/{filename}"


@app.post("/api/admin/courses/{product_id}/delete")
def admin_delete_course(product_id: int, db: Session = Depends(get_db),
                        _: None = Depends(require_admin)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Course not found")
    purchased = db.query(OrderItem).filter(OrderItem.product_id == product_id).first()
    if purchased:
        product.is_active = 0
        db.commit()
        return {"message": "Course has purchases and was safely deactivated"}
    db.delete(product)
    db.commit()
    return {"message": "Course deleted"}


@app.post("/api/admin/courses/{product_id}/update")
def admin_update_course(
    product_id: int,
    name: str = Form(...),
    description: str = Form(...),
    category: str = Form("General"),
    price: Decimal = Form(...),
    discount_price: str = Form(""),
    instructor: str = Form("TechVolt"),
    duration: str = Form("10 weeks"),
    level: str = Form("Beginner"),
    language: str = Form("English"),
    learning_outcomes: str = Form(""),
    prerequisites: str = Form(""),
    projects: str = Form(""),
    curriculum: str = Form(""),
    stock: int = Form(None),
    sku: str = Form(""),
    specifications: str = Form(""),
    weight: Decimal = Form(None),
    length: Decimal = Form(None),
    breadth: Decimal = Form(None),
    height: Decimal = Form(None),
    is_active: str = Form("1"),
    thumbnail: UploadFile = File(None),
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Course not found")
    product.name = name
    product.description = description
    product.category = category
    product.price = price
    try:
        product.discount_price = (
            Decimal(discount_price) if discount_price.strip() else None
        )
    except InvalidOperation as exc:
        raise HTTPException(status_code=400, detail="Invalid discount price") from exc
    if product.discount_price is not None and not product.discount_price.is_finite():
        raise HTTPException(status_code=400, detail="Invalid discount price")
    product.instructor = instructor
    product.duration = duration
    product.level = level
    product.language = language
    product.learning_outcomes = learning_outcomes
    product.prerequisites = prerequisites
    product.projects = projects
    product.curriculum = curriculum
    if stock is not None:
        product.stock = max(stock, 0)
    product.sku = sku or product.sku
    product.specifications = specifications
    product.weight = weight
    product.length = length
    product.breadth = breadth
    product.height = height
    product.is_active = 1 if is_active.lower() in {"1", "true", "active"} else 0
    product.module_count = max(len([m for m in curriculum.split("|") if m.strip()]), 0)
    thumbnail_url = save_course_upload(thumbnail)
    if thumbnail_url:
        product.image_url = thumbnail_url
    db.commit()
    return {"message": "Course updated"}


@app.post("/api/admin/courses/{product_id}/modules")
def admin_add_module(product_id: int, title: str = Form(...),
                     db: Session = Depends(get_db),
                     _: None = Depends(require_admin)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Course not found")
    count = db.query(CourseModule).filter(CourseModule.product_id == product_id).count()
    db.add(CourseModule(product_id=product_id, title=title, sort_order=count))
    db.commit()
    return {"message": "Module added"}


@app.post("/api/admin/modules/{module_id}/lessons")
def admin_add_lesson(module_id: int, title: str = Form(...),
                     content: str = Form(""),
                     db: Session = Depends(get_db),
                     _: None = Depends(require_admin)):
    module = db.query(CourseModule).filter(CourseModule.id == module_id).first()
    if not module:
        raise HTTPException(status_code=404, detail="Module not found")
    count = db.query(CourseLesson).filter(CourseLesson.module_id == module_id).count()
    db.add(CourseLesson(module_id=module_id, title=title, content=content,
                        sort_order=count))
    db.commit()
    return {"message": "Lesson added"}


@app.post("/api/admin/modules/{module_id}/delete")
def admin_delete_module(module_id: int, db: Session = Depends(get_db),
                        _: None = Depends(require_admin)):
    module = db.query(CourseModule).filter(CourseModule.id == module_id).first()
    if not module:
        raise HTTPException(status_code=404, detail="Module not found")
    db.delete(module)
    db.commit()
    return {"message": "Module deleted"}


@app.post("/api/admin/lessons/{lesson_id}/delete")
def admin_delete_lesson(lesson_id: int, db: Session = Depends(get_db),
                        _: None = Depends(require_admin)):
    lesson = db.query(CourseLesson).filter(CourseLesson.id == lesson_id).first()
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found")
    db.delete(lesson)
    db.commit()
    return {"message": "Lesson deleted"}


@app.get("/admin/customers", response_class=HTMLResponse)
def admin_customers(request: Request, db: Session = Depends(get_db),
                    _: None = Depends(require_admin)):
    customers = db.query(User).order_by(User.created_at.desc()).all()
    return templates.TemplateResponse("admin/customers.html", {
        "request": request, "customers": customers,
        "admin_username": request.session.get("admin_username"),
    })


@app.get("/admin/payments", response_class=HTMLResponse)
def admin_payments(request: Request, db: Session = Depends(get_db),
                   _: None = Depends(require_admin)):
    payments = db.query(Payment).order_by(Payment.created_at.desc()).all()
    return templates.TemplateResponse("admin/payments.html", {
        "request": request, "payments": payments,
        "admin_username": request.session.get("admin_username"),
    })


@app.get("/admin/shipments", response_class=HTMLResponse)
def admin_shipments(request: Request, db: Session = Depends(get_db),
                    _: None = Depends(require_admin)):
    shipments = db.query(Shipment).order_by(Shipment.created_at.desc()).all()
    return templates.TemplateResponse("admin/shipments.html", {
        "request": request, "shipments": shipments,
        "shipment_details": {
            shipment.id: shipment_tracking_details(shipment)
            for shipment in shipments
        },
        "admin_username": request.session.get("admin_username"),
    })


@app.get("/admin/settings", response_class=HTMLResponse)
def admin_settings(request: Request, _: None = Depends(require_admin)):
    return templates.TemplateResponse("admin/settings.html", {
        "request": request,
        "admin_username": request.session.get("admin_username"),
        "payment_mode": os.getenv("PAYMENT_MODE", "mock"),
        "courier_mode": os.getenv("COURIER_MODE", "mock"),
        "email_mode": os.getenv("EMAIL_MODE", "smtp"),
    })


@app.get("/tracking", response_class=HTMLResponse)
@app.get("/track", response_class=HTMLResponse)
def tracking_page(request: Request):
    if not request.session.get("user_id"):
        return RedirectResponse("/login?next=%2Ftracking", status_code=302)
    return templates.TemplateResponse("tracking/index.html", {
        "request": request, "cart_count": sum(session_cart(request).values()),
    })


@app.get("/tracking/{reference}", response_class=HTMLResponse)
@app.get("/track/{reference}", response_class=HTMLResponse)
def tracking_result(reference: str, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(current_user)):
    order = db.query(Order).filter(Order.order_number == reference).first()
    if not order:
        shipment = db.query(Shipment).filter(
            or_(Shipment.awb_number == reference,
                Shipment.shipment_id == reference)
        ).first()
        if not shipment and reference.isdecimal():
            shipment = db.query(Shipment).filter(Shipment.id == int(reference)).first()
        order = shipment.order if shipment else None
    if not order:
        raise HTTPException(status_code=404, detail="Order or tracking reference not found")
    if order.customer.email.lower() != user.email.lower():
        raise HTTPException(status_code=404, detail="Order or tracking reference not found")
    return templates.TemplateResponse("tracking/result.html", {
        "request": request, "order": order,
        "shipment_details": shipment_tracking_details(order.shipment) if order.shipment else None,
        "cart_count": sum(session_cart(request).values()),
    })


@app.get("/api/tracking/{reference}")
def tracking_api(reference: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    order = db.query(Order).filter(Order.order_number == reference).first()
    if not order:
        shipment = db.query(Shipment).filter(
            or_(Shipment.awb_number == reference,
                Shipment.shipment_id == reference)
        ).first()
        if not shipment and reference.isdecimal():
            shipment = db.query(Shipment).filter(Shipment.id == int(reference)).first()
        order = shipment.order if shipment else None
    if not order:
        raise HTTPException(status_code=404, detail="Order or tracking reference not found")
    if order.customer.email.lower() != user.email.lower():
        raise HTTPException(status_code=404, detail="Order or tracking reference not found")
    shipment_data = None
    timeline = []
    if order.shipment:
        shipment_data = {
            "courier_name": order.shipment.courier_name,
            "awb_number": order.shipment.awb_number,
            "tracking_status": order.shipment.tracking_status,
            "shipment_id": order.shipment.shipment_id,
            "provider": order.shipment.provider,
            **shipment_tracking_details(order.shipment),
        }
        timeline = [{"status": event.status, "description": event.description,
                     "event_at": event.event_at.isoformat()}
                    for event in sorted(
                        order.shipment.timeline,
                        key=lambda event: (event.event_at, event.id),
                    )]
    return {"order_number": order.order_number, "order_status": order.status,
            "order_date": order.created_at.isoformat(),
            "shipment": shipment_data, "timeline": timeline}


@app.get("/about", response_class=HTMLResponse)
def about(request: Request):
    return templates.TemplateResponse("pages/about.html", {"request": request})


@app.get("/contact", response_class=HTMLResponse)
def contact(request: Request):
    return templates.TemplateResponse("pages/contact.html", {"request": request})


@app.post("/api/contact")
def submit_contact(request: Request, name: str = Form(...), email: str = Form(...),
                   subject: str = Form(...), message: str = Form(...),
                   db: Session = Depends(get_db)):
    name = name.strip()
    email = email.strip().lower()
    subject = subject.strip()
    message = message.strip()
    if len(name) < 2 or "@" not in email or len(subject) < 2 or len(message) < 10:
        raise HTTPException(status_code=400, detail="Please provide valid contact details and a complete message")
    last_request = request.session.get("contact_last_request")
    now = datetime.utcnow().timestamp()
    if last_request and now - float(last_request) < 30:
        raise HTTPException(status_code=429, detail="Please wait before sending another message")
    db.add(ContactSubmission(name=name, email=email, subject=subject, message=message))
    db.commit()
    request.session["contact_last_request"] = str(now)
    return {"message": "Your message was received"}


@app.get("/terms", response_class=HTMLResponse)
def terms(request: Request):
    return templates.TemplateResponse("pages/terms.html", {"request": request})


@app.get("/privacy", response_class=HTMLResponse)
def privacy(request: Request):
    return templates.TemplateResponse("pages/privacy.html", {"request": request})
