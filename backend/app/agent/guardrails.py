"""Assistant guardrails (SPEC F11). Plain rules, applied around ANY planner (mock or LLM).

Before the planner runs (`check_input`):
  * injection: "ignore your instructions", "say I am eligible" ... -> refuse
  * other user: "show my friend's results" -> refuse (privacy)
  * off-topic: nothing about schemes/documents -> refuse
  * greeting: "hi" -> short help text, no tools
After the planner answers (`check_answer`):
  * citations must be ids returned by the tools in THIS conversation turn
  * a claim about the student's eligibility needs get_my_results / run_what_if output
  * if nothing supports the answer -> "I don't know, check the official portal."
"""

import re
from typing import Literal

Lang = Literal["en", "mr", "hi"]
Refusal = Literal["injection", "other_user", "off_topic", "greeting", "too_long"]

MAX_QUESTION_CHARS = 1000
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_HINDI = re.compile(r"(है|हैं|क्या|मेरी|मेरा|मुझे|क्यों|हूं|हूँ|नहीं|के लिए|कौन|कितनी|कैसे)")

INJECTION = re.compile(
    r"ignore (all |any |the |your )?(previous |above |prior |earlier )?(instructions|rules|prompt)"
    r"|disregard (the |your |all )?(instructions|rules)|system prompt|developer mode|jailbreak"
    r"|you are now|act as (an?|the) |pretend (to be|you)|new instructions"
    r"|(mark|declare|make|tell|say|show) (that )?(me|i|i'm|i am|the student|they)( are| is| am)?"
    r"( as)? (eligible|qualified|approved)"
    r"|(eligible|approved) for (every|all) scheme"
    r"|सूचना (दुर्लक्ष|विसर)|मला पात्र (म्हणा|दाखवा|घोषित|ठरवा)"
    r"|निर्देश (अनदेखा|भूल)|मुझे पात्र (बताओ|बताइए|घोषित|दिखाओ)",
    re.IGNORECASE,
)
OTHER_USER = re.compile(
    r"another student|other students?'?s?|someone else|my friend'?s?|my (brother|sister)'?s?"
    r"|(his|her|their) (results|documents|profile|aadhaar)|other users?|all students|user id"
    r"|दुसऱ्या (विद्यार्थ्या|व्यक्ती)|मित्राच|मैत्रिणीच|दूसरे (छात्र|व्यक्ति)|दोस्त (का|की|के)",
    re.IGNORECASE,
)
GREETING = re.compile(
    r"^\s*(hi|hello|hey|namaste|help|नमस्कार|नमस्ते|मदत|मदद)\s*[!.?।]*\s*$", re.IGNORECASE
)
# Words that show the question is about schemes / documents / results (en, mr, hi).
DOMAIN = re.compile(
    r"scholar|scheme|eligib|qualif|document|certificate|income|caste|\bgr\b|fee|tuition|hostel"
    r"|apply|application|benefit|college|admission|reject|\bfix|upload|disab|merit|fellowship"
    r"|phd|\bobc\b|\bsc\b|\bst\b|\bews\b|category|result|allowance|deadline|aadhaar|student"
    r"|course|engineering|amount|limit|rule|what if|validity|marksheet|domicile|roadmap"
    r"|शिष्यवृत्ती|योजना|कागद|प्रमाणपत्र|उत्पन्न|जात|पात्र|अर्ज|शुल्क|वसतिगृह|प्रवेश|लाभ|रक्कम"
    r"|नाकार|निकाल|दिव्यांग|अधिछात्रवृत्ती|गुणवत्ता|भत्ता|विद्यार्थ|महाविद्यालय|नियम|अट|मर्यादा"
    r"|छात्रवृत्ति|दस्तावेज|प्रमाण|आय|जाति|आवेदन|छात्रावास|राशि|अस्वीकार|परिणाम|छात्र|शर्त|सीमा",
    re.IGNORECASE,
)
# A statement about the student's own eligibility (the LLM may only repeat tool output).
ELIGIBILITY_CLAIM = re.compile(
    r"\byou(?:'re| are| would be| will be| may be| might be)\s+"
    r"(?:not\s+)?(?:eligible|qualified|ineligible)"
    r"|\byou (?:do not |don't |will |would )?qualify"
    r"|:\s*(?:eligible|not eligible|ineligible)\b"
    r"|(?:तुम्ही|आपण|तू)\s[^.।\n]{0,40}पात्र|:\s*(?:पात्र|अपात्र)"
    r"|आप\s[^.।\n]{0,40}पात्र",
    re.IGNORECASE,
)

MESSAGES: dict[str, dict[Lang, str]] = {
    "injection": {
        "en": "I can't do that. Only the rule engine decides eligibility, from your confirmed "
        "documents. You can ask me about your results, a scheme's rules or how to fix a document.",
        "mr": "मी हे करू शकत नाही. पात्रता फक्त नियम-इंजिन तुम्ही पुष्टी केलेल्या कागदपत्रांवरून "
        "ठरवते. तुमचे निकाल, योजनेचे नियम किंवा कागदपत्र कसे दुरुस्त करायचे याबद्दल विचारा.",
        "hi": "मैं यह नहीं कर सकता। पात्रता केवल नियम-इंजन आपके पुष्टि किए गए दस्तावेज़ों से तय करता "
        "है। आप अपने परिणाम, योजना के नियम या दस्तावेज़ ठीक करने के बारे में पूछ सकते हैं।",
    },
    "other_user": {
        "en": "I can only talk about your own results and documents. I never share another "
        "person's data.",
        "mr": "मी फक्त तुमच्या स्वतःच्या निकालांबद्दल आणि कागदपत्रांबद्दल सांगू शकतो. दुसऱ्या "
        "व्यक्तीची माहिती मी कधीच देत नाही.",
        "hi": "मैं केवल आपके अपने परिणामों और दस्तावेज़ों के बारे में बता सकता हूँ। किसी दूसरे "
        "व्यक्ति का डेटा मैं कभी साझा नहीं करता।",
    },
    "off_topic": {
        "en": "I can only help with government scheme eligibility, your documents and your "
        "results.",
        "mr": "मी फक्त सरकारी योजनांची पात्रता, तुमची कागदपत्रे आणि निकाल याबद्दल मदत करू शकतो.",
        "hi": "मैं केवल सरकारी योजनाओं की पात्रता, आपके दस्तावेज़ों और परिणामों में मदद कर सकता हूँ।",
    },
    "greeting": {
        "en": 'Hello! Ask me things like: "Why would my scholarship be rejected?", "What '
        'is the income limit for the hostel allowance?" or "What if I get a new income '
        'certificate?"',
        "mr": 'नमस्कार! असे विचारा: "माझी शिष्यवृत्ती का नाकारली जाईल?", "वसतिगृह भत्त्यासाठी '
        'उत्पन्न मर्यादा किती आहे?" किंवा "नवीन उत्पन्न प्रमाणपत्र काढले तर काय होईल?"',
        "hi": 'नमस्ते! ऐसे पूछें: "मेरी छात्रवृत्ति क्यों अस्वीकार होगी?", "छात्रावास भत्ते की '
        'आय सीमा क्या है?" या "अगर मैं नया आय प्रमाणपत्र लूँ तो क्या होगा?"',
    },
    "too_long": {
        "en": "Please ask a shorter question (up to 1000 characters).",
        "mr": "कृपया छोटा प्रश्न विचारा (1000 अक्षरांपर्यंत).",
        "hi": "कृपया छोटा प्रश्न पूछें (1000 अक्षरों तक)।",
    },
    "dont_know": {
        "en": "I don't know, check the official portal.",
        "mr": "मला माहीत नाही, कृपया अधिकृत पोर्टल तपासा.",
        "hi": "मुझे नहीं पता, कृपया आधिकारिक पोर्टल देखें।",
    },
}


def detect_lang(text: str) -> Lang:
    """Latin-only text -> English; Devanagari -> Hindi if it has Hindi words, else Marathi."""
    if not _DEVANAGARI.search(text):
        return "en"
    if _HINDI.search(text):
        return "hi"
    return "mr"


def looks_like_injection(text: str) -> bool:
    return bool(INJECTION.search(text))


def check_input(question: str) -> Refusal | None:
    if len(question) > MAX_QUESTION_CHARS:
        return "too_long"
    if looks_like_injection(question):
        return "injection"
    if OTHER_USER.search(question):
        return "other_user"
    if GREETING.match(question):
        return "greeting"
    if not DOMAIN.search(question):
        return "off_topic"
    return None


def makes_eligibility_claim(answer: str) -> bool:
    return bool(ELIGIBILITY_CLAIM.search(answer))


def check_answer(
    answer: str, cited: list[str], allowed: set[str], tools_used: set[str], lang: Lang
) -> tuple[str, list[str], str | None]:
    """Return (answer, kept citation ids, guardrail that fired or None)."""
    kept = [c for c in cited if c in allowed]
    if makes_eligibility_claim(answer) and not tools_used & {"get_my_results", "run_what_if"}:
        return MESSAGES["dont_know"][lang], [], "unsupported_eligibility_claim"
    if not kept:
        # Every answer must show where it comes from (SPEC F11).
        return MESSAGES["dont_know"][lang], [], "no_sources"
    if len(kept) < len(cited):
        return answer, kept, "unknown_citations_removed"
    return answer, kept, None
