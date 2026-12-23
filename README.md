# TechVolt

TechVolt is a FastAPI + SQLite physical tech-products e-commerce application for headphones, mechanical keyboards, and smart watches.

## Setup

```powershell
cd "C:\Users\sahil\.vscode\my projects\voxclone_ecommerce"
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload
```

Customer URL: http://127.0.0.1:8000/
Admin URL: http://127.0.0.1:8000/admin
Swagger: http://127.0.0.1:8000/docs

The existing `.env` controls credentials and is not overwritten. Configure `ADMIN_USERNAME` and `ADMIN_PASSWORD` for admin access.

## Environment

```env
DATABASE_URL=sqlite:///./ecommerce.db
SECRET_KEY=replace-with-a-random-secret

RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=
PAYMENT_MODE=razorpay

COURIER_MODE=mock
SHIPROCKET_EMAIL=
SHIPROCKET_PASSWORD=
SHIPROCKET_API_BASE_URL=https://apiv2.shiprocket.in/v1/external

EMAIL_MODE=smtp
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM_EMAIL=
SMTP_TLS=true
```

Razorpay must use a Test Mode key beginning with `rzp_test_`. Demo Payment has been removed. Without live Test credentials, the backend reports configuration-required and does not create a paid order.

With `COURIER_MODE=mock`, shipment creation generates a simulated courier, AWB, tracking URL, and timeline. This is not a live shipment. Set courier mode to `shiprocket` only with valid Shiprocket credentials.

## Tests

Use a temporary SQLite database when testing:

```powershell
$env:DATABASE_URL='sqlite:///./techvolt-validation.sqlite3'
python -m pytest -q
Remove-Item .\techvolt-validation.sqlite3
```
