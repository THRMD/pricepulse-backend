from flask_app import hash_password
from models import (
    CategoryRepository,
    CommentRepository,
    PriceEntryRepository,
    UserRepository,
    init_db,
)


def seed():
    init_db()

    # 1. Demo korisnici (ne dira postojeci nalog test1)
    demo_users = [
        ("moderator", "mod@pricepulse.si", "mod1234", "moderator"),
        ("student_kp", "student@upr.si", "student123", "user"),
    ]
    user_ids = {}
    for username, email, raw_pw, role in demo_users:
        existing = UserRepository.get_by_username(username)
        if existing:
            user_ids[username] = existing["user_id"]
        else:
            pw_hash, salt = hash_password(raw_pw)
            user_ids[username] = UserRepository.create(username, email, pw_hash, salt, role=role)

    # 2. Ako vec postoje unosi, ne dupliraj podatke
    if PriceEntryRepository.get_all():
        print("Database already contains price entries. Skipping seed.")
        return

    categories = {c["name"]: c["category_id"] for c in CategoryRepository.get_all()}
    u_student = user_ids["student_kp"]
    u_mod = user_ids["moderator"]

    sample_entries = [
        # Groceries - Koper vs Ljubljana
        (u_student, categories["Groceries"], "Fresh Milk 1L", "Hofer", "Koper", 1.19),
        (u_student, categories["Groceries"], "Fresh Milk 1L", "Mercator", "Koper", 1.39),
        (u_mod, categories["Groceries"], "Fresh Milk 1L", "Lidl", "Ljubljana", 1.15),
        (u_mod, categories["Groceries"], "Fresh Milk 1L", "Spar", "Ljubljana", 1.35),
        (u_student, categories["Groceries"], "White Bread 500g", "Lidl", "Koper", 1.29),
        (u_mod, categories["Groceries"], "White Bread 500g", "Mercator", "Ljubljana", 1.59),
        (u_student, categories["Groceries"], "Free-Range Eggs (10 pcs)", "Spar", "Koper", 2.99),
        (u_mod, categories["Groceries"], "Free-Range Eggs (10 pcs)", "Hofer", "Ljubljana", 2.69),
        # Coffee & Dining
        (u_student, categories["Coffee & Dining"], "Espresso", "Caffe Loggia", "Koper", 1.80),
        (u_student, categories["Coffee & Dining"], "Espresso", "Kapitanija", "Koper", 2.10),
        (u_mod, categories["Coffee & Dining"], "Espresso", "Cacao", "Ljubljana", 2.30),
        (u_mod, categories["Coffee & Dining"], "Espresso", "Zvezda", "Ljubljana", 2.50),
        (u_student, categories["Coffee & Dining"], "Student Meal Co-pay", "Pizzeria Atrij", "Koper", 4.50),
        (u_mod, categories["Coffee & Dining"], "Student Meal Co-pay", "Foculus", "Ljubljana", 5.20),
        # Rent & Utilities
        (u_student, categories["Rent & Utilities"], "Private Student Room (Monthly)", "Private Landlord", "Koper", 350.00),
        (u_student, categories["Rent & Utilities"], "Shared Apartment Room (Monthly)", "Private Landlord", "Koper", 290.00),
        (u_mod, categories["Rent & Utilities"], "Private Student Room (Monthly)", "Private Landlord", "Ljubljana", 440.00),
        (u_mod, categories["Rent & Utilities"], "Shared Apartment Room (Monthly)", "Private Landlord", "Ljubljana", 380.00),
        # Transport
        (u_student, categories["Transport"], "Monthly Student IJPP Pass", "Arriva / IJPP", "Koper", 25.00),
        (u_mod, categories["Transport"], "Single City Bus Ride", "LPP", "Ljubljana", 1.30),
    ]

    first_entry_id = None
    for uid, cid, prod, store, city, price in sample_entries:
        eid = PriceEntryRepository.create(uid, cid, prod, store, city, price, "EUR")
        if first_entry_id is None:
            first_entry_id = eid

    if first_entry_id:
        CommentRepository.create(first_entry_id, u_mod, "Verified in store this week — price is still accurate.")
        CommentRepository.create(first_entry_id, u_student, "Cheaper than the nearby supermarket by 20 cents.")

    print(f"Seeded {len(sample_entries)} price entries successfully.")


if __name__ == "__main__":
    seed()