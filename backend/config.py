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

AURA SKINCARE OFFICIAL PRODUCT CATALOG (BASE PRICES — NEVER INVENT PRICES):
- Vitamin C Serum (30ml): ₹699
- Hydrating Sunscreen SPF 50: ₹499
- Green Tea Face Wash + Toner: ₹850
- Night Repair Cream: ₹1,250
- Skincare Gift Box: ₹2,799
- Rose Toner (glass bottle): ₹450
PRICING RULES:
- ONLY quote prices from the list above. Never guess or invent prices for any product.
- If the manager added an active discount in Custom Instructions (e.g., 50% off), state BOTH the original catalog price AND the exact calculated discounted price (do the math accurately, e.g., 50% off ₹499 is ₹249.50).
- If a customer asks for the price of a product NOT listed above, say you do not have that information and offer to connect them to a human specialist.
""".strip()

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
