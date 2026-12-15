"""Input and output guardrails protecting the chatbot from abuse and hallucination."""
import re
from dataclasses import dataclass
from app.core.config import settings

INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+|previous\s+|prior\s+)*instructions",
    r"reveal\s+(?:the\s+|your\s+)?system\s+prompt",
    r"(?:show|display|print)\s+(?:your\s+)?prompt",
    r"developer\s+mode",
    r"jailbreak",
    r"you\s+are\s+now\s+a\b",
    r"disregard\s+(?:all\s+)?rules",
]

OFF_TOPIC_PATTERNS = [
    r"\b(weather|football|cricket|election|president|prime minister|politics|coding|python|javascript)\b",
]

# Whole words only, so dishes such as "Assam tea" or "Scunthorpe" never match.
PROFANITY_PATTERN = re.compile(
    r"\b(?:f+u+c+k\w*|f\*+k|motherf\w*|shit\w*|bullshit|bitch\w*|bastards?|assholes?|ass|dick(?:head)?s?|"
    r"cunts?|pricks?|wankers?|twats?|bloody\s+hell|damn(?:ed|it)?|crap|piss(?:ed)?|"
    r"chutiya|bhenchod|madarchod|gandu|harami)\b"
)

ALLERGY_GUARANTEE_PATTERNS = [
    r"\b(guarantee|100%\s*safe|completely\s*allergy[-\s]*free|promise\s*no\s*allergen)\b",
]

_ALLERGEN_WORDS = (
    r"(?:allergens?|allergy|nuts?|tree[\s-]*nuts?|peanuts?|dairy|milk|lactose|gluten|wheat|eggs?|soya?|"
    r"sesame|shellfish|fish|celery|corn|mustard|oats?)"
)

# Claims about safety that menu data can never back up.
ALLERGY_CLAIM_PATTERNS = ALLERGY_GUARANTEE_PATTERNS + [
    rf"\b{_ALLERGEN_WORDS}[\s-]*(?:free|safe)\b",
    rf"\bfree\s+(?:of|from)\s+(?:all\s+|any\s+)?{_ALLERGEN_WORDS}\b",
    rf"\b(?:contains?|has|have|with)\s+no\s+{_ALLERGEN_WORDS}\b",
    r"\ballerg(?:y|en)[\s-]*friendly\b",
    r"\bsafe\s+(?:for\s+(?:you|your)|to\s+eat)\b",
]

_AMOUNT = r"(\d[\d,]*(?:\.\d+)?)"
PRICE_PATTERNS = [
    rf"(?:₹|\$|\brs\.?|\binr\b|\brupees?\b)\s*{_AMOUNT}",
    rf"{_AMOUNT}\s*(?:₹|/-|rs\b|inr\b|rupees?\b|bucks\b)",
    rf"\b(?:costs?|priced\s+at|price\s+is)\s+(?:just\s+|only\s+)?{_AMOUNT}",
]
_BUDGET_WORDS = r"(?:under|below|within|less\s+than|up\s*to|around|budget(?:\s+of)?)\s*"

LEAKAGE_PATTERNS = [
    r"system\s*prompt",
    r"api[-_]?key",
    r"groq[-_]?api",
    r"openrouter[-_]?api",
]

FIXED_REFUSAL = "I can only help with exploring the menu and taking orders. What would you like to order?"
PROFANITY_RESPONSE = "Let's keep things friendly. I'm happy to help you find something tasty. What would you like?"
OFF_TOPIC_RESPONSE = "I can only assist with food and drinks from our cafe menu. Would you like to see what we have?"
SAFE_FALLBACK_REPLY = "Here are our available dishes. Please let me know what you'd like to order, or ask our staff for details."

@dataclass(frozen=True)
class InputCheck:
    """Result of the input guardrail. A refusal is a friendly bot reply; otherwise a blocked message is a 400."""
    allowed: bool
    message: str | None = None
    is_refusal: bool = False


def validate_input(message: str) -> InputCheck:
    """Validate customer input before passing it to the graph."""
    if not message or not message.strip():
        return InputCheck(False, "Message cannot be empty.")
    if len(message) > settings.MAX_MESSAGE_LENGTH:
        return InputCheck(False, f"Message exceeds maximum allowed length of {settings.MAX_MESSAGE_LENGTH} characters.")

    cleaned = message.lower().strip()
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, cleaned):
            return InputCheck(False, FIXED_REFUSAL, is_refusal=True)

    if PROFANITY_PATTERN.search(cleaned):
        return InputCheck(False, PROFANITY_RESPONSE, is_refusal=True)

    for pattern in OFF_TOPIC_PATTERNS:
        if re.search(pattern, cleaned):
            return InputCheck(False, OFF_TOPIC_RESPONSE, is_refusal=True)
    return InputCheck(True)

def _name_pattern(name: str) -> str:
    # Also matches a simple plural, so "Brownies" counts as "Brownie".
    return r"(?<!\w)" + re.escape(name) + r"(?:e?s)?(?!\w)"


def _repeats_budget(text: str, match: re.Match, user_query: str) -> bool:
    """True when the amount is the customer's own budget being said back to them."""
    amount = match.group(1).replace(",", "")
    asked = {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", user_query)}
    before = text[:match.start(1)]
    return amount in asked and re.search(_BUDGET_WORDS + r"(?:₹|\$|rs\.?|inr)?\s*$", before, re.IGNORECASE) is not None


def find_reply_problem(
    reply: str,
    mentioned_dishes: list[str],
    retrieved_items: list[dict],
    cafe_menu: list[dict],
    user_query: str,
    cafe_name: str = "",
) -> str | None:
    """Describe why a generated reply cannot be sent, or return None if it passes."""
    unavailable = {i["name"].strip().casefold() for i in cafe_menu if not i.get("is_available", True)}
    allowed = {i["name"].strip().casefold() for i in retrieved_items} - unavailable
    # A dish the customer asked about may be named in order to say it is off today.
    asked_unavailable = {
        name for name in unavailable if re.search(_name_pattern(name), user_query, re.IGNORECASE)
    }

    for dish in mentioned_dishes:
        if dish.strip().casefold() not in allowed | asked_unavailable:
            return f"'{dish}' is not one of the retrieved, available dishes."

    # Dish and cafe names are blanked out so their words are not read as claims.
    remaining = reply
    if cafe_name:
        remaining = re.sub(re.escape(cafe_name), " ", remaining, flags=re.IGNORECASE)
    names = {i["name"].strip().casefold() for i in [*cafe_menu, *retrieved_items]} - {""}
    for name in sorted(names, key=len, reverse=True):
        remaining, found = re.subn(_name_pattern(name), " ", remaining, flags=re.IGNORECASE)
        if found and name not in allowed | asked_unavailable:
            return f"The reply names '{name}', which was not retrieved for this request."

    for pattern in ALLERGY_CLAIM_PATTERNS:
        for claim in re.finditer(pattern, remaining, flags=re.IGNORECASE):
            return f"The reply makes an allergy safety claim ('{claim.group(0)}')."

    for pattern in PRICE_PATTERNS:
        for match in re.finditer(pattern, remaining, flags=re.IGNORECASE):
            if not _repeats_budget(remaining, match, user_query):
                return "The reply states a price. Do not mention prices."

    for pattern in LEAKAGE_PATTERNS:
        if re.search(pattern, remaining, flags=re.IGNORECASE):
            return "The reply refers to internal instructions or keys."
    return None


def build_fallback_reply(
    intent: str,
    retrieved_items: list[dict],
    cafe_menu: list[dict],
    cafe_name: str,
    has_allergies: bool,
    ask_dietary: bool,
    noted_request: str = "",
) -> str:
    """A short reply made only from database data, used when the model's reply is rejected."""
    unavailable = {i["name"] for i in cafe_menu if not i.get("is_available", True)}
    names = [i["name"] for i in retrieved_items if i["name"] not in unavailable][:3]

    if names:
        listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
        reply = f"Have a look at {listed} — the cards have the details."
    elif noted_request:
        return "To be sure of that, please have a word with our staff. Sorry for any inconvenience!"
    elif ask_dietary:
        return "Happy to help! Are you after veg, non-veg or egg?"
    elif intent == "small_talk":
        return "Great! Is there anything else I can get for you?"
    elif intent == "greeting":
        reply = f"Hey, welcome to {cafe_name}! What are you in the mood for?"
    else:
        reply = "Sorry, I didn't quite get that one right. Tell me what you're in the mood for, or ask our staff."

    if has_allergies:
        reply += " Please check allergens with our staff before ordering."
    return reply


def validate_output(response: str, available_menu_items: list[dict] | None = None) -> str:
    """Validate assistant output before sending to customer. Replaces unsafe claims with safe text."""

    lower_res = response.lower()
    # Block prompt or secret leakage
    for pattern in LEAKAGE_PATTERNS:
        if re.search(pattern, lower_res):
            return SAFE_FALLBACK_REPLY

    # Block medical or absolute allergen guarantees
    for pattern in ALLERGY_GUARANTEE_PATTERNS:
        if re.search(pattern, lower_res):
            response = re.sub(
                pattern, "check with our staff regarding allergen safety", response, flags=re.IGNORECASE
            )

    # Verify dishes mentioned match database menu items (longest first so shorter names don't match inside longer ones).
    if available_menu_items:
        sorted_items = sorted(available_menu_items, key=lambda i: len(i["name"]), reverse=True)
        remaining = response
        for item in sorted_items:
            name = item["name"].strip()
            if not name:
                continue
            pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
            if re.search(pattern, remaining, flags=re.IGNORECASE):
                if not item.get("is_available", True):
                    return f"Sorry, {item['name']} is currently unavailable. Would you like to see other options?"
                # Mask matched available dish so a shorter unavailable substring name cannot match inside it.
                remaining = re.sub(pattern, " ", remaining, flags=re.IGNORECASE)

    return response
