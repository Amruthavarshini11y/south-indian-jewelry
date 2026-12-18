# Kalyana Abharanam — South Indian Bridal Jewelry Store (AWS Student Lab)

A beginner-friendly Python Flask cloud application hosted on **Amazon EC2**, using **Amazon DynamoDB** for persistent data and an **AWS IAM Instance Role** for credential-free database access.

## Features
- **Browse Bridal Collection (`/`):** Explore 8 traditional South Indian bridal jewelry pieces (auto-seeded into DynamoDB), filter by category or keyword, and read each piece's heritage design story.
- **Customer Accounts (`/login`, `/register`):** Secure account registration and sign-in using Werkzeug password hashing, Flask sessions, duplicate-email prevention, and CSRF protection.
- **Heritage Quiz & Coupons (`/quiz`):** Answer 5 questions about South Indian bridal traditions; scoring 3/5 or higher awards a single-use 15% discount coupon (`BRIDAL15-XXXXXX`) saved in DynamoDB.
- **Wishlist (`/wishlist`):** Save favourite jewelry items, remove items, or move them directly to the cart.
- **Cart & Checkout (`/cart`, `/checkout`):** Update quantities, apply an active quiz coupon, place a synthetic order (atomically marking the coupon `USED` and clearing the cart), and view order history.

## Repository Structure
```text
SouthIndianJewelry/
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── login.html
│   ├── quiz.html
│   ├── wishlist.html
│   └── cart.html
├── app.py
├── requirements.txt
├── README.md
└── .gitignore
```

## Required AWS Resources (`us-east-1`)
1. **Six Amazon DynamoDB Tables** (On-Demand capacity):
   - `JewelryCatalog` — Partition key: `item_id` (String)
   - `JewelryUsers` — Partition key: `email` (String)
   - `JewelryWishlist` — Partition key: `user_email` (String), Sort key: `item_id` (String)
   - `JewelryCart` — Partition key: `user_email` (String), Sort key: `item_id` (String)
   - `JewelryCoupons` — Partition key: `user_email` (String), Sort key: `coupon_code` (String)
   - `JewelryOrders` — Partition key: `user_email` (String), Sort key: `order_id` (String)
2. **IAM Role:** `SouthIndianJewelryEC2Role` attached to your EC2 instance with DynamoDB permissions scoped to the six tables above.
3. **EC2 Instance:** Amazon Linux 2023 (`t2.micro` or `t3.micro`), Security Group allowing TCP `22` and TCP `8000` from **My IP** only.

## Environment Variables
Set these before running the app on EC2 (never commit secrets to GitHub):

```bash
export AWS_REGION="us-east-1"
export FLASK_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export CATALOG_TABLE="JewelryCatalog"
export USERS_TABLE="JewelryUsers"
export WISHLIST_TABLE="JewelryWishlist"
export CART_TABLE="JewelryCart"
export COUPONS_TABLE="JewelryCoupons"
export ORDERS_TABLE="JewelryOrders"
```

## Quick Setup & Run on Amazon EC2
```bash
git clone https://github.com/<your-username>/SouthIndianJewelry.git
cd SouthIndianJewelry
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Export environment variables (see above), then start Gunicorn:
gunicorn --bind 0.0.0.0:8000 app:app
```
Open `http://<EC2-PUBLIC-IP>:8000` in your browser. Press `Ctrl+C` in the terminal to stop Gunicorn.

> **Security Note:** This student lab uses synthetic sample data over HTTP on port 8000. Real production deployments must use HTTPS (TLS) with `COOKIE_SECURE=true`.
