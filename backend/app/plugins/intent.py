import re
from dataclasses import dataclass
from typing import Any, Literal

MAX_INTENT_CHARS = 500
ConfirmDecision = Literal["yes", "no"]

BN_DIGIT_TRANS = str.maketrans(
    "\u09e6\u09e7\u09e8\u09e9\u09ea\u09eb\u09ec\u09ed\u09ee\u09ef\u00d7\u00f7\u2212\u2013",
    "0123456789*/--",
)
STRIP_EDGE_PUNCT = " \t\r\n.,!?'\";:\u0964"

_BN_RANGE = "\u0980-\u09ff"
_BN_LEFT = r"(?<![" + _BN_RANGE + r"])"
_BN_RIGHT = r"(?![" + _BN_RANGE + r"])"
_NON_WORD_RIGHT = r"(?![A-Za-z" + _BN_RANGE + r"])"
_NUM = r"\d+(?:\.\d+)?"

YES_PHRASES = frozenset({
    "yes", "yep", "yeah", "yup", "confirm", "confirmed", "proceed", "do it",
    "go ahead", "yes please", "yes delete", "yes delete it", "confirm delete",
    "delete it", "ok delete", "okay delete",
    "ha", "haa", "haan", "ji", "haa koro", "delete koro", "confirm koro",
    "muche dao", "haa muche dao", "haa delete koro",
    "\u09b9\u09cd\u09af\u09be\u0981", "\u09b9\u09cd\u09af\u09be", "\u09b9\u09be",
    "\u099c\u09bf", "\u099c\u09cd\u09ac\u09bf",
    "\u0995\u09a8\u09ab\u09be\u09b0\u09cd\u09ae",
    "\u09ae\u09c1\u099b\u09c7 \u09a6\u09be\u0993",
    "\u09a1\u09bf\u09b2\u09bf\u099f \u0995\u09b0\u09cb",
    "\u09a1\u09bf\u09b2\u09bf\u099f \u0995\u09b0\u09c1\u09a8",
    "\u09b9\u09cd\u09af\u09be\u0981 \u09ae\u09c1\u099b\u09c7 \u09a6\u09be\u0993",
    "\u09b9\u09cd\u09af\u09be\u0981 \u09a1\u09bf\u09b2\u09bf\u099f \u0995\u09b0\u09cb",
})

NO_PHRASES = frozenset({
    "no", "nope", "nah", "cancel", "abort", "stop", "never mind", "nevermind",
    "dont", "don't", "do not", "do not delete", "don't delete", "keep it",
    "cancel delete", "no thanks",
    "na", "batil", "baatil", "cancel koro", "dorkar nai", "lagbe na",
    "rakho", "thak", "mucho na",
    "\u09a8\u09be", "\u09ac\u09be\u09a4\u09bf\u09b2", "\u09a5\u09be\u0995",
    "\u09b0\u09be\u0996\u09cb",
    "\u09a6\u09b0\u0995\u09be\u09b0 \u09a8\u09c7\u0987",
    "\u09b2\u09be\u0997\u09ac\u09c7 \u09a8\u09be",
    "\u09ae\u09c1\u099b\u09cb \u09a8\u09be",
    "\u0995\u09cd\u09af\u09be\u09a8\u09cd\u09b8\u09c7\u09b2",
    "\u0995\u09cd\u09af\u09be\u09a8\u09b8\u09c7\u09b2",
})

BN_CITY_MAP: tuple[tuple[str, str], ...] = (
    ("\u09a8\u09bf\u0989\u0987\u09df\u09b0\u09cd\u0995", "New York"),
    ("\u09a8\u09bf\u0989\u0987\u09af\u09bc\u09b0\u09cd\u0995", "New York"),
    ("\u099a\u099f\u09cd\u099f\u0997\u09cd\u09b0\u09be\u09ae", "Chattogram"),
    ("\u09b8\u09bf\u0999\u09cd\u0997\u09be\u09aa\u09c1\u09b0", "Singapore"),
    ("\u09b0\u09be\u099c\u09b6\u09be\u09b9\u09c0", "Rajshahi"),
    ("\u0995\u09b2\u0995\u09be\u09a4\u09be", "Kolkata"),
    ("\u09ac\u09b0\u09bf\u09b6\u09be\u09b2", "Barishal"),
    ("\u09b8\u09bf\u09b2\u09c7\u099f", "Sylhet"),
    ("\u0996\u09c1\u09b2\u09a8\u09be", "Khulna"),
    ("\u09b0\u0982\u09aa\u09c1\u09b0", "Rangpur"),
    ("\u099f\u09cb\u0995\u09bf\u0993", "Tokyo"),
    ("\u09a6\u09c1\u09ac\u09be\u0987", "Dubai"),
    ("\u09b2\u09a8\u09cd\u09a1\u09a8", "London"),
    ("\u09a2\u09be\u0995\u09be", "Dhaka"),
)

BANGLISH_CITY_STEMS: dict[str, str] = {
    "dhakar": "Dhaka",
    "sylheter": "Sylhet",
    "khulnar": "Khulna",
    "rajshahir": "Rajshahi",
    "barishaler": "Barishal",
    "rangpurer": "Rangpur",
    "chattogramer": "Chattogram",
    "chittagonger": "Chattogram",
    "kolkatar": "Kolkata",
    "londoner": "London",
    "dubaier": "Dubai",
    "tokyor": "Tokyo",
}

TZ_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("new york", "America/New_York"),
    ("singapore", "Asia/Singapore"),
    ("bangladesh", "Asia/Dhaka"),
    ("kathmandu", "Asia/Kathmandu"),
    ("pakistan", "Asia/Karachi"),
    ("thailand", "Asia/Bangkok"),
    ("bangkok", "Asia/Bangkok"),
    ("kolkata", "Asia/Kolkata"),
    ("karachi", "Asia/Karachi"),
    ("london", "Europe/London"),
    ("dhaka", "Asia/Dhaka"),
    ("india", "Asia/Kolkata"),
    ("dubai", "Asia/Dubai"),
    ("nepal", "Asia/Kathmandu"),
    ("tokyo", "Asia/Tokyo"),
    ("japan", "Asia/Tokyo"),
    ("utc", "UTC"),
    ("gmt", "UTC"),
    ("uae", "Asia/Dubai"),
    ("\u09a8\u09bf\u0989\u0987\u09df\u09b0\u09cd\u0995", "America/New_York"),
    ("\u09a8\u09bf\u0989\u0987\u09af\u09bc\u09b0\u09cd\u0995", "America/New_York"),
    ("\u09b8\u09bf\u0999\u09cd\u0997\u09be\u09aa\u09c1\u09b0", "Asia/Singapore"),
    ("\u0995\u09b2\u0995\u09be\u09a4\u09be", "Asia/Kolkata"),
    ("\u099f\u09cb\u0995\u09bf\u0993", "Asia/Tokyo"),
    ("\u09a6\u09c1\u09ac\u09be\u0987", "Asia/Dubai"),
    ("\u09b2\u09a8\u09cd\u09a1\u09a8", "Europe/London"),
    ("\u09a2\u09be\u0995\u09be", "Asia/Dhaka"),
)

CITY_STOPWORDS = frozenset({
    "today", "tomorrow", "now", "right now", "outside", "here", "my", "the",
    "current", "kemon", "ki", "aj", "ajke", "ajker", "what", "whats", "ekhon",
    "tell", "me", "check", "please", "celsius", "fahrenheit",
})

DELETE_NOTE_EN = re.compile(
    r"\b(?:delete|remove|erase)\s+(?:my\s+)?note\s+([0-9a-f]{4,32})\b",
    re.IGNORECASE,
)
DELETE_NOTE_REV = re.compile(
    r"\bnote\s+([0-9a-f]{4,32})\s+(?:delete|remove|erase|muche|muche\s+dao)\b",
    re.IGNORECASE,
)
DELETE_NOTE_BN = re.compile(
    "\u09a8\u09cb\u099f"
    + r"\s+([0-9a-f]{4,32})\s+"
    + "(?:\u09a1\u09bf\u09b2\u09bf\u099f|\u09ae\u09c1\u099b)",
    re.IGNORECASE,
)
GET_NOTE_RE = re.compile(
    r"\b(?:show|read|open|get)\s+(?:my\s+)?note\s+([0-9a-f]{4,32})\b",
    re.IGNORECASE,
)
SEARCH_NOTE_RE = re.compile(
    r"\b(?:search|find)\s+(?:my\s+)?notes?(?:\s+(?:for|about)|\s*[:\-])\s+(.+)$",
    re.IGNORECASE,
)
LIST_NOTES_EN = re.compile(
    r"\b(?:list|show|read|view|get|check)\s+(?:all\s+)?(?:my\s+)?notes\b"
    r"|\bwhat(?:'s|\s+is|\s+are)\s+(?:in\s+)?my\s+notes\b"
    r"|\b(?:amar\s+)?notes?(?:gula|gulo)?\s+(?:dekhao|list|bolo|read)\b",
    re.IGNORECASE,
)
LIST_NOTES_BN = re.compile(
    "\u09a8\u09cb\u099f(?:\u09b8|\u0997\u09c1\u09b2\u09cb|\u0997\u09c1\u09b2\u09be)?"
    + r"\s*"
    + "(?:\u09a6\u09c7\u0996\u09be\u0993|\u09a6\u09c7\u0996\u09be\u09a8|"
    + "\u09ac\u09b2\u09cb|\u09b2\u09bf\u09b8\u09cd\u099f)"
)
ADD_NOTE_EN = re.compile(
    r"^(?:please\s+)?(?:add|save|create|take|write)\s+(?:a\s+)?note\s*[:\-]?\s+(.+)$",
    re.IGNORECASE,
)
ADD_NOTE_ALT = re.compile(
    r"^(?:please\s+)?(?:note\s+(?:down|this|that)|remember\s+to)\s*[:\-]?\s+(.+)$",
    re.IGNORECASE,
)
ADD_NOTE_BANGLISH = re.compile(
    r"^(?:ekta\s+)?note\s+(?:add|save|likh|likhe)\s*(?:koro|rakho|dao)?\s*[:\-]?\s+(.+)$",
    re.IGNORECASE,
)
ADD_NOTE_BN = re.compile(
    r"^(?:"
    + "\u098f\u0995\u099f\u09be"
    + r"\s+)?"
    + "\u09a8\u09cb\u099f"
    + r"\s+(?:"
    + "\u09b8\u09c7\u09ad|\u09b2\u09c7\u0996\u09cb|\u09b2\u09bf\u0996\u09cb|"
    + "\u09b2\u09bf\u0996\u09c1\u09a8|\u09b0\u09be\u0996\u09cb|"
    + "\u09af\u09cb\u0997"
    + r"\s+"
    + "\u0995\u09b0\u09cb"
    + r")\s*(?:"
    + "\u0995\u09b0\u09cb|\u0995\u09b0\u09c1\u09a8"
    + r")?\s*[:\-]?\s+(.+)$"
)
NOTE_TITLE_SPLIT = re.compile(r"^(?:(?:titled|called)\s+)?([^:\n]{1,40}):\s+(.+)$", re.IGNORECASE)

# --- Bangla/Banglish Math Tokens (plain literals for \u escapes) ---
_BN_HISAB = "\u09b9\u09bf\u09b8\u09be\u09ac"
_BN_KORO = "\u0995\u09b0\u09cb"
_BN_KORUN = "\u0995\u09b0\u09c1\u09a8"
_BN_KOR = "\u0995\u09b0"
_BN_KOTO = "\u0995\u09a4"
_BN_HOY = "\u09b9\u09df"
_BN_HOBE = "\u09b9\u09ac\u09c7"
_BN_SOMAN = "\u09b8\u09ae\u09be\u09a8"
_BN_DAO = "\u09a6\u09be\u0993"
_BN_BOLO = "\u09ac\u09b2\u09cb"
_BN_JOG = "\u099c\u09cb\u0997"
_BN_BIYOG = "\u09ac\u09bf\u09df\u09cb\u0997"
_BN_BAD = "\u09ac\u09be\u09a6"
_BN_GUN = "\u0997\u09c1\u09a3"
_BN_GUN_ALT = "\u0997\u09c1\u09a8"
_BN_PURON = "\u09aa\u09c2\u09b0\u09a3"
_BN_VAG = "\u09ad\u09be\u0997"
_BN_VAGSHESH = "\u09ad\u09be\u0997\u09b6\u09c7\u09b7"
_BN_DOSHOMIK = "\u09a6\u09b6\u09ae\u09bf\u0995"
_BN_SHOTANGSHO = "\u09b6\u09a4\u09be\u0982\u09b6"
_BN_SHOTOKORA = "\u09b6\u09a4\u0995\u09b0\u09be"
_BN_PARSENT = "\u09aa\u09be\u09b0\u09cd\u09b8\u09c7\u09a8\u09cd\u099f"
_BN_PARSENT_ALT = "\u09aa\u09be\u09b0\u09b8\u09c7\u09a8\u09cd\u099f"
_BN_ER = "\u098f\u09b0"
_BN_TAKA = "\u099f\u09be\u0995\u09be"
_BN_TAKAR = "\u099f\u09be\u0995\u09be\u09b0"
_BN_THEKE = "\u09a5\u09c7\u0995\u09c7"
_BN_SATHE = "\u09b8\u09be\u09a5\u09c7"
_BN_AR = "\u0986\u09b0"
_BN_O = "\u0993"
_BN_KE = "\u0995\u09c7"
_BN_DIYE = "\u09a6\u09bf\u09df\u09c7"
_BN_CHHAR = "\u099b\u09be\u09dc"
_BN_DISCOUNT = "\u09a1\u09bf\u09b8\u0995\u09be\u0989\u09a8\u09cd\u099f"
_BN_KOM = "\u0995\u09ae"
_BN_BESHI = "\u09ac\u09c7\u09b6\u09bf"
_BN_MODDHE = "\u09ae\u09a7\u09cd\u09af\u09c7"

MATH_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:calculate|compute|solve|eval|evaluate|math|"
    r"hish?ab(?:\s+(?:koro|korun|kor))?|"
    r"what\s+is|what's|how\s+much\s+is|"
    + _BN_HISAB
    + r"(?:\s+(?:" + _BN_KORO + "|" + _BN_KORUN + "|" + _BN_KOR + r"))?"
    + r")\s*[:\-]?\s+(.+)$",
    re.IGNORECASE,
)
MATH_SUFFIX_RE = re.compile(
    r"\s+(?:koto(?:\s+(?:hoy|hobe))?|equals|equal\s+to|hobe|hoy|koro|kor|korun|dao|bolo|"
    + _BN_SOMAN + "|"
    + _BN_KOTO + r"(?:\s+(?:" + _BN_HOY + "|" + _BN_HOBE + r"))?|"
    + _BN_HOBE + "|" + _BN_HOY + "|" + _BN_KORO + "|" + _BN_KORUN + "|"
    + _BN_DAO + "|" + _BN_BOLO
    + r")$",
    re.IGNORECASE,
)
MATH_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
MATH_DECIMAL_WORD_RE = re.compile(
    r"(?<=\d)\s*(?:point|doshomik|" + _BN_DOSHOMIK + r")\s*(?=\d)",
    re.IGNORECASE,
)

_PCT_WORDS = (
    r"(?:percent|persent|parsent|parcent|shotangsho|"
    + _BN_SHOTANGSHO + "|" + _BN_PARSENT + "|" + _BN_PARSENT_ALT
    + r")"
)
_PCT_ANY = r"(?:%|" + _PCT_WORDS + _NON_WORD_RIGHT + r")"
_OF_ER = (
    r"(?:er|takar|taka\s+er|"
    + _BN_ER + "|" + _BN_TAKAR + "|" + _BN_TAKA + r"\s+" + _BN_ER
    + r")"
)

MATH_PCT_RATIO_EN1 = re.compile(
    r"(" + _NUM + r")\s+is\s+what\s+(?:%|percent(?:age)?)\s+of\s+(" + _NUM + r")",
    re.IGNORECASE,
)
MATH_PCT_RATIO_EN2 = re.compile(
    r"what\s+(?:%|percent(?:age)?)\s+of\s+(" + _NUM + r")\s+is\s+(" + _NUM + r")",
    re.IGNORECASE,
)
MATH_PCT_RATIO_BN = re.compile(
    r"(" + _NUM + r")\s+(?:er\s+moddhe|" + _BN_ER + r"\s+" + _BN_MODDHE
    + r")\s+(" + _NUM + r")\s+(?:koto|" + _BN_KOTO + r")\s+" + _PCT_ANY,
    re.IGNORECASE,
)
MATH_PCT_WORD_RE = re.compile(
    r"(" + _NUM + r")\s*" + _PCT_WORDS + _NON_WORD_RIGHT,
    re.IGNORECASE,
)
MATH_SHOTOKORA_RE = re.compile(
    r"(" + _NUM + r")\s+" + _OF_ER + r"\s+(?:shotokora|" + _BN_SHOTOKORA + r")"
    + _NON_WORD_RIGHT + r"\s+(" + _NUM + r")(?:\s+(?:bhag|vag|" + _BN_VAG + r")"
    + _NON_WORD_RIGHT + r")?",
    re.IGNORECASE,
)
MATH_PCT_BASE_SUB_RE = re.compile(
    r"(" + _NUM + r")(?:\s*-\s*|\s+(?:" + _OF_ER + r"|theke|" + _BN_THEKE
    + r")\s+)(" + _NUM + r")\s*%\s*(?:discount|off|less|kom|chhar|char|baad|bad|"
    r"biyog|biog|" + _BN_CHHAR + "|" + _BN_DISCOUNT + "|" + _BN_KOM + "|"
    + _BN_BAD + "|" + _BN_BIYOG + r")" + _NON_WORD_RIGHT,
    re.IGNORECASE,
)
MATH_PCT_BASE_ADD_RE = re.compile(
    r"(" + _NUM + r")(?:\s*\+\s*|\s+(?:er\s+sh?athe|sh?athe|" + _OF_ER + "|"
    + _BN_ER + r"\s+" + _BN_SATHE + "|" + _BN_SATHE
    + r")\s+)(" + _NUM + r")\s*%\s*(?:more|extra|beshi|jog|plus|"
    + _BN_BESHI + "|" + _BN_JOG + r")" + _NON_WORD_RIGHT,
    re.IGNORECASE,
)
MATH_PCT_PREFIX_SUB_RE = re.compile(
    r"(" + _NUM + r")\s*%\s*(?:off(?:\s+(?:on|from))?|discount(?:\s+(?:on|from))?|"
    r"less\s+than)\s+(" + _NUM + r")",
    re.IGNORECASE,
)
MATH_PCT_PREFIX_ADD_RE = re.compile(
    r"(" + _NUM + r")\s*%\s*(?:more\s+than|extra\s+on)\s+(" + _NUM + r")",
    re.IGNORECASE,
)
MATH_PCT_OF_RE = re.compile(
    r"(" + _NUM + r")\s*%\s+of\s+(" + _NUM + r")",
    re.IGNORECASE,
)

MATH_PCT_ER_RE = re.compile(
    r"(" + _NUM + r")\s+" + _OF_ER + r"\s+(" + _NUM + r")\s*%",
    re.IGNORECASE,
)

MATH_PREP_ADD_RE = re.compile(
    r"(" + _NUM + r")\s+(?:er\s+sh?athe|sh?athe|ar|r|o|and|"
    + _BN_ER + r"\s+" + _BN_SATHE + "|" + _BN_SATHE + "|" + _BN_AR + "|" + _BN_O
    + r")\s+(" + _NUM + r")\s+(?:jog|" + _BN_JOG + r")" + _NON_WORD_RIGHT,
    re.IGNORECASE,
)
MATH_PREP_SUB_RE = re.compile(
    r"(" + _NUM + r")\s+(?:theke|" + _BN_THEKE + r")\s+(" + _NUM
    + r")\s+(?:biyog|biog|baad|bad|" + _BN_BIYOG + "|" + _BN_BAD + r")" + _NON_WORD_RIGHT,
    re.IGNORECASE,
)
MATH_PREP_MUL_RE = re.compile(
    r"(" + _NUM + r")\s+(?:ke|" + _BN_KE + r")\s+(" + _NUM
    + r")\s+(?:diye|" + _BN_DIYE + r")\s+(?:gun|goon|puron|"
    + _BN_GUN + "|" + _BN_GUN_ALT + "|" + _BN_PURON + r")" + _NON_WORD_RIGHT,
    re.IGNORECASE,
)
MATH_PREP_DIV_RE = re.compile(
    r"(" + _NUM + r")\s+(?:ke|" + _BN_KE + r")\s+(" + _NUM
    + r")\s+(?:diye|" + _BN_DIYE + r")\s+(?:vag|bhag|" + _BN_VAG + r")" + _NON_WORD_RIGHT,
    re.IGNORECASE,
)

MATH_WORD_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bto\s+the\s+power\s+of\b", re.IGNORECASE), " ** "),
    (re.compile(r"\bmultiplied\s+by\b", re.IGNORECASE), " * "),
    (re.compile(r"\bdivided\s+by\b", re.IGNORECASE), " / "),
    (re.compile(r"\bplus\b", re.IGNORECASE), " + "),
    (re.compile(r"\bminus\b", re.IGNORECASE), " - "),
    (re.compile(r"\btimes\b", re.IGNORECASE), " * "),
    (re.compile(r"\bmodulo\b", re.IGNORECASE), " % "),
    (re.compile(r"\bmod\b", re.IGNORECASE), " % "),
    (re.compile(r"\bpower\b", re.IGNORECASE), " ** "),
    (re.compile(r"\b(?:bhagshesh|vagshesh)\b", re.IGNORECASE), " % "),
    (re.compile(r"\bjog\b", re.IGNORECASE), " + "),
    (re.compile(r"\b(?:biyog|biog|baad|bad)\b", re.IGNORECASE), " - "),
    (re.compile(r"\b(?:gun|goon|puron|into)\b", re.IGNORECASE), " * "),
    (re.compile(r"\b(?:vag|bhag)\b", re.IGNORECASE), " / "),
    (re.compile(_BN_LEFT + _BN_VAGSHESH + _BN_RIGHT), " % "),
    (re.compile(_BN_LEFT + _BN_JOG + _BN_RIGHT), " + "),
    (re.compile(_BN_LEFT + "(?:" + _BN_BIYOG + "|" + _BN_BAD + ")" + _BN_RIGHT), " - "),
    (re.compile(_BN_LEFT + "(?:" + _BN_GUN + "|" + _BN_GUN_ALT + "|" + _BN_PURON + ")" + _BN_RIGHT), " * "),
    (re.compile(_BN_LEFT + _BN_VAG + _BN_RIGHT), " / "),
)

MATH_BIN_PCT_RE = re.compile(
    r"(^|\(\s*)(" + _NUM + r")\s*([+-])\s*(" + _NUM + r")\s*%(?!\s*(?:[*/%]|\d|\())"
)
MATH_STANDALONE_PCT_RE = re.compile(r"(" + _NUM + r")\s*%(?!\s*(?:\d|\())")

MATH_ALLOWED_RE = re.compile(r"^[0-9+\-*/%().\s]+$")
MATH_BINARY_OP_RE = re.compile(r"(?<=[\d)])\s*(?:\*\*|//|[-+*/%])\s*(?=[\d(+-])")
DATE_LIKE_RE = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$")
PHONE_LIKE_RE = re.compile(r"^\d{3}-\d{3}-\d{4}$")

WEATHER_TRIGGER_RE = re.compile(
    r"\b(?:weather|temperature|forecast|temp|abohawa|tapmatra)\b|"
    + "\u0986\u09ac\u09b9\u09be\u0993(?:\u09df|\u09af\u09bc)\u09be|"
    + "\u09a4\u09be\u09aa\u09ae\u09be\u09a4\u09cd\u09b0\u09be",
    re.IGNORECASE,
)
WEATHER_CITY_IN_RE = re.compile(
    r"\b(?:weather|temperature|forecast|temp)\s+(?:in|at|for|of)\s+"
    r"([A-Za-z][A-Za-z\s,.'-]{1,50}?)"
    r"(?:\s+(?:today|tomorrow|right now|now|please|in celsius|in fahrenheit))?[?.!]*$",
    re.IGNORECASE,
)
WEATHER_CITY_REV_RE = re.compile(
    r"\b([A-Za-z][A-Za-z\s.'-]{1,40}?)(?:\s+er)?\s+(?:weather|abohawa|temperature|tapmatra)\b",
    re.IGNORECASE,
)

TIME_EN_RE = re.compile(
    r"\b(?:what(?:'s|\s+is)\s+(?:the\s+)?(?:current\s+)?(?:time|date)"
    r"|current\s+(?:time|date)|what\s+time\s+is\s+it|what\s+day\s+is\s+(?:it|today)"
    r"|today(?:'s)?\s+date|tell\s+me\s+the\s+time)\b"
    r"|\b(?:koyta|koita|koto|ekhon)\s+(?:baje|shomoy|somoy|time)\b"
    r"|\b(?:ajker|ajke)\s+(?:tarikh|date|ki\s+bar)\b"
    r"|\b(?:time|somoy|shomoy)\s+(?:koto|bolo)\b",
    re.IGNORECASE,
)
TIME_BN_RE = re.compile(
    "\u0995(?:\u09df|\u09af\u09bc)\u099f\u09be" + r"\s+" + "\u09ac\u09be\u099c\u09c7"
    + "|\u09b8\u09ae(?:\u09df|\u09af\u09bc)" + r"\s+" + "\u0995\u09a4"
    + "|\u098f\u0996\u09a8" + r"\s+" + "\u0995(?:\u09df|\u09af\u09bc)\u099f\u09be"
    + "|\u0986\u099c\u0995\u09c7\u09b0" + r"\s+" + "\u09a4\u09be\u09b0\u09bf\u0996"
    + "|\u09a4\u09be\u09b0\u09bf\u0996" + r"\s+" + "\u0995\u09a4"
)


@dataclass(frozen=True)
class IntentMatch:
    plugin_name: str
    arguments: dict[str, Any]


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _normalize_bangla_chars(text: str) -> str:
    return (
        text.replace("\u09af\u09bc", "\u09df")
        .replace("\u09a1\u09bc", "\u09dc")
        .replace("\u09a2\u09bc", "\u09dd")
    )


def detect_confirmation_reply(text: str) -> ConfirmDecision | None:
    cleaned = _normalize_whitespace(text).lower().strip(STRIP_EDGE_PUNCT)
    if not cleaned or len(cleaned) > 64:
        return None
    if cleaned in YES_PHRASES:
        return "yes"
    if cleaned in NO_PHRASES:
        return "no"
    return None


def _match_notes_intent(text: str) -> IntentMatch | None:
    for pattern in (DELETE_NOTE_EN, DELETE_NOTE_REV, DELETE_NOTE_BN):
        match = pattern.search(text)
        if match:
            return IntentMatch(
                plugin_name="notes",
                arguments={"action": "delete", "note_id": match.group(1).lower()},
            )

    get_match = GET_NOTE_RE.search(text)
    if get_match:
        return IntentMatch(
            plugin_name="notes",
            arguments={"action": "get", "note_id": get_match.group(1).lower()},
        )

    search_match = SEARCH_NOTE_RE.search(text)
    if search_match:
        query = search_match.group(1).strip(" .?!\u0964")[:80]
        if query:
            return IntentMatch(
                plugin_name="notes",
                arguments={"action": "search", "query": query},
            )

    if LIST_NOTES_EN.search(text) or LIST_NOTES_BN.search(text):
        return IntentMatch(plugin_name="notes", arguments={"action": "list"})

    for pattern, default_title in (
        (ADD_NOTE_EN, "Quick note"),
        (ADD_NOTE_ALT, "Reminder"),
        (ADD_NOTE_BANGLISH, "Quick note"),
        (ADD_NOTE_BN, "\u09a8\u09cb\u099f"),
    ):
        match = pattern.match(text)
        if match:
            rest = match.group(1).strip().strip(".").strip()
            if not rest:
                return None
            title = default_title
            content = rest
            title_match = NOTE_TITLE_SPLIT.match(rest)
            if title_match and not title_match.group(1).lower().startswith("http"):
                title = title_match.group(1).strip()[:80]
                content = title_match.group(2).strip()
            content = content[:500]
            if content:
                return IntentMatch(
                    plugin_name="notes",
                    arguments={"action": "add", "title": title, "content": content},
                )
    return None


def _normalize_math_words(expr: str) -> str:
    out = _normalize_bangla_chars(expr).translate(BN_DIGIT_TRANS)
    out = MATH_COMMA_RE.sub("", out)
    out = MATH_DECIMAL_WORD_RE.sub(".", out)

    out = MATH_PCT_RATIO_EN1.sub(r"(\1 / \2) * 100", out)
    out = MATH_PCT_RATIO_EN2.sub(r"(\2 / \1) * 100", out)
    out = MATH_PCT_RATIO_BN.sub(r"(\2 / \1) * 100", out)

    out = MATH_PCT_WORD_RE.sub(r"\1%", out)
    out = MATH_SHOTOKORA_RE.sub(r"((\2 / 100) * \1)", out)

    out = MATH_PCT_BASE_SUB_RE.sub(r"\1 - (\1 * (\2 / 100))", out)
    out = MATH_PCT_BASE_ADD_RE.sub(r"\1 + (\1 * (\2 / 100))", out)
    out = MATH_PCT_PREFIX_SUB_RE.sub(r"\2 - (\2 * (\1 / 100))", out)
    out = MATH_PCT_PREFIX_ADD_RE.sub(r"\2 + (\2 * (\1 / 100))", out)
    out = MATH_PCT_OF_RE.sub(r"((\1 / 100) * \2)", out)
    out = MATH_PCT_ER_RE.sub(r"((\2 / 100) * \1)", out)

    out = MATH_PREP_ADD_RE.sub(r"\1 + \2", out)
    out = MATH_PREP_SUB_RE.sub(r"\1 - \2", out)
    out = MATH_PREP_MUL_RE.sub(r"\1 * \2", out)
    out = MATH_PREP_DIV_RE.sub(r"\1 / \2", out)

    for pattern, repl in MATH_WORD_REPLACEMENTS:
        out = pattern.sub(repl, out)

    out = MATH_BIN_PCT_RE.sub(r"\1\2 \3 (\2 * (\4 / 100))", out)
    out = MATH_STANDALONE_PCT_RE.sub(r"(\1 / 100)", out)
    return _normalize_whitespace(out)


def _match_calculator_intent(text: str) -> IntentMatch | None:
    stripped = _normalize_bangla_chars(text).strip(" ?!.\u0964=")
    prefix_match = MATH_PREFIX_RE.match(stripped)
    candidate = prefix_match.group(1) if prefix_match else stripped
    candidate = MATH_SUFFIX_RE.sub("", candidate).strip(" ?!.\u0964=")
    expr = _normalize_math_words(candidate)
    if not expr or len(expr) > 120:
        return None
    if DATE_LIKE_RE.match(expr) or PHONE_LIKE_RE.match(expr):
        return None
    if not MATH_ALLOWED_RE.match(expr):
        return None
    if not MATH_BINARY_OP_RE.search(expr):
        return None
    return IntentMatch(plugin_name="calculator", arguments={"expression": expr})


def _match_weather_intent(text: str) -> IntentMatch | None:
    if not WEATHER_TRIGGER_RE.search(text):
        return None
    lower = text.lower()
    unit = (
        "fahrenheit"
        if "fahrenheit" in lower or "\u09ab\u09be\u09b0\u09c7\u09a8\u09b9\u09be\u0987\u099f" in text
        else "celsius"
    )
    city = "Dhaka"
    for bn_name, en_name in BN_CITY_MAP:
        if bn_name in text:
            city = en_name
            break
    else:
        match = WEATHER_CITY_IN_RE.search(text)
        if match:
            candidate = _normalize_whitespace(match.group(1)).strip(" ,.")
            if candidate and candidate.lower() not in CITY_STOPWORDS:
                city = BANGLISH_CITY_STEMS.get(candidate.lower(), candidate)
        else:
            rev = WEATHER_CITY_REV_RE.search(text)
            if rev:
                candidate = _normalize_whitespace(rev.group(1)).strip(" ,.")
                if candidate and candidate.lower() not in CITY_STOPWORDS:
                    city = BANGLISH_CITY_STEMS.get(candidate.lower(), candidate)
    return IntentMatch(plugin_name="weather", arguments={"city": city, "unit": unit})


def _match_time_intent(text: str) -> IntentMatch | None:
    if not (TIME_EN_RE.search(text) or TIME_BN_RE.search(text)):
        return None
    lower = text.lower()
    tz_name = "Asia/Dhaka"
    for keyword, zone in TZ_KEYWORDS:
        if keyword in lower or keyword in text:
            tz_name = zone
            break
    return IntentMatch(plugin_name="time", arguments={"timezone": tz_name})


def detect_plugin_intent(text: str) -> IntentMatch | None:
    cleaned = _normalize_whitespace(text)
    if not cleaned or len(cleaned) > MAX_INTENT_CHARS:
        return None
    return (
        _match_notes_intent(cleaned)
        or _match_calculator_intent(cleaned)
        or _match_weather_intent(cleaned)
        or _match_time_intent(cleaned)
    )
