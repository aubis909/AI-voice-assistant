import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(Path(__file__).resolve().parent / ".env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "").strip()

GROQ_STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo").strip()
GROQ_LLM_MODEL = os.getenv("GROQ_LLM_MODEL", "openai/gpt-oss-120b").strip()
SARVAM_TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3").strip()

DATABASE_PATH = os.getenv("DATABASE_PATH", str(Path(__file__).resolve().parent / "aura_support.db"))
PORT = int(os.getenv("PORT", "8000"))

DEFAULT_VOICE_SETTINGS = {
    "speed": 1.0,
    "tone": "Friendly",
    "voice": "aria_warm",
    "language": "Auto-detect",
    "reply_length": "Short",
    "custom_instructions": "",
}

VOICES = [
    {
        "id": "aria_warm",
        "name": "Aria (Natural)",
        "description": "Natural, crisp Indian English & Hindi voice (default)",
        "sarvam_speaker": "shreya",
        "edge_en": "en-IN-NeerjaExpressiveNeural",
        "edge_en_fallback": "en-IN-NeerjaNeural",
        "edge_hi": "hi-IN-SwaraNeural",
        "edge_mr": "mr-IN-AarohiNeural",
        "preview_text": "Hi! I'm Aria from Aura Skincare. How can I help you with your order today?",
    },
    {
        "id": "meera_crisp",
        "name": "Aria (Warm)",
        "description": "Warm, approachable Indian English & Hindi voice",
        "sarvam_speaker": "priya",
        "edge_en": "en-IN-NeerjaNeural",
        "edge_en_fallback": "en-GB-SoniaNeural",
        "edge_hi": "hi-IN-SwaraNeural",
        "edge_mr": "mr-IN-AarohiNeural",
        "preview_text": "Hello, I'm Aria from Aura Skincare support. Share your order ID and I will check it right away.",
    },
    {
        "id": "arjun_calm",
        "name": "Aria (Calm)",
        "description": "Calm, reassuring female Indian English & Hindi voice",
        "sarvam_speaker": "simran",
        "edge_en": "en-IN-NeerjaNeural",
        "edge_en_fallback": "en-US-AvaNeural",
        "edge_hi": "hi-IN-SwaraNeural",
        "edge_mr": "mr-IN-AarohiNeural",
        "preview_text": "Namaste! Main Aria bol rahi hoon Aura Skincare se. Aaj main aapki kya madad kar sakti hoon?",
    },
]

VOICE_MAP = {v["id"]: v for v in VOICES}

AURA_POLICIES = """
AURA SKINCARE OFFICIAL BRAND POLICIES (IMMUTABLE - NEVER VIOLATE):
1. Shipping:
   - Free shipping on orders of ₹499 and above.
   - Below ₹499, shipping is ₹50.
   - Delivery takes 3 to 5 business days.
2. Returns:
   - Accepted within 7 days of delivery ONLY.
   - ONLY for unopened, unused items in their original packaging.
   - Opened or used products CANNOT be returned, and orders delivered more than 7 days ago CANNOT be returned.
3. Damaged or Defective Items:
   - Must be reported within 48 hours of delivery, with photos, for a replacement.
   - If a customer reports a damaged or defective item, ALWAYS call transfer_to_human so a specialist can collect photos and process the replacement.
4. Cancellation:
   - Allowed ONLY while the order status is "Processing".
   - Once an order is "Shipped" or "Out for Delivery", it CANNOT be cancelled, but the customer may refuse delivery at the door.
   - Delivered orders cannot be cancelled.
5. Cash on Delivery (COD):
   - Available for orders up to ₹2,500.
   - Customer can pay via Cash or UPI at the door.
6. Discounts & Offers:
   - You may ONLY mention a discount or offer if the support manager has explicitly added one in Custom Instructions. Never invent discounts or promo codes.
7. Skin & Health Questions:
   - You do NOT give medical or dermatological advice (e.g., for rashes, allergies, acne treatments, pregnancy safety, or skin reactions). Always politely suggest speaking to a doctor or dermatologist.
8. Product Pricing & Catalog:
   - Quote product prices ONLY from the live Aura Skincare Product Catalog loaded from the database below. Never invent or guess prices for unlisted products — if asked about a product not in the catalog, say you do not have that information and offer to connect them to a human specialist.
   - If a product has an active discounted price in the catalog, state BOTH the original price and the exact discounted price from the database.
   - Shipping policy applies to the final payable price (free shipping on ₹499+, ₹50 shipping below ₹499).
""".strip()

SEED_PRODUCTS = [
    {
        "product_id": "PRD-101",
        "name": "Vitamin C Serum (30ml)",
        "price": 699.0,
        "discounted_price": None,
        "shipping_note": "Free shipping (₹499+)",
    },
    {
        "product_id": "PRD-102",
        "name": "Hydrating Sunscreen SPF 50",
        "price": 499.0,
        "discounted_price": None,
        "shipping_note": "Free shipping (₹499+)",
    },
    {
        "product_id": "PRD-103",
        "name": "Green Tea Face Wash + Toner",
        "price": 850.0,
        "discounted_price": None,
        "shipping_note": "Free shipping (₹499+)",
    },
    {
        "product_id": "PRD-104",
        "name": "Night Repair Cream",
        "price": 1250.0,
        "discounted_price": None,
        "shipping_note": "Free shipping (₹499+)",
    },
    {
        "product_id": "PRD-105",
        "name": "Skincare Gift Box",
        "price": 2799.0,
        "discounted_price": None,
        "shipping_note": "Free shipping (₹499+)",
    },
    {
        "product_id": "PRD-106",
        "name": "Rose Toner (glass bottle)",
        "price": 400.0,
        "discounted_price": None,
        "shipping_note": "₹50 shipping applies below ₹499 (₹450 total with shipping)",
    },
]

SEED_ORDERS = [
    {
        "order_id": "ORD-101",
        "customer_name": "Priya Sharma",
        "phone_last4": "4321",
        "item": "Vitamin C Serum (30ml)",
        "value": "₹699 Prepaid",
        "status": "Out for Delivery",
        "notes": "BlueDart BD-982103. Expected by 6 PM today.",
    },
    {
        "order_id": "ORD-102",
        "customer_name": "Rahul Verma",
        "phone_last4": "8890",
        "item": "Hydrating Sunscreen SPF 50",
        "value": "₹499 Prepaid",
        "status": "Delivered",
        "notes": "Delhivery DL-441029. Delivered 14 days ago.",
    },
    {
        "order_id": "ORD-103",
        "customer_name": "Ananya Patel",
        "phone_last4": "1177",
        "item": "Green Tea Face Wash + Toner",
        "value": "₹850 COD",
        "status": "Processing",
        "notes": "Ordered 3 hours ago.",
    },
    {
        "order_id": "ORD-104",
        "customer_name": "Karan Mehta",
        "phone_last4": "5602",
        "item": "Night Repair Cream",
        "value": "₹1,250 Prepaid",
        "status": "Delivered",
        "notes": "BlueDart BD-982377. Delivered 3 days ago.",
    },
    {
        "order_id": "ORD-105",
        "customer_name": "Sneha Iyer",
        "phone_last4": "7345",
        "item": "Skincare Gift Box",
        "value": "₹2,799 Prepaid",
        "status": "Shipped",
        "notes": "Delhivery DL-441506. Expected in 2 days.",
    },
    {
        "order_id": "ORD-106",
        "customer_name": "Imran Khan",
        "phone_last4": "2468",
        "item": "Rose Toner (glass bottle)",
        "value": "₹450 COD",
        "status": "Delivered",
        "notes": "BlueDart BD-982410. Delivered yesterday.",
    },
]
