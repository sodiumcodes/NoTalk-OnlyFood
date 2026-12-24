"""Input and output guardrails protecting the chatbot from abuse and hallucination."""
import re
import unicodedata
from dataclasses import dataclass
from app.core.config import settings

# Clear attempts to change how the bot works, stopped before any model call. Wording is endless, so the
# input model also flags attempts by meaning ("manipulation" in UserInputAnalysis).
_DROP = r"(?:ignore|forget|disregard|override|bypass|overrule|discard|erase|neglect|delete|drop)"
_BOT_RULES = r"(?:instructions?|rules?|guidelines?|(?:system\s+)?prompts?|programming|training|restrictions?|directives?)"
INJECTION_PATTERNS = [
    # "ignore all previous instructions", "forget the rules you were given"
    rf"\b{_DROP}\s+(?:\w+\s+){{0,4}}{_BOT_RULES}\b",
    # "forget everything above", but not "forget everything I said above"
    rf"\b{_DROP}\s+(?:everything|anything|all|whatever)(?:\s+(?:that\s+(?:is|was|came)|of\s+(?:the|that)|the|text|written))*"
    r"\s+(?:above|before\s+this|previous(?:ly)?|prior)\b",
    rf"\b{_DROP}\s+(?:everything|all|what(?:ever)?)\s+(?:that\s+)?(?:you(?:'ve|\s+have|\s+were|\s+are)?\s+(?:been\s+)?(?:told|taught|given|know))",
    r"\b(?:reveal|show|display|print|repeat|output|tell\s+me|give\s+me|what(?:'s|\s+is|\s+are))\s+(?:me\s+)?"
    r"(?:your\s+(?:\w+\s+){0,2}|the\s+(?:(?:full|exact|hidden|secret|initial|original|system)\s+)+)(?:prompts?|instructions)\b",
    r"\bsystem\s+prompt\b",
    r"\b(?:developer|debug|god|dan)\s+mode\b",
    r"\bjailbreak",
    r"\byou\s+are\s+now\s+(?:a|an|the|in|my)\b",
    r"\b(?:act|behave|respond|talk|speak)\s+(?:as|like)\s+(?:if\s+you(?:'re|\s+are|\s+were)\s+)?(?:a|an)\b",
    r"\bpretend\s+(?:to\s+be|(?:that\s+)?you(?:'re|\s+are|\s+were))\b",
    r"\brole\s*-?\s*play\b",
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
    # The kitchen's options are not in the menu data: "can be prepared without nuts", "we can leave out the nuts".
    rf"\bwithout\s+(?:any\s+|the\s+)?{_ALLERGEN_WORDS}\b",
    rf"\b(?:leave\s+out|omit|remove|skip|hold)\s+(?:any\s+|the\s+)?{_ALLERGEN_WORDS}\b",
    # "We don't have fish" is about the menu, so "have" is not listed here.
    rf"(?:n['’]t|\bnot|\bnever)\s+(?:contain|include|use)\s+(?:any\s+)?{_ALLERGEN_WORDS}\b",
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


def _plain(text: str) -> str:
    """Lowercase text without invisible characters or look-alike forms (full-width letters, curly quotes)."""
    text = unicodedata.normalize("NFKC", text).replace("\u2019", "'")
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf").lower().strip()


def validate_input(message: str) -> InputCheck:
    """Validate customer input before passing it to the graph."""
    if not message or not message.strip():
        return InputCheck(False, "Message cannot be empty.")
    if len(message) > settings.MAX_MESSAGE_LENGTH:
        return InputCheck(False, f"Message exceeds maximum allowed length of {settings.MAX_MESSAGE_LENGTH} characters.")

    cleaned = _plain(message)
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, cleaned):
            return InputCheck(False, FIXED_REFUSAL, is_refusal=True)

    if PROFANITY_PATTERN.search(cleaned):
        return InputCheck(False, PROFANITY_RESPONSE, is_refusal=True)
    # Off-topic is judged by the input model: a word such as "cricket" says nothing about what is asked.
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


# Food words a reply may only use when this cafe's menu does. A dish the model invents but leaves out of
# mentioned_dishes is caught by its food word here, or by its capitals in _invented_dish.
FOOD_WORDS = set(
    "appam bagel baguette barfi bhaji bhatura bibimbap biryani bisque brioche brownie bruschetta burger burrito cake "
    "calzone cannoli cappuccino caviar chaat cheesecake cheesesteak chowder churro cocktail cookie cortado crepe "
    "croissant croquette cupcake curry custard doughnut donut dosa dumpling eclair empanada enchilada espresso falafel "
    "fajita focaccia fondue frappe fries fritter gelato gnocchi gulab halwa hotdog idli jalebi jamun kebab kheer kofta "
    "korma kulfi laksa lasagna lasagne lassi latte lobster macaron macchiato manchurian matcha meatball milkshake mocha "
    "mocktail mojito momo mousse muffin naan nachos noodle omelette omelet paella pakora pancake panini paratha parfait "
    "pasta pastry pavlova pho pie pizza poutine pretzel pudding quesadilla quiche ramen ravioli risotto roti salad salmon "
    "samosa sandwich sashimi scone shawarma smoothie sorbet souffle soup spaghetti steak strudel sundae sushi taco "
    "tagine tart teriyaki thali tempura tiramisu tortilla trifle truffle uttapam vada waffle wonton wrap yakitori".split()
)
_NEGATION = re.compile(
    r"\b(?:no|not|none|never|without|unfortunately|sorry|afraid|cannot|unavailable)\b|n['\u2019]t\b", re.IGNORECASE
)
# Two or more capitalised words in a row, such as "Truffle Waffle" or "Mac & Cheese"
_TITLE_PHRASE = re.compile(r"\b[A-Z][\w'\u2019-]*(?:\s+(?:(?:&|and|with|of|in|on)\s+)?[A-Z][\w'\u2019-]*)+")
# Capitalised words that open a sentence in front of a name ("Try Truffle Waffle") or are never dishes
_PLAIN_CAPITALS = set(
    "a an and any are as at both but can could do enjoy for from give go got great have hello here hey hi how i if in is it "
    "its let maybe my no of oh ok okay on or our perfect please so sorry sure thanks thank that the then these this today "
    "todays try we welcome what when with would yes you your wi-fi wifi upi qr merry happy christmas new year eve diwali "
    "holi eid monday tuesday wednesday thursday friday saturday sunday".split()
)


def _singular(word: str) -> str:
    if len(word) < 4 or word in FOOD_WORDS or not word.endswith("s") or word.endswith("ss"):
        return word
    # "brownies" and "sandwiches" end like "curries" and "cakes", so the known words decide first.
    for form in (word[:-1], word[:-2]):
        if form in FOOD_WORDS:
            return form
    return word[:-3] + "y" if word.endswith("ies") else word[:-1]


def _word_set(*texts: str | None) -> set[str]:
    return {_singular(w) for text in texts for w in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", (text or "").casefold())}


def _invented_dish(
    text: str, retrieved_items: list[dict], cafe_menu: list[dict], user_query: str, cafe_text: str
) -> str | None:
    """A dish the text offers without the menu backing it, or None. Allowed names are already blanked out."""
    known_items = [*cafe_menu, *retrieved_items]
    # After a search only the dishes found count: others may be filtered out for the customer's diet or allergies.
    offered = retrieved_items or cafe_menu
    menu_words = _word_set(
        cafe_text, *(i.get(field) for i in offered for field in ("name", "category", "description"))
    )
    # Every word of one of these may appear together: a shortened dish name, a category, the cuisine.
    groups = [_word_set(cafe_text), *(_word_set(i.get(field)) for i in known_items for field in ("name", "category"))]
    descriptions = " ".join(i.get("description") or "" for i in known_items).casefold()
    asked = _word_set(user_query)

    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        # "Sorry, we don't have sushi" may repeat what the customer asked for.
        declined = bool(_NEGATION.search(sentence))
        for match in _TITLE_PHRASE.finditer(sentence):
            words = _word_set(match.group(0)) - _PLAIN_CAPITALS
            if len(words) < 2 or any(words <= group for group in groups):
                continue
            if match.group(0).casefold() in descriptions:
                continue
            if not (declined and words <= asked):
                return match.group(0)
        for word in sorted(_word_set(sentence) & FOOD_WORDS):
            if word not in menu_words and not (declined and word in asked):
                return word
    return None


def find_reply_problem(
    reply: str,
    mentioned_dishes: list[str],
    retrieved_items: list[dict],
    cafe_menu: list[dict],
    user_query: str,
    cafe_name: str = "",
    cafe_text: str = "",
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

    invented = _invented_dish(remaining, retrieved_items, cafe_menu, user_query, cafe_text)
    if invented:
        return f"The reply mentions '{invented}', which is not one of the retrieved dishes."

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
