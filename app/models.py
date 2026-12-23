from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, Numeric, String, Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    slug = Column(String(150), unique=True, nullable=False)
    description = Column(Text, nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    stock = Column(Integer, nullable=False, default=0)
    image_url = Column(String(255), nullable=False)
    level = Column(String(100), nullable=False, default="Beginner")
    duration = Column(String(100), nullable=False, default="10 weeks")
    module_count = Column(Integer, nullable=False, default=10)
    learning_outcomes = Column(Text, nullable=False, default="")
    prerequisites = Column(Text, nullable=False, default="")
    curriculum = Column(Text, nullable=False, default="")
    projects = Column(Text, nullable=False, default="")
    product_type = Column(String(30), nullable=False, default="digital")
    is_active = Column(Integer, nullable=False, default=1)
    category = Column(String(100), nullable=False, default="General")
    discount_price = Column(Numeric(10, 2), nullable=True)
    instructor = Column(String(150), nullable=False, default="TechVolt")
    language = Column(String(50), nullable=False, default="English")
    banner_url = Column(String(255), nullable=False, default="/static/images/course-placeholder.svg")
    sku = Column(String(100), nullable=True)
    specifications = Column(Text, nullable=False, default="")
    weight = Column(Numeric(10, 3), nullable=True)
    length = Column(Numeric(10, 2), nullable=True)
    breadth = Column(Numeric(10, 2), nullable=True)
    height = Column(Numeric(10, 2), nullable=True)

    order_items = relationship("OrderItem", back_populates="product")
    modules = relationship("CourseModule", back_populates="product", cascade="all, delete")


class CourseModule(Base):
    __tablename__ = "course_modules"

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    title = Column(String(200), nullable=False)
    sort_order = Column(Integer, nullable=False, default=0)
    product = relationship("Product", back_populates="modules")
    lessons = relationship("CourseLesson", back_populates="module", cascade="all, delete")


class CourseLesson(Base):
    __tablename__ = "course_lessons"

    id = Column(Integer, primary_key=True)
    module_id = Column(Integer, ForeignKey("course_modules.id"), nullable=False)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False, default="")
    sort_order = Column(Integer, nullable=False, default=0)
    module = relationship("CourseModule", back_populates="lessons")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(150), nullable=True)
    phone = Column(String(30), nullable=True)
    password_hash = Column(String(255), nullable=True)
    is_verified = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)

    enrollments = relationship("Enrollment", back_populates="user")
    cart_items = relationship("CartItem", back_populates="user")


class OtpCode(Base):
    __tablename__ = "otp_codes"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), nullable=False, index=True)
    code_hash = Column(String(255), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    resend_allowed_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class CartItem(Base):
    __tablename__ = "user_cart_items"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)

    user = relationship("User", back_populates="cart_items")
    product = relationship("Product")


class Enrollment(Base):
    __tablename__ = "enrollments"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    status = Column(String(30), nullable=False, default="Enrolled")
    progress = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="enrollments")
    product = relationship("Product")


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True)
    full_name = Column(String(150), nullable=False)
    email = Column(String(255), nullable=False)
    phone = Column(String(30), nullable=False)
    address = Column(Text, nullable=False)
    city = Column(String(100), nullable=False)
    state = Column(String(100), nullable=False)
    postal_code = Column(String(20), nullable=False)

    orders = relationship("Order", back_populates="customer")


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    order_number = Column(String(30), unique=True, nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    status = Column(String(30), nullable=False, default="Pending")
    total_amount = Column(Numeric(10, 2), nullable=False)
    rejection_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    customer = relationship("Customer", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    payment = relationship("Payment", back_populates="order", uselist=False)
    shipment = relationship("Shipment", back_populates="order", uselist=False)


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(10, 2), nullable=False)

    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), unique=True, nullable=False)
    provider = Column(String(30), nullable=False)
    gateway_order_id = Column(String(100), unique=True, nullable=True)
    payment_id = Column(String(100), unique=True, nullable=True)
    status = Column(String(30), nullable=False, default="Pending")
    amount = Column(Numeric(10, 2), nullable=False)
    currency = Column(String(10), nullable=False, default="INR")
    created_at = Column(DateTime, default=datetime.utcnow)

    order = relationship("Order", back_populates="payment")


class PaymentAttempt(Base):
    __tablename__ = "payment_attempts"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    gateway_order_id = Column(String(100), nullable=True)
    payment_id = Column(String(100), nullable=True)
    status = Column(String(30), nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    provider = Column(String(30), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class ContactSubmission(Base):
    __tablename__ = "contact_submissions"

    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    email = Column(String(255), nullable=False)
    subject = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class Shipment(Base):
    __tablename__ = "shipments"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), unique=True, nullable=False)
    courier_name = Column(String(100), nullable=False)
    shipment_id = Column(String(100), unique=True, nullable=False)
    awb_number = Column(String(100), unique=True, nullable=False)
    tracking_url = Column(String(255), nullable=True)
    tracking_status = Column(String(50), nullable=False, default="Shipment Created")
    provider = Column(String(30), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    origin_city = Column(String(100), nullable=False, default="Ahmedabad")
    destination_city = Column(String(100), nullable=False, default="")
    destination_address = Column(Text, nullable=False, default="")
    pickup_at = Column(DateTime, nullable=True)
    estimated_delivery_at = Column(DateTime, nullable=True)
    vehicle_type = Column(String(100), nullable=False, default="")
    vehicle_reference = Column(String(100), nullable=False, default="")
    simulated_stage = Column(Integer, nullable=False, default=0)

    order = relationship("Order", back_populates="shipment")
    timeline = relationship("TrackingEvent", back_populates="shipment", cascade="all, delete-orphan")


class TrackingEvent(Base):
    __tablename__ = "tracking_events"

    id = Column(Integer, primary_key=True)
    shipment_id = Column(Integer, ForeignKey("shipments.id"), nullable=False)
    status = Column(String(50), nullable=False)
    description = Column(Text, nullable=False)
    event_at = Column(DateTime, default=datetime.utcnow)

    shipment = relationship("Shipment", back_populates="timeline")


class Admin(Base):
    __tablename__ = "admins"

    id = Column(Integer, primary_key=True)
    username = Column(String(100), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
