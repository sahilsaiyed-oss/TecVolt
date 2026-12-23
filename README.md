# TechVolt Electronics Store

## Project Overview
TechVolt is a FastAPI and SQLite electronics e-commerce demonstration application. It supports customer registration, Gmail OTP verification, cart and checkout workflows, Razorpay Test Mode, order history, and a mock courier tracking flow.

## Objectives
- Provide a clean customer shopping experience.
- Demonstrate secure customer and administrator authentication.
- Demonstrate Razorpay Test Mode payment verification.
- Demonstrate mock shipment and tracking behavior without claiming live courier integration.

## Technology Stack
- Python and FastAPI
- SQLAlchemy and SQLite
- Jinja2 templates
- HTML, CSS, and JavaScript
- Razorpay Test Mode SDK
- Gmail SMTP
- Pytest and FastAPI TestClient

## Features
- Customer signup, Gmail OTP verification, password login, password reset, and logout.
- Shared role-based login page for customers and administrators.
- Product catalogue, product details, cart, quantity updates, Buy Now, and checkout.
- Razorpay Test Mode order creation and server-side signature verification.
- Order confirmation and customer order history.
- Mock courier shipment creation, AWB, status timeline, and tracking.
- Separate administrator dashboard for products, customers, orders, payments, and shipments.

## Folder Structure
```text
app/
  main.py
  database.py
  models.py
  schemas.py
  services.py
  static/
    css/
    js/
    images/
    uploads/
  templates/
    auth/
    store/
    account/
    admin/
    tracking/
tests/
ecommerce.db
requirements.txt
.env
```

## Installation
```powershell
cd "C:\Users\sahil\.vscode\my projects\voxclone_ecommerce"
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
```

## Environment Configuration
Create `.env` manually. `.env` is excluded by `.gitignore`.

Required application variables:
- `DATABASE_URL=sqlite:///./ecommerce.db`
- `SECRET_KEY`
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`
- `PAYMENT_MODE=razorpay`
- `RAZORPAY_KEY_ID`
- `RAZORPAY_KEY_SECRET`
- `COURIER_MODE=mock`

Gmail SMTP variables:
- `EMAIL_MODE=smtp`
- `SMTP_HOST=smtp.gmail.com`
- `SMTP_PORT=587`
- `SMTP_USERNAME`
- `SMTP_PASSWORD`
- `SMTP_FROM_EMAIL`
- `SMTP_TLS=true`

Use a Gmail App Password for `SMTP_PASSWORD`. Never use or commit the normal Gmail password.

## Start the Application
```powershell
.\\.venv\\Scripts\\Activate.ps1
python -m uvicorn app.main:app --reload
```

Open:
- Store: http://127.0.0.1:8000/
- Common login: http://127.0.0.1:8000/login
- Swagger: http://127.0.0.1:8000/docs

## Customer Workflow
1. Open `/login`.
2. Create an account and verify the emailed OTP.
3. Sign in using the password or email OTP.
4. Browse products and add items to the cart or use Buy Now.
5. Complete checkout with Razorpay Test Mode.
6. Verify the order confirmation and order history.

## Administrator Workflow
1. Open `/login`.
2. Enter the administrator ID and password.
3. The backend authorizes the role and redirects to `/admin`.
4. Manage products, orders, payments, and mock shipments.

The demonstrated local administrator credentials are configured by `ADMIN_USERNAME` and `ADMIN_PASSWORD`, with the local demo values documented only in the administrator setup instructions.

## Razorpay Test Mode
Use a Razorpay test key beginning with `rzp_test_` and its matching test secret. The backend creates Razorpay orders and verifies the returned HMAC-SHA256 signature before changing payment and order status.

## Gmail SMTP
Create a Google App Password after enabling 2-Step Verification on the Gmail account. Configure the Gmail address and App Password through environment variables. No OTP email is sent during automated tests.

## Mock Courier
`COURIER_MODE=mock` creates demonstration shipments and simulated tracking timelines. It does not contact a live courier or provide live GPS tracking.

## Database
The default active database is `ecommerce.db`, configured through `DATABASE_URL`. A new database starts without sample products; add catalogue items from the administrator Products page. Keep verified backup files outside automated test cleanup.

## Tests
```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q
```

Tests use an isolated temporary SQLite database and do not send real emails or create real Razorpay payments.
