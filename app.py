import hmac
import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from functools import wraps

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import BotoCoreError, ClientError
from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

# ---------------------------------------------------------------------------
# Application Configuration (environment variables; no hardcoded AWS keys)
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

secret_key = os.environ.get("FLASK_SECRET_KEY", "").strip()
if not secret_key:
    raise RuntimeError(
        "FLASK_SECRET_KEY environment variable is required. "
        "Set it before starting the app: "
        "export FLASK_SECRET_KEY=\"$(python3 -c 'import secrets; print(secrets.token_hex(32))')\""
    )

app.config["SECRET_KEY"] = secret_key
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Set COOKIE_SECURE=true in production behind HTTPS. False for HTTP student lab.
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("COOKIE_SECURE", "false").lower() == "true"
)

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
CATALOG_TABLE_NAME = os.environ.get("CATALOG_TABLE", "JewelryCatalog")
USERS_TABLE_NAME = os.environ.get("USERS_TABLE", "JewelryUsers")
WISHLIST_TABLE_NAME = os.environ.get("WISHLIST_TABLE", "JewelryWishlist")
CART_TABLE_NAME = os.environ.get("CART_TABLE", "JewelryCart")
COUPONS_TABLE_NAME = os.environ.get("COUPONS_TABLE", "JewelryCoupons")
ORDERS_TABLE_NAME = os.environ.get("ORDERS_TABLE", "JewelryOrders")

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
COUPON_DISCOUNT_PERCENT = 15

# ---------------------------------------------------------------------------
# Synthetic South Indian Bridal Jewelry Catalog & Heritage Quiz Data
# ---------------------------------------------------------------------------
SAMPLE_CATALOG = [
    {
        "item_id": "JWL-001",
        "name": "Lakshmi Temple Haram",
        "category": "Necklaces",
        "price": Decimal("145000"),
        "metal_purity": "22K Antique Gold Finish - Nakshi Craft",
        "traditional_origin": "Nagercoil & Madurai Tradition",
        "design_story": (
            "Features sculpted Goddess Lakshmi medallions framed by peacock arches "
            "and fine gold granulation (rava work), worn as the grand centerpiece "
            "of a traditional South Indian bridal ensemble."
        ),
        "accent_color": "#9E1B32",
    },
    {
        "item_id": "JWL-002",
        "name": "Chettinad Manga Mala",
        "category": "Necklaces",
        "price": Decimal("118000"),
        "metal_purity": "22K Gold - Uncut Kemp Stones",
        "traditional_origin": "Chettinad & Thanjavur Heritage",
        "design_story": (
            "Composed of interlocking mango-shaped paisleys symbolizing fertility "
            "and prosperity, inlaid with deep red Kemp cabochons and green accents."
        ),
        "accent_color": "#0E6B47",
    },
    {
        "item_id": "JWL-003",
        "name": "Lakshmi Kasu Mala",
        "category": "Necklaces",
        "price": Decimal("96000"),
        "metal_purity": "22K Gold - Stamped Coin Links",
        "traditional_origin": "Kerala & Tamil Nadu Tradition",
        "design_story": (
            "Overlapping gold coins embossed with Goddess Lakshmi emblems "
            "symbolize lifelong abundance and auspicious blessings for the bride."
        ),
        "accent_color": "#B8860B",
    },
    {
        "item_id": "JWL-004",
        "name": "Kemp Bridal Jhumka Earrings",
        "category": "Earrings",
        "price": Decimal("42000"),
        "metal_purity": "22K Gold - Freshwater Pearl Drops",
        "traditional_origin": "Kanchipuram Temple Craft",
        "design_story": (
            "Bell-shaped dome earrings suspended from floral Kemp studs, finished "
            "with clustered pearl drops that chime softly with movement."
        ),
        "accent_color": "#B22222",
    },
    {
        "item_id": "JWL-005",
        "name": "Mayil Bridal Oddiyanam",
        "category": "Waist Belts",
        "price": Decimal("132000"),
        "metal_purity": "22K Gold - Repousse & Filigree",
        "traditional_origin": "Chola Royal Heritage",
        "design_story": (
            "A sculpted bridal waist belt worn over a Kanjeevaram silk saree, "
            "centering on dancing peacock reliefs that secure the saree pleats."
        ),
        "accent_color": "#1A5E63",
    },
    {
        "item_id": "JWL-006",
        "name": "Netti Chutti & Surya-Chandra Set",
        "category": "Headpieces",
        "price": Decimal("38500"),
        "metal_purity": "22K Gold - Ruby & Pearl Fringe",
        "traditional_origin": "Classical Bharatanatyam & Bridal",
        "design_story": (
            "Traditional forehead ornament paired with Sun (Surya) and Moon "
            "(Chandra) hair medallions symbolizing cosmic harmony and radiance."
        ),
        "accent_color": "#8E2430",
    },
    {
        "item_id": "JWL-007",
        "name": "Pachai Kundan Bridal Vanki",
        "category": "Bangles & Armlets",
        "price": Decimal("54000"),
        "metal_purity": "22K Gold - Inverted V Motif",
        "traditional_origin": "Thanjavur Court Style",
        "design_story": (
            "Traditional V-shaped upper armlet worn above the elbow, showcasing "
            "peacock and lotus carvings framed with white and emerald-green stones."
        ),
        "accent_color": "#2E7D32",
    },
    {
        "item_id": "JWL-008",
        "name": "Gajendra Kada Bridal Bangles",
        "category": "Bangles & Armlets",
        "price": Decimal("78000"),
        "metal_purity": "22K Gold - Screw-Clasp Pair",
        "traditional_origin": "Coimbatore & Mysore Craft",
        "design_story": (
            "Heavy temple bangles featuring twin elephant-head clasps "
            "(Gajalakshmi) representing strength, grace, and auspiciousness."
        ),
        "accent_color": "#8B4513",
    },
]

QUIZ_QUESTIONS = [
    {
        "id": "q1",
        "question": "What does the traditional Manga Mala motif represent in South Indian bridal jewelry?",
        "options": {
            "a": "Mango paisley symbolizing fertility and prosperity",
            "b": "Ocean waves representing maritime trade",
            "c": "Mountain peaks of the Western Ghats",
            "d": "Geometric stars from temple ceilings",
        },
        "answer": "a",
    },
    {
        "id": "q2",
        "question": "Which stone is classically set in traditional Tamil Nadu Kemp temple jewelry?",
        "options": {
            "a": "Blue Sapphire",
            "b": "Deep Red Kemp Cabochon (Ruby-toned)",
            "c": "Black Onyx",
            "d": "Smoky Quartz",
        },
        "answer": "b",
    },
    {
        "id": "q3",
        "question": "How is a bridal Oddiyanam worn in a traditional South Indian ensemble?",
        "options": {
            "a": "As a forehead ornament along the hair parting",
            "b": "As an ankle ornament",
            "c": "As a sculpted waist belt securing Kanjeevaram saree pleats",
            "d": "As a decorative hair pin",
        },
        "answer": "c",
    },
    {
        "id": "q4",
        "question": "Which two celestial medallions are paired with the bridal Netti Chutti?",
        "options": {
            "a": "Mars and Venus",
            "b": "Surya (Sun) and Chandra (Moon)",
            "c": "Jupiter and Saturn",
            "d": "Pole Star and Pleiades",
        },
        "answer": "b",
    },
    {
        "id": "q5",
        "question": "What motif is embossed on the overlapping gold coins of a Kasu Mala necklace?",
        "options": {
            "a": "Goddess Lakshmi emblems symbolizing abundance",
            "b": "Royal chariot wheels only",
            "c": "Floral vine initials",
            "d": "Abstract triangles",
        },
        "answer": "a",
    },
]

# ---------------------------------------------------------------------------
# AWS DynamoDB Helpers (automatically uses EC2 IAM Instance Role via Boto3)
# ---------------------------------------------------------------------------
_dynamodb_resource = None
_catalog_seeded = False


def get_dynamodb():
    """Return a cached Boto3 DynamoDB resource for the configured AWS region."""
    global _dynamodb_resource
    if _dynamodb_resource is None:
        _dynamodb_resource = boto3.resource("dynamodb", region_name=AWS_REGION)
    return _dynamodb_resource


def get_table(table_name):
    """Return a Boto3 DynamoDB Table object."""
    return get_dynamodb().Table(table_name)


def ensure_catalog_seeded():
    """Seed the JewelryCatalog table with synthetic bridal items if empty."""
    global _catalog_seeded
    if _catalog_seeded:
        return
    table = get_table(CATALOG_TABLE_NAME)
    existing = table.scan(Limit=1)
    if existing.get("Count", 0) == 0:
        for item in SAMPLE_CATALOG:
            try:
                table.put_item(
                    Item=item,
                    ConditionExpression="attribute_not_exists(item_id)",
                )
            except ClientError as exc:
                if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                    raise
    _catalog_seeded = True


def fetch_catalog_map():
    """Return all catalog items as an ordered list and a dictionary keyed by item_id."""
    ensure_catalog_seeded()
    table = get_table(CATALOG_TABLE_NAME)
    response = table.scan()
    items = response.get("Items", [])
    while "LastEvaluatedKey" in response:
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
        items.extend(response.get("Items", []))
    items.sort(key=lambda x: x.get("item_id", ""))
    return items, {item["item_id"]: item for item in items}


# ---------------------------------------------------------------------------
# Security & Formatting Utilities
# ---------------------------------------------------------------------------
def get_csrf_token():
    """Get or create a per-session CSRF token."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


@app.before_request
def verify_csrf():
    """Verify CSRF tokens on every state-changing POST request."""
    if request.method == "POST":
        session_token = session.get("_csrf_token")
        form_token = request.form.get("csrf_token", "")
        if not session_token or not form_token or not hmac.compare_digest(
            session_token, form_token
        ):
            abort(403, description="Invalid or missing CSRF token. Please refresh and try again.")


def login_required(view_func):
    """Require an authenticated customer session."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("user_email"):
            flash("Please sign in to access your wishlist, cart, coupons, or checkout.", "warning")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapped


def utc_now_iso():
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def format_inr(amount):
    """Format a Decimal/numeric value into Indian Rupee text."""
    val = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if val == val.to_integral():
        return f"Rs. {int(val):,}"
    return f"Rs. {val:,.2f}"


app.jinja_env.filters["inr"] = format_inr


@app.context_processor
def inject_template_globals():
    """Provide user info, CSRF token, and nav counts to all templates."""
    user_email = session.get("user_email")
    wishlist_count = 0
    cart_count = 0
    if user_email:
        try:
            w_resp = get_table(WISHLIST_TABLE_NAME).query(
                KeyConditionExpression=Key("user_email").eq(user_email),
                Select="COUNT",
            )
            wishlist_count = w_resp.get("Count", 0)
            c_resp = get_table(CART_TABLE_NAME).query(
                KeyConditionExpression=Key("user_email").eq(user_email)
            )
            cart_count = sum(int(row.get("quantity", 1)) for row in c_resp.get("Items", []))
        except (ClientError, BotoCoreError) as exc:
            logger.warning("Failed to fetch nav counts: %s", exc)

    return {
        "csrf_token": get_csrf_token(),
        "current_user": {
            "email": user_email,
            "name": session.get("user_name"),
            "role": session.get("role"),
        }
        if user_email
        else None,
        "wishlist_count": wishlist_count,
        "cart_count": cart_count,
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/health")
def health():
    """Simple health check endpoint."""
    return {"status": "ok", "region": AWS_REGION}, 200


@app.route("/")
def index():
    """Explore the South Indian bridal jewelry collection and traditional stories."""
    selected_category = request.args.get("category", "All").strip()
    search_query = request.args.get("q", "").strip()

    try:
        all_items, _ = fetch_catalog_map()
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB catalog read failed: %s", exc)
        flash("Could not load catalog from DynamoDB. Check IAM role and table setup.", "danger")
        all_items = []

    categories = ["All"] + sorted({item["category"] for item in all_items})
    filtered_items = all_items
    if selected_category and selected_category != "All":
        filtered_items = [
            item for item in filtered_items if item.get("category") == selected_category
        ]
    if search_query:
        q_lower = search_query.lower()
        filtered_items = [
            item
            for item in filtered_items
            if q_lower in item.get("name", "").lower()
            or q_lower in item.get("traditional_origin", "").lower()
            or q_lower in item.get("design_story", "").lower()
            or q_lower in item.get("category", "").lower()
        ]

    return render_template(
        "index.html",
        items=filtered_items,
        categories=categories,
        selected_category=selected_category,
        search_query=search_query,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    """Customer sign-in and registration page."""
    if session.get("user_email"):
        return redirect(url_for("index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter both your email and password.", "danger")
            return render_template("login.html"), 400

        try:
            resp = get_table(USERS_TABLE_NAME).get_item(Key={"email": email})
            user = resp.get("Item")
        except (ClientError, BotoCoreError) as exc:
            logger.error("DynamoDB login error: %s", exc)
            flash("Login failed due to a database error. Please try again.", "danger")
            return render_template("login.html"), 500

        if not user or not check_password_hash(user.get("password_hash", ""), password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html"), 401

        csrf_token = get_csrf_token()
        session.clear()
        session["_csrf_token"] = csrf_token
        session["user_email"] = user["email"]
        session["user_name"] = user["full_name"]
        session["role"] = user.get("role", "customer")

        flash(f"Welcome back, {user['full_name']}!", "success")
        return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/register", methods=["POST"])
def register():
    """Register a new customer account in DynamoDB without allowing duplicate emails."""
    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if len(full_name) < 2 or len(full_name) > 80:
        flash("Please enter your full name (2 to 80 characters).", "danger")
        return render_template("login.html"), 400
    if not EMAIL_REGEX.match(email):
        flash("Please enter a valid email address.", "danger")
        return render_template("login.html"), 400
    if len(password) < 6:
        flash("Password must be at least 6 characters long.", "danger")
        return render_template("login.html"), 400

    user_item = {
        "email": email,
        "full_name": full_name,
        "password_hash": generate_password_hash(password),
        "role": "customer",
        "created_at": utc_now_iso(),
    }

    try:
        get_table(USERS_TABLE_NAME).put_item(
            Item=user_item,
            ConditionExpression="attribute_not_exists(email)",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            flash("An account with this email already exists. Please sign in.", "warning")
            return render_template("login.html"), 409
        logger.error("DynamoDB registration error: %s", exc)
        flash("Could not register account. Check DynamoDB configuration.", "danger")
        return render_template("login.html"), 500
    except BotoCoreError as exc:
        logger.error("BotoCore registration error: %s", exc)
        flash("Database connection error during registration.", "danger")
        return render_template("login.html"), 500

    csrf_token = get_csrf_token()
    session.clear()
    session["_csrf_token"] = csrf_token
    session["user_email"] = email
    session["user_name"] = full_name
    session["role"] = "customer"

    flash("Account created! Explore the bridal collection or take the heritage quiz.", "success")
    return redirect(url_for("index"))


@app.route("/logout", methods=["POST"])
def logout():
    """Sign the customer out and clear the session."""
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("index"))


@app.route("/quiz", methods=["GET", "POST"])
def quiz():
    """Heritage jewelry quiz that awards a 15% DynamoDB coupon when passed."""
    user_email = session.get("user_email")
    user_coupons = []

    if user_email:
        try:
            resp = get_table(COUPONS_TABLE_NAME).query(
                KeyConditionExpression=Key("user_email").eq(user_email)
            )
            user_coupons = sorted(
                resp.get("Items", []),
                key=lambda c: c.get("created_at", ""),
                reverse=True,
            )
        except (ClientError, BotoCoreError) as exc:
            logger.error("DynamoDB coupon fetch error: %s", exc)
            flash("Unable to load your saved coupons right now.", "danger")

    if request.method == "POST":
        if not user_email:
            flash("Please sign in first so we can save your earned coupon to your account.", "warning")
            return redirect(url_for("login"))

        score = 0
        for q in QUIZ_QUESTIONS:
            chosen = request.form.get(q["id"], "").strip()
            if chosen == q["answer"]:
                score += 1

        if score < 3:
            flash(
                f"You scored {score} out of {len(QUIZ_QUESTIONS)}. "
                "Score at least 3 to earn a 15% bridal discount coupon—explore the heritage notes and try again!",
                "warning",
            )
            return render_template(
                "quiz.html",
                questions=QUIZ_QUESTIONS,
                coupons=user_coupons,
                last_score=score,
            )

        active_coupons = [c for c in user_coupons if c.get("status") == "ACTIVE"]
        if active_coupons:
            existing_code = active_coupons[0]["coupon_code"]
            flash(
                f"Great score ({score}/{len(QUIZ_QUESTIONS)})! You already have an active coupon ({existing_code}). "
                "Use it at checkout before earning another.",
                "info",
            )
            return redirect(url_for("quiz"))

        coupon_code = f"BRIDAL15-{secrets.token_hex(3).upper()}"
        coupon_item = {
            "user_email": user_email,
            "coupon_code": coupon_code,
            "discount_percent": Decimal(str(COUPON_DISCOUNT_PERCENT)),
            "status": "ACTIVE",
            "quiz_score": Decimal(str(score)),
            "created_at": utc_now_iso(),
        }

        try:
            get_table(COUPONS_TABLE_NAME).put_item(
                Item=coupon_item,
                ConditionExpression="attribute_not_exists(coupon_code)",
            )
            flash(
                f"Congratulations! You scored {score}/{len(QUIZ_QUESTIONS)} and earned "
                f"15% off coupon {coupon_code}. Apply it in your Cart at checkout!",
                "success",
            )
        except (ClientError, BotoCoreError) as exc:
            logger.error("DynamoDB coupon save error: %s", exc)
            flash("Could not save your coupon. Please try again.", "danger")

        return redirect(url_for("quiz"))

    return render_template(
        "quiz.html",
        questions=QUIZ_QUESTIONS,
        coupons=user_coupons,
        last_score=None,
    )


@app.route("/wishlist")
@login_required
def wishlist():
    """View customer's saved bridal jewelry favourites."""
    user_email = session["user_email"]
    wishlist_items = []
    try:
        _, catalog_map = fetch_catalog_map()
        resp = get_table(WISHLIST_TABLE_NAME).query(
            KeyConditionExpression=Key("user_email").eq(user_email)
        )
        for row in resp.get("Items", []):
            product = catalog_map.get(row["item_id"])
            if product:
                wishlist_items.append(
                    {
                        **product,
                        "added_at": row.get("added_at", ""),
                    }
                )
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB wishlist read error: %s", exc)
        flash("Could not load your wishlist.", "danger")

    return render_template("wishlist.html", wishlist_items=wishlist_items)


@app.route("/wishlist/add", methods=["POST"])
@login_required
def add_to_wishlist():
    """Save a jewelry piece to the logged-in customer's wishlist."""
    user_email = session["user_email"]
    item_id = request.form.get("item_id", "").strip()

    try:
        _, catalog_map = fetch_catalog_map()
        if item_id not in catalog_map:
            flash("Selected jewelry item was not found.", "danger")
            return redirect(url_for("index"))

        get_table(WISHLIST_TABLE_NAME).put_item(
            Item={
                "user_email": user_email,
                "item_id": item_id,
                "added_at": utc_now_iso(),
            },
            ConditionExpression="attribute_not_exists(item_id)",
        )
        flash(f"Saved '{catalog_map[item_id]['name']}' to your wishlist.", "success")
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            flash("This piece is already in your wishlist.", "info")
        else:
            logger.error("DynamoDB wishlist add error: %s", exc)
            flash("Could not add item to wishlist.", "danger")
    except BotoCoreError as exc:
        logger.error("BotoCore wishlist add error: %s", exc)
        flash("Database error adding to wishlist.", "danger")

    return redirect(request.referrer or url_for("index"))


@app.route("/wishlist/remove", methods=["POST"])
@login_required
def remove_from_wishlist():
    """Remove an item from the customer's wishlist."""
    user_email = session["user_email"]
    item_id = request.form.get("item_id", "").strip()

    try:
        get_table(WISHLIST_TABLE_NAME).delete_item(
            Key={"user_email": user_email, "item_id": item_id}
        )
        flash("Removed item from your wishlist.", "info")
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB wishlist remove error: %s", exc)
        flash("Could not remove item from wishlist.", "danger")

    return redirect(url_for("wishlist"))


@app.route("/wishlist/move-to-cart", methods=["POST"])
@login_required
def move_wishlist_to_cart():
    """Move a wishlist item into the customer's cart."""
    user_email = session["user_email"]
    item_id = request.form.get("item_id", "").strip()

    try:
        _, catalog_map = fetch_catalog_map()
        if item_id not in catalog_map:
            flash("Jewelry item not found.", "danger")
            return redirect(url_for("wishlist"))

        _upsert_cart_item(user_email, item_id, delta=1)
        get_table(WISHLIST_TABLE_NAME).delete_item(
            Key={"user_email": user_email, "item_id": item_id}
        )
        flash(f"Moved '{catalog_map[item_id]['name']}' to your cart.", "success")
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB move-to-cart error: %s", exc)
        flash("Could not move item to cart.", "danger")

    return redirect(url_for("cart"))


def _upsert_cart_item(user_email, item_id, delta=1, absolute_qty=None):
    """Insert or update a cart row for the user with quantity clamped between 1 and 10."""
    cart_table = get_table(CART_TABLE_NAME)
    existing = cart_table.get_item(Key={"user_email": user_email, "item_id": item_id}).get("Item")
    current_qty = int(existing.get("quantity", 0)) if existing else 0
    new_qty = absolute_qty if absolute_qty is not None else current_qty + delta
    new_qty = max(1, min(10, new_qty))
    cart_table.put_item(
        Item={
            "user_email": user_email,
            "item_id": item_id,
            "quantity": Decimal(str(new_qty)),
            "updated_at": utc_now_iso(),
        }
    )


@app.route("/cart")
@login_required
def cart():
    """View cart, apply a quiz coupon, complete checkout, and review past orders."""
    user_email = session["user_email"]
    cart_items = []
    subtotal = Decimal("0")
    active_coupons = []
    orders = []

    try:
        _, catalog_map = fetch_catalog_map()
        cart_resp = get_table(CART_TABLE_NAME).query(
            KeyConditionExpression=Key("user_email").eq(user_email)
        )
        for row in cart_resp.get("Items", []):
            product = catalog_map.get(row["item_id"])
            if product:
                qty = int(row.get("quantity", 1))
                line_total = Decimal(str(product["price"])) * qty
                subtotal += line_total
                cart_items.append(
                    {
                        **product,
                        "quantity": qty,
                        "line_total": line_total,
                    }
                )

        coupon_resp = get_table(COUPONS_TABLE_NAME).query(
            KeyConditionExpression=Key("user_email").eq(user_email)
        )
        active_coupons = [
            c for c in coupon_resp.get("Items", []) if c.get("status") == "ACTIVE"
        ]

        order_resp = get_table(ORDERS_TABLE_NAME).query(
            KeyConditionExpression=Key("user_email").eq(user_email)
        )
        orders = sorted(
            order_resp.get("Items", []),
            key=lambda o: o.get("created_at", ""),
            reverse=True,
        )
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB cart load error: %s", exc)
        flash("Could not load cart or order history from DynamoDB.", "danger")

    return render_template(
        "cart.html",
        cart_items=cart_items,
        subtotal=subtotal,
        active_coupons=active_coupons,
        orders=orders,
    )


@app.route("/cart/add", methods=["POST"])
@login_required
def add_to_cart():
    """Add a jewelry piece to the customer's cart."""
    user_email = session["user_email"]
    item_id = request.form.get("item_id", "").strip()

    try:
        _, catalog_map = fetch_catalog_map()
        if item_id not in catalog_map:
            flash("Selected jewelry item was not found.", "danger")
            return redirect(url_for("index"))

        _upsert_cart_item(user_email, item_id, delta=1)
        flash(f"Added '{catalog_map[item_id]['name']}' to your cart.", "success")
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB cart add error: %s", exc)
        flash("Could not add item to cart.", "danger")

    return redirect(request.referrer or url_for("index"))


@app.route("/cart/update", methods=["POST"])
@login_required
def update_cart():
    """Update item quantity (1-10) or remove if 0."""
    user_email = session["user_email"]
    item_id = request.form.get("item_id", "").strip()
    qty_raw = request.form.get("quantity", "1").strip()

    try:
        qty = int(qty_raw)
    except ValueError:
        flash("Quantity must be a whole number.", "danger")
        return redirect(url_for("cart"))

    try:
        if qty <= 0:
            get_table(CART_TABLE_NAME).delete_item(
                Key={"user_email": user_email, "item_id": item_id}
            )
            flash("Item removed from cart.", "info")
        elif qty > 10:
            flash("Maximum quantity per bridal piece is 10.", "warning")
        else:
            _, catalog_map = fetch_catalog_map()
            if item_id not in catalog_map:
                flash("Item not found in catalog.", "danger")
                return redirect(url_for("cart"))
            _upsert_cart_item(user_email, item_id, absolute_qty=qty)
            flash("Cart quantity updated.", "success")
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB cart update error: %s", exc)
        flash("Could not update cart.", "danger")

    return redirect(url_for("cart"))


@app.route("/cart/remove", methods=["POST"])
@login_required
def remove_from_cart():
    """Remove an item from the customer's cart."""
    user_email = session["user_email"]
    item_id = request.form.get("item_id", "").strip()

    try:
        get_table(CART_TABLE_NAME).delete_item(
            Key={"user_email": user_email, "item_id": item_id}
        )
        flash("Removed item from cart.", "info")
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB cart remove error: %s", exc)
        flash("Could not remove item from cart.", "danger")

    return redirect(url_for("cart"))


@app.route("/checkout", methods=["POST"])
@login_required
def checkout():
    """Complete checkout using server-side catalog prices and optional single-use quiz coupon."""
    user_email = session["user_email"]
    shipping_name = request.form.get("shipping_name", "").strip()
    shipping_address = request.form.get("shipping_address", "").strip()
    coupon_code = request.form.get("coupon_code", "").strip().upper()

    if len(shipping_name) < 2 or len(shipping_address) < 5:
        flash("Please enter a valid recipient name and delivery address.", "danger")
        return redirect(url_for("cart"))

    try:
        _, catalog_map = fetch_catalog_map()
        cart_resp = get_table(CART_TABLE_NAME).query(
            KeyConditionExpression=Key("user_email").eq(user_email)
        )
        raw_cart_items = cart_resp.get("Items", [])
        if not raw_cart_items:
            flash("Your cart is empty. Add bridal jewelry before checking out.", "warning")
            return redirect(url_for("index"))

        order_items = []
        subtotal = Decimal("0")
        for row in raw_cart_items:
            product = catalog_map.get(row["item_id"])
            if not product:
                continue
            qty = int(row.get("quantity", 1))
            unit_price = Decimal(str(product["price"]))
            line_total = unit_price * qty
            subtotal += line_total
            order_items.append(
                {
                    "item_id": product["item_id"],
                    "name": product["name"],
                    "quantity": Decimal(str(qty)),
                    "unit_price": unit_price,
                    "line_total": line_total,
                }
            )

        if not order_items:
            flash("No valid items found in your cart.", "danger")
            return redirect(url_for("cart"))

        discount_amount = Decimal("0")
        applied_coupon = "NONE"

        if coupon_code:
            coupons_table = get_table(COUPONS_TABLE_NAME)
            coupon_resp = coupons_table.get_item(
                Key={"user_email": user_email, "coupon_code": coupon_code}
            )
            coupon = coupon_resp.get("Item")
            if not coupon:
                flash(
                    f"Coupon '{coupon_code}' was not found on your account.",
                    "danger",
                )
                return redirect(url_for("cart"))
            if coupon.get("status") != "ACTIVE":
                flash(
                    f"Coupon '{coupon_code}' has already been used.",
                    "danger",
                )
                return redirect(url_for("cart"))

            try:
                coupons_table.update_item(
                    Key={"user_email": user_email, "coupon_code": coupon_code},
                    UpdateExpression="SET #st = :used, used_at = :ts",
                    ConditionExpression="#st = :active",
                    ExpressionAttributeNames={"#st": "status"},
                    ExpressionAttributeValues={
                        ":used": "USED",
                        ":active": "ACTIVE",
                        ":ts": utc_now_iso(),
                    },
                )
            except ClientError as exc:
                if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                    flash("That coupon was already redeemed.", "danger")
                    return redirect(url_for("cart"))
                raise

            discount_pct = Decimal(str(coupon.get("discount_percent", COUPON_DISCOUNT_PERCENT)))
            discount_amount = (subtotal * discount_pct / Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            applied_coupon = coupon_code

        final_total = (subtotal - discount_amount).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        order_id = f"ORD-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

        order_record = {
            "user_email": user_email,
            "order_id": order_id,
            "shipping_name": shipping_name,
            "shipping_address": shipping_address,
            "items": order_items,
            "subtotal": subtotal,
            "coupon_code": applied_coupon,
            "discount_amount": discount_amount,
            "final_total": final_total,
            "status": "CONFIRMED",
            "created_at": utc_now_iso(),
        }

        try:
            get_table(ORDERS_TABLE_NAME).put_item(Item=order_record)
        except Exception:
            if applied_coupon != "NONE":
                get_table(COUPONS_TABLE_NAME).update_item(
                    Key={"user_email": user_email, "coupon_code": applied_coupon},
                    UpdateExpression="SET #st = :active REMOVE used_at",
                    ExpressionAttributeNames={"#st": "status"},
                    ExpressionAttributeValues={":active": "ACTIVE"},
                )
            raise

        cart_table = get_table(CART_TABLE_NAME)
        for row in raw_cart_items:
            cart_table.delete_item(
                Key={"user_email": user_email, "item_id": row["item_id"]}
            )

        flash(
            f"Order {order_id} confirmed! Final total: {format_inr(final_total)}"
            + (f" (saved {format_inr(discount_amount)} with {applied_coupon})." if applied_coupon != "NONE" else "."),
            "success",
        )
    except (ClientError, BotoCoreError) as exc:
        logger.error("DynamoDB checkout error: %s", exc)
        flash("Checkout failed due to a database error. Please try again.", "danger")

    return redirect(url_for("cart"))


# ---------------------------------------------------------------------------
# Error Handlers
# ---------------------------------------------------------------------------
@app.errorhandler(403)
def forbidden(_err):
    flash("Your session expired or the security token was invalid. Please try again.", "warning")
    if not session.get("user_email"):
        return render_template("login.html"), 403
    return redirect(url_for("index")), 403


@app.errorhandler(404)
def page_not_found(_err):
    return "<h2>404 Not Found</h2><p>Page does not exist. <a href='/'>Return to catalog</a></p>", 404


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=False)
