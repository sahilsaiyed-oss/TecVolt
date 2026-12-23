# TechVolt — E-Commerce Web Application

A full-stack e-commerce web application for browsing and purchasing technology products. TechVolt provides a customer-facing storefront, account and authentication flows, shopping cart and checkout, Razorpay test payments, order confirmation and shipment tracking, together with an administrative dashboard for managing store operations.

> **Project status:** Demonstration / development project  
> **Payment mode:** Razorpay Test Mode  
> **Shipping:** Simulated shipment and tracking workflow (not connected to a live courier provider)

---

## Table of Contents

1. [Overview](#overview)
2. [Key Features](#key-features)
3. [Technology Stack](#technology-stack)
4. [Application Architecture](#application-architecture)
5. [Project Structure](#project-structure)
6. [Customer Workflow](#customer-workflow)
7. [Admin Workflow](#admin-workflow)
8. [Payment and Shipment Behaviour](#payment-and-shipment-behaviour)
9. [Database Overview](#database-overview)
10. [Installation and Setup](#installation-and-setup)
11. [Environment Configuration](#environment-configuration)
12. [Running the Application](#running-the-application)
13. [Running Tests](#running-tests)
14. [Important Routes and Screens](#important-routes-and-screens)
15. [Security and Configuration Notes](#security-and-configuration-notes)
16. [Known Scope and Limitations](#known-scope-and-limitations)
17. [Possible Future Enhancements](#possible-future-enhancements)
18. [Contributing](#contributing)
19. [License](#license)

---

## Overview

TechVolt is designed as a practical online store for technology and electronic accessories. It demonstrates the main stages of an e-commerce transaction:

- A visitor explores the product catalogue and opens product details.
- A customer creates an account or signs in.
- Products are added to a shopping cart.
- The customer proceeds to checkout and submits an order.
- The payment flow is handled using Razorpay in **Test Mode**.
- The application verifies the payment response and displays an order confirmation.
- A customer can view account/order information and check shipment progress.
- An administrator can manage products, orders, customers, payments, shipments and store settings through a separate admin area.

The project is built with Python and FastAPI on the backend, server-rendered HTML templates using Jinja2, and static CSS and JavaScript assets on the frontend.

## Key Features

### Customer-facing store

- Store homepage with a featured hero section and product content.
- Product catalogue with product information and images.
- Individual product detail pages.
- Shopping cart for adding and removing products.
- Checkout flow for submitting an order.
- Customer account area with dashboard and order history.
- Order confirmation page after checkout/payment processing.
- Shipment tracking page for checking an order's delivery progress.

### Customer accounts and authentication

- Customer registration and login.
- Email-based OTP workflow.
- Forgot-password and password-reset workflow.
- Account dashboard and customer order view.
- Session-based authentication flow.

The exact email provider and SMTP configuration depend on the credentials supplied in the local environment. Do not commit real email credentials.

### Administration

The application contains a separate admin login and dashboard. The admin area includes:

- Dashboard overview.
- Product management.
- Order listing and order detail view.
- Customer listing.
- Payment records.
- Shipment management and shipment status progression.
- Store settings page.

### Payments

- Razorpay checkout integration using the Razorpay Python SDK.
- Payment verification flow after the checkout interaction.
- Payment-related records available in the admin area.
- Configured for Razorpay **Test Mode**; it is not intended to collect real payments.

### Shipment tracking

- Shipment records and tracking events.
- Admin-side shipment creation/management.
- Status progression through the application's simulated delivery workflow.
- Customer-facing tracking result page.

**Important:** Shipment updates are simulated inside the application. There is no claim of live courier booking, carrier API integration, or real-time carrier tracking.

---

## Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Backend | Python | Main application language |
| Web framework | FastAPI 0.115.6 | Routes, request handling and application logic |
| ASGI server | Uvicorn 0.34.0 | Runs the FastAPI application |
| ORM | SQLAlchemy 2.0.36 | Database models and queries |
| Database | SQLite (local configuration) | Persistent application data |
| Templates | Jinja2 3.1.5 | Server-rendered HTML pages |
| Frontend | HTML, CSS, JavaScript | Store and admin user interfaces |
| Form/file handling | python-multipart 0.0.20 | Form submissions and file uploads |
| Payments | Razorpay Python SDK 1.4.2 | Razorpay test checkout and verification |
| Configuration | python-dotenv 1.0.1 | Loading local environment configuration |
| Email validation | email-validator 2.2.0 | Email address validation |
| Testing | pytest 8.3.4 | Automated application tests |
| HTTP testing/client | httpx 0.28.1 | HTTP client support for tests |

Dependency versions are pinned in [`requirements.txt`](requirements.txt).

---

## Application Architecture

TechVolt follows a conventional server-rendered web application structure.

```text
Browser
  |
  | HTTP requests / form submissions
  v
FastAPI application (app/main.py)
  |
  +--> Route handlers and application workflows
  |
  +--> Jinja2 templates (app/templates/)
  |
  +--> Static assets (app/static/)
  |
  +--> Service and validation logic (app/services.py, app/schemas.py)
  |
  +--> SQLAlchemy models (app/models.py)
          |
          v
      Database layer (app/database.py)
          |
          v
       SQLite database
```

### Main application responsibilities

- **`app/main.py`** — application entry point and HTTP route handling.
- **`app/database.py`** — database engine/session configuration and database access setup.
- **`app/models.py`** — SQLAlchemy database model definitions.
- **`app/schemas.py`** — data schemas and validation structures.
- **`app/services.py`** — reusable application/service logic.
- **`app/templates/`** — Jinja2 HTML templates for the storefront, account, tracking and admin pages.
- **`app/static/`** — CSS, JavaScript, image assets and uploaded product images.
- **`tests/`** — automated tests and test fixtures.

---

## Project Structure

The following is the application structure (generated Python environments and cache folders are intentionally excluded):

```text
voxclone_ecommerce/
|
+-- app/
|   |
|   +-- __init__.py
|   +-- main.py
|   +-- database.py
|   +-- models.py
|   +-- schemas.py
|   +-- services.py
|   |
|   +-- static/
|   |   |
|   |   +-- css/
|   |   |   +-- styles.css
|   |   |
|   |   +-- js/
|   |   |   +-- app.js
|   |   |
|   |   +-- images/
|   |   |   +-- techvolt-hero.svg
|   |   |   +-- techvolt-hero.webp
|   |   |   +-- product.svg
|   |   |   +-- starter-kit.svg
|   |   |   +-- course-placeholder.svg
|   |   |   +-- ai-course.svg
|   |   |   +-- data-course.svg
|   |   |   +-- ml-course.svg
|   |   |
|   |   +-- uploads/
|   |       +-- [uploaded product image files]
|   |
|   +-- templates/
|       |
|       +-- base.html
|       |
|       +-- account/
|       |   +-- dashboard.html
|       |   +-- orders.html
|       |
|       +-- admin/
|       |   +-- customers.html
|       |   +-- dashboard.html
|       |   +-- login.html
|       |   +-- orders.html
|       |   +-- order_detail.html
|       |   +-- payments.html
|       |   +-- products.html
|       |   +-- settings.html
|       |   +-- shipments.html
|       |
|       +-- auth/
|       |   +-- login.html
|       |
|       +-- pages/
|       |   +-- about.html
|       |   +-- contact.html
|       |   +-- privacy.html
|       |   +-- terms.html
|       |
|       +-- store/
|       |   +-- cart.html
|       |   +-- checkout.html
|       |   +-- confirmation.html
|       |   +-- index.html
|       |   +-- product.html
|       |   +-- products.html
|       |
|       +-- tracking/
|           +-- index.html
|           +-- result.html
|
+-- tests/
|   +-- conftest.py
|   +-- test_app.py
|
+-- requirements.txt
+-- .gitignore
+-- README.md
```

> The SQLite database file, environment files, virtual environment and local caches are intentionally not part of the repository. Uploaded product images that are required for the demo are stored under `app/static/uploads/`.

---

## Customer Workflow

The following describes the intended end-to-end customer journey through the available application screens.

### 1. Browse the store

1. Open the homepage.
2. Review the store presentation and available products.
3. Open the product catalogue.
4. Select a product to view its details.

### 2. Create an account or sign in

1. Open the customer login/registration flow.
2. Register or sign in using the available account form.
3. Complete the email OTP step when the flow requests verification.
4. After successful authentication, continue to the customer-facing store/account pages.

### 3. Add products to the cart

1. Open a product.
2. Add it to the shopping cart.
3. Open the cart page.
4. Review the selected products and remove an item if required.
5. Continue to checkout.

### 4. Checkout and place an order

1. Open the checkout page.
2. Review the order information and checkout details.
3. Submit the checkout form.
4. Continue to the configured payment flow.

The exact fields and validation rules are defined by the application implementation.

### 5. Complete test payment

1. The application initiates the Razorpay checkout flow.
2. Use Razorpay test credentials/payment instruments as applicable to the configured test account.
3. Complete the test checkout interaction.
4. The application processes the payment response and performs its payment verification step.
5. On successful processing, the customer is taken to the order confirmation flow.

No real money should be collected when the integration is correctly configured for Test Mode.

### 6. View order and tracking information

- Open the customer account dashboard.
- Review available order information in the orders section.
- Open the tracking page and enter the requested tracking/order reference.
- View the shipment status and available tracking events.

---

## Admin Workflow

The admin area is separate from the customer-facing storefront and is intended for store administration.

### Admin login and dashboard

1. Open the admin login page.
2. Authenticate using a configured administrator account.
3. Open the admin dashboard.
4. Use the admin navigation to access the management sections.

Do not publish administrator credentials in this repository or README.

### Product management

The product management section supports maintaining the store catalogue. Depending on the configured form and validation, an administrator can manage product information such as:

- Product name and slug.
- Description.
- Price.
- Category.
- SKU.
- Specifications.
- Product image.
- Other product fields exposed by the admin form.

Product images are stored in the application's static uploads directory and served to the storefront.

### Order management

- View orders in the admin order list.
- Open an individual order detail page.
- Review order-related information.
- Use the available order administration actions.

### Customer management

- View customer records in the admin customer section.
- Review customer information associated with the store.

### Payment management

- View payment records in the admin payments section.
- Review payment information recorded by the application.

### Shipment management

- Access the shipment management page.
- Create/manage shipment records through the available admin workflow.
- Update shipment progress using the supported status controls.
- Review shipment information and tracking events.

The shipment workflow is simulated locally; it does not book a real courier pickup.

### Store settings

The admin settings page provides the settings interface implemented by the application. The available settings are determined by the current project configuration.

---

## Payment and Shipment Behaviour

### Razorpay Test Mode

The project integrates the Razorpay Python SDK. The payment workflow is intended for development and demonstration.

- Configure test API credentials locally.
- Keep the key secret outside source control.
- Use test payment instruments only.
- Verify the payment response through the application's backend flow.
- Do not use this demo configuration to accept customer payments in production.

A successful test payment is not evidence that a live merchant account or production payment setup is configured.

### Simulated shipment workflow

Shipment and tracking data are managed by the application itself.

- Shipment records are stored by the application.
- Tracking events represent the status history available in the application.
- Admin actions update the simulated shipment progress.
- The customer tracking page displays the application's stored shipment information.

There is no live Shiprocket, courier partner, carrier label, pickup or carrier tracking integration in this version.

---

## Database Overview

The project uses SQLAlchemy for database access and SQLite for local persistence.

The model definitions are maintained in `app/models.py`, while database setup is maintained in `app/database.py`.

Based on the implemented workflows, the database layer includes records for areas such as:

- Users and administrators.
- Customers.
- Products.
- Cart items.
- Orders and order items.
- Payments and payment attempts.
- Shipments and tracking events.
- OTP records.
- Contact submissions.

The exact columns, constraints and relationships should be read from the SQLAlchemy models in `app/models.py`.

### Local database files

Database files are excluded from Git using `.gitignore`. A developer should use the application's database initialization behaviour to create a local database rather than relying on a committed database file.

**Do not commit** `*.db`, `*.sqlite` or `*.sqlite3` files. Local database files may contain account, order, payment or other test data.

---

## Installation and Setup

### Prerequisites

Install the following before running the project:

- Python compatible with the pinned dependencies (Python 3.13 was used in the development environment).
- Git.
- A terminal such as PowerShell.
- Razorpay test account credentials if you want to exercise the payment flow.
- SMTP/email credentials if you want to exercise email OTP and password-reset flows.

### 1. Clone the repository

```bash
git clone https://github.com/sahilsaiyed-oss/TecVolt.git
cd TecVolt
```

### 2. Create a virtual environment

**Windows PowerShell:**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks script execution, use an appropriate local execution policy for your environment or activate the environment from Command Prompt instead.

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a local `.env` file in the project root. Add the configuration keys required by the application.

The exact variable names must match the names read by the current implementation in `app/main.py`, `app/database.py` and related modules. Typical configuration categories include:

- Application/session secret.
- Database connection configuration, if configurable.
- Razorpay test key ID.
- Razorpay test key secret.
- SMTP sender email.
- SMTP/app password or provider credential.

Example **template only** (replace names with the exact keys expected by the code):

```dotenv
# Application
SECRET_KEY=replace_with_a_long_random_secret

# Database (only if the application reads this variable)
DATABASE_URL=sqlite:///./ecommerce.db

# Razorpay Test Mode
RAZORPAY_KEY_ID=your_test_key_id
RAZORPAY_KEY_SECRET=your_test_key_secret

# Email / SMTP
SMTP_EMAIL=your_sender_email
SMTP_PASSWORD=your_email_app_password
```

> The variable names above are illustrative, not a guarantee of the exact names used in the code. Check the environment-variable lookups in the application before using this example. Never use real credentials in a public README, source file or commit.

### 5. Start the application

```bash
uvicorn app.main:app --reload
```

Open the local address shown by Uvicorn, normally:

```text
http://127.0.0.1:8000
```

---

## Running the Application

### Development server

```bash
uvicorn app.main:app --reload
```

The `--reload` option automatically restarts the development server when Python source files change. It is intended for local development, not production deployment.

### Stop the server

Press `CTRL + C` in the terminal running Uvicorn.

### Common local checks

- Confirm that the terminal reports successful application startup.
- Open the homepage in a browser.
- Check that CSS, JavaScript and product images load.
- Test customer authentication using a local test account.
- Test checkout using Razorpay Test Mode credentials.
- Check the admin pages using a configured admin account.

---

## Running Tests

The project uses `pytest`.

Run the test suite from the repository root:

```bash
pytest
```

For more detailed output:

```bash
pytest -v
```

For a specific test file:

```bash
pytest tests/test_app.py -v
```

Test fixtures and setup are located in:

- `tests/conftest.py`
- `tests/test_app.py`

Test results depend on the current code, environment and test configuration. Run the suite in your own environment before relying on a test result.

---

## Important Routes and Screens

The templates indicate the following page groups:

| Area | Template(s) | Purpose |
|---|---|---|
| Store | `store/index.html` | Store homepage |
| Store | `store/products.html` | Product catalogue |
| Store | `store/product.html` | Product details |
| Store | `store/cart.html` | Shopping cart |
| Store | `store/checkout.html` | Checkout |
| Store | `store/confirmation.html` | Order confirmation |
| Authentication | `auth/login.html` | Customer login |
| Account | `account/dashboard.html` | Customer account dashboard |
| Account | `account/orders.html` | Customer order history |
| Tracking | `tracking/index.html` | Tracking lookup |
| Tracking | `tracking/result.html` | Tracking result |
| Admin | `admin/login.html` | Admin login |
| Admin | `admin/dashboard.html` | Admin dashboard |
| Admin | `admin/products.html` | Product management |
| Admin | `admin/orders.html` | Order management |
| Admin | `admin/order_detail.html` | Individual order details |
| Admin | `admin/customers.html` | Customer management |
| Admin | `admin/payments.html` | Payment records |
| Admin | `admin/shipments.html` | Shipment management |
| Admin | `admin/settings.html` | Store settings |
| General pages | `pages/about.html` | About page |
| General pages | `pages/contact.html` | Contact page |
| General pages | `pages/privacy.html` | Privacy information |
| General pages | `pages/terms.html` | Terms information |

The actual URL paths and HTTP methods are defined in `app/main.py`; template names should not be assumed to be URL paths.

---

## Security and Configuration Notes

- Keep `.env` out of version control.
- Never commit Razorpay secrets, SMTP passwords, session secrets or other credentials.
- Use Razorpay Test Mode for development and demonstration.
- Use a strong, unique application/session secret.
- Do not expose administrator credentials in documentation or screenshots.
- Validate uploaded files and restrict upload types and sizes before production use.
- Use HTTPS and production-grade server configuration before any public deployment.
- Review authentication, authorization, session handling, password storage, OTP expiry and rate limiting before production use.
- Back up local databases securely; do not place backups in a public repository.
- Review error handling and logging to ensure secrets and personal information are not written to logs.

This README describes the project's current demonstration scope; it is not a production security certification.

---

## Known Scope and Limitations

The following boundaries are important when evaluating or demonstrating this project:

1. **Payments are in Razorpay Test Mode.** No real payment collection is represented.
2. **Shipping is simulated.** No live courier provider or Shiprocket integration is represented.
3. **SQLite is used for local persistence.** A production deployment may require a managed database and deployment-specific configuration.
4. **External services require valid local configuration.** Email and payment flows will not work without suitable credentials and provider setup.
5. **The project is a development/demo application.** Production deployment requires further security, reliability, monitoring and operational work.

---

## Possible Future Enhancements

Potential next steps include:

- Integrate a live courier/shipping provider.
- Add production payment configuration after merchant onboarding and security review.
- Add product search, filtering and sorting.
- Add product reviews and ratings.
- Add inventory alerts and stock management improvements.
- Add automated email notifications for order and shipment events.
- Add database migrations and a documented seed-data workflow.
- Add deployment configuration, CI checks and structured application logging.
- Expand automated tests for authentication, checkout, payment verification and shipment transitions.
- Add role-based permissions and stronger production security controls.

---

## Contributing

Contributions and suggestions are welcome.

1. Fork the repository.
2. Create a feature branch.
3. Make a focused change.
4. Run the relevant tests.
5. Submit a pull request describing the change.

Please do not include environment files, credentials, local databases or personal test data in commits.

---

## License

No license has been specified in this repository yet. Unless a license is added, the project should not be assumed to grant general permission to reuse, distribute or modify the code.

---

## Repository

**GitHub:** https://github.com/sahilsaiyed-oss/TecVolt

**Application:** TechVolt — E-Commerce Web Application

Built as a hands-on full-stack web development project using Python, FastAPI and related technologies.
