import base64
import hashlib
import hmac
import json
import os
import sqlite3
import time
from functools import wraps
from flask import Flask, jsonify, render_template, request

from models import (
    AnalyticsRepository,
    CategoryRepository,
    CommentRepository,
    PriceEntryRepository,
    UserRepository,
    init_db,
)

app = Flask(__name__)
SECRET_KEY = "pricepulse-dev-secret-change-in-prod"

init_db()


# --- BEZBEDNOST: PASSWORD + SALT i STATELESS JWT ---
def hash_password(password: str, salt: str = None):
    if salt is None:
        salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), 100_000
    )
    return dk.hex(), salt


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_jwt(user_id: int, username: str, role: str = "user") -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url(json.dumps({
        "user_id": user_id,
        "username": username,
        "role": role,
        "exp": int(time.time()) + 3600,
    }).encode())
    sig = _b64url(
        hmac.new(SECRET_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    )
    return f"{header}.{payload}.{sig}"


def verify_jwt(token: str):
    try:
        header, payload, sig = token.split(".")
        expected = _b64url(
            hmac.new(SECRET_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_b64url_decode(payload).decode())
        if data.get("exp", 0) < time.time():
            return None
        data.setdefault("role", "user")
        return data
    except Exception:
        return None


# --- DESIGN PATTERN: DECORATOR (Auth Middleware / Interceptor) ---
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header"}), 401
        token = auth_header.split(" ", 1)[1]
        user_data = verify_jwt(token)
        if not user_data:
            return jsonify({"error": "Invalid or expired token"}), 401
        return f(user_data, *args, **kwargs)
    return decorated


def can_modify(current_user, owner_id):
    return (
        current_user["user_id"] == owner_id
        or current_user.get("role") in ("moderator", "admin")
    )


# CORS zaglavlja za razdvojeni frontend (Vercel / FAMNIT)
@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    return response


# --- POMOCNA VALIDACIJA ZA CENE ---
def parse_price_payload(data):
    product_name = (data.get("product_name") or "").strip()
    store_name = (data.get("store_name") or "").strip()
    city = (data.get("city") or "").strip()
    currency = (data.get("currency") or "EUR").strip().upper()[:5]

    try:
        category_id = int(data.get("category_id"))
        price = round(float(data.get("price")), 2)
    except (TypeError, ValueError):
        return None, "Valid category_id and numeric price are required"

    if not product_name or not store_name or not city:
        return None, "product_name, store_name, and city are required"
    if price <= 0:
        return None, "price must be greater than 0"
    if not CategoryRepository.get_by_id(category_id):
        return None, "Selected category does not exist"

    return {
        "category_id": category_id,
        "product_name": product_name,
        "store_name": store_name,
        "city": city,
        "price": price,
        "currency": currency or "EUR",
    }, None


# --- RUTE: FRONTEND i AUTH ---
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not username or not email or len(password) < 6:
        return jsonify({"error": "Username, email, and password (min 6 chars) are required"}), 400

    pw_hash, salt = hash_password(password)
    try:
        UserRepository.create(username, email, pw_hash, salt)
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username or email already exists"}), 409

    return jsonify({"message": "User registered successfully", "username": username}), 201


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    user = UserRepository.get_by_username(username)
    if not user:
        return jsonify({"error": "Invalid credentials"}), 401

    computed_hash, _ = hash_password(password, user["salt"])
    if not hmac.compare_digest(computed_hash, user["password_hash"]):
        return jsonify({"error": "Invalid credentials"}), 401

    token = create_jwt(user["user_id"], user["username"], user["role"])
    return jsonify({
        "message": "Login successful",
        "token": token,
        "username": user["username"],
        "role": user["role"],
        "user_id": user["user_id"],
    }), 200


@app.route("/api/me", methods=["GET"])
@token_required
def get_profile(current_user):
    user = UserRepository.get_public_by_id(current_user["user_id"])
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify(user), 200


# --- RUTE: KATEGORIJE ---
@app.route("/api/categories", methods=["GET"])
def list_categories():
    return jsonify(CategoryRepository.get_all()), 200


# --- RUTE: CENE (CRUD + FILTERI) ---
@app.route("/api/prices", methods=["GET"])
def list_prices():
    raw_cat = request.args.get("category_id")
    category_id = None
    if raw_cat:
        try:
            category_id = int(raw_cat)
        except ValueError:
            return jsonify({"error": "category_id must be an integer"}), 400

    city = (request.args.get("city") or "").strip() or None
    store = (request.args.get("store") or "").strip() or None
    search = (request.args.get("q") or "").strip() or None

    entries = PriceEntryRepository.get_all(
        category_id=category_id, city=city, store=store, search=search
    )
    return jsonify(entries), 200


@app.route("/api/prices/<int:entry_id>", methods=["GET"])
def get_price(entry_id):
    entry = PriceEntryRepository.get_by_id(entry_id)
    if not entry:
        return jsonify({"error": "Price entry not found"}), 404
    return jsonify(entry), 200


@app.route("/api/prices", methods=["POST"])
@token_required
def create_price(current_user):
    data = request.get_json(silent=True) or {}
    parsed, err = parse_price_payload(data)
    if err:
        return jsonify({"error": err}), 400

    entry_id = PriceEntryRepository.create(
        user_id=current_user["user_id"], **parsed
    )
    created = PriceEntryRepository.get_by_id(entry_id)
    return jsonify(created), 201


@app.route("/api/prices/<int:entry_id>", methods=["PUT"])
@token_required
def update_price(current_user, entry_id):
    entry = PriceEntryRepository.get_by_id(entry_id)
    if not entry:
        return jsonify({"error": "Price entry not found"}), 404
    if not can_modify(current_user, entry["user_id"]):
        return jsonify({"error": "Forbidden: you can only edit your own entries"}), 403

    data = request.get_json(silent=True) or {}
    parsed, err = parse_price_payload(data)
    if err:
        return jsonify({"error": err}), 400

    PriceEntryRepository.update(entry_id=entry_id, **parsed)
    return jsonify(PriceEntryRepository.get_by_id(entry_id)), 200


@app.route("/api/prices/<int:entry_id>", methods=["DELETE"])
@token_required
def delete_price(current_user, entry_id):
    entry = PriceEntryRepository.get_by_id(entry_id)
    if not entry:
        return jsonify({"error": "Price entry not found"}), 404
    if not can_modify(current_user, entry["user_id"]):
        return jsonify({"error": "Forbidden: you can only delete your own entries"}), 403

    PriceEntryRepository.delete(entry_id)
    return jsonify({"message": "Price entry deleted", "entry_id": entry_id}), 200


# --- RUTE: KOMENTARI ---
@app.route("/api/prices/<int:entry_id>/comments", methods=["GET"])
def list_comments(entry_id):
    if not PriceEntryRepository.get_by_id(entry_id):
        return jsonify({"error": "Price entry not found"}), 404
    return jsonify(CommentRepository.get_by_entry(entry_id)), 200


@app.route("/api/prices/<int:entry_id>/comments", methods=["POST"])
@token_required
def create_comment(current_user, entry_id):
    if not PriceEntryRepository.get_by_id(entry_id):
        return jsonify({"error": "Price entry not found"}), 404

    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content:
        return jsonify({"error": "Comment content cannot be empty"}), 400

    comment_id = CommentRepository.create(entry_id, current_user["user_id"], content)
    return jsonify({
        "comment_id": comment_id,
        "entry_id": entry_id,
        "user_id": current_user["user_id"],
        "username": current_user["username"],
        "content": content,
    }), 201


@app.route("/api/comments/<int:comment_id>", methods=["DELETE"])
@token_required
def delete_comment(current_user, comment_id):
    comment = CommentRepository.get_by_id(comment_id)
    if not comment:
        return jsonify({"error": "Comment not found"}), 404
    if not can_modify(current_user, comment["user_id"]):
        return jsonify({"error": "Forbidden: cannot delete this comment"}), 403

    CommentRepository.delete(comment_id)
    return jsonify({"message": "Comment deleted", "comment_id": comment_id}), 200


# --- RUTE: ANALITIKA (SQL AGREGACIJE) ---
@app.route("/api/analytics", methods=["GET"])
def get_analytics():
    raw_cat = request.args.get("category_id")
    category_id = None
    if raw_cat:
        try:
            category_id = int(raw_cat)
        except ValueError:
            return jsonify({"error": "category_id must be an integer"}), 400

    city = (request.args.get("city") or "").strip() or None
    summary = AnalyticsRepository.get_summary(city=city, category_id=category_id)
    return jsonify(summary), 200