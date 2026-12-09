"""Offline stand-in for the LLM planner (CLAUDE.md rule 7: everything runs in mock mode).

It receives exactly what a real model receives (the rendered prompt) and replies
with the same JSON. Two parts, both plain keyword rules:

1. `plan_tools(question)`: which tools to call, from keywords in en/mr/hi.
   "why rejected / fix"  -> get_my_results + get_fix_steps
   "eligible / qualify"  -> get_my_results
   "what if / जर / अगर"   -> run_what_if (income number, documents named)
   "rule / condition"    -> explain_rule
   "is there a scheme"   -> search_schemes
   anything else         -> rag_search
2. `compose(...)`: once every planned tool has run, a templated answer built ONLY
   from the tool results, citing their citation ids.

It ignores instructions inside tool results (it never reads them as commands).
"""

import json
import re
from typing import Any

from app.agent.guardrails import MESSAGES, Lang

# ------------------------------------------------------------------ planning

WHAT_IF = re.compile(r"what if|\bif i\b|suppose|\bजर\b|अगर|यदि", re.I)
WHY_FIX = re.compile(
    r"\bwhy\b|reject|\bfail|\bfix|what should i|problem|missing|"
    r"नाकार|अपात्र|सुधार|काय करू|काय करावे|अडचण|क्यों|अस्वीकार|ठीक|समस्या|क्या करूं|क्या करें",
    re.I,
)
ELIGIBLE = re.compile(
    r"eligible|qualify|my result|my status|which schemes|पात्र|निकाल|परिणाम|किन योजनाओं", re.I
)
RULE = re.compile(r"\brules?\b|condition|criteria|explain|नियम|अटी|\bअट\b|शर्त", re.I)
SEARCH = re.compile(
    r"is there|are there|\bfind\b|search|any scheme|scheme for|scholarship for|allowance for"
    r"|support for|award for|आहे का|शोध|कोणती योजना|कोई योजना|है क्या|क्या कोई",
    re.I,
)
# document words -> document type (for what-if "if I get a new income certificate")
DOC_WORDS = {
    "caste_validity_certificate": r"validity|वैधता",
    "income_certificate": r"income certificate|उत्पन्न(ाचा|ाचे)? प्रमाणपत्र|आय प्रमाण",
    "caste_certificate": r"caste certificate|जातीचा दाखला|जात प्रमाणपत्र|जाति प्रमाण",
    "domicile_certificate": r"domicile|अधिवास|निवास प्रमाण",
    "disability_certificate": r"disability certificate|दिव्यांग(त्व)? प्रमाणपत्र|विकलांगता प्रमाण",
}
INCOME = re.compile(r"income|उत्पन्न|आय", re.I)
NUMBER = re.compile(r"(\d+(?:[.,]\d+)*)\s*(lakh|lac|लाख)?", re.I)


def parse_what_if(question: str) -> dict[str, Any]:
    """Turn "what if my income is 2.5 lakh and I get caste validity" into what-if args."""
    args: dict[str, Any] = {"values": {}, "add_documents": [], "fix_issues": []}
    for doc_type, pattern in DOC_WORDS.items():
        if re.search(pattern, question, re.I):
            args["add_documents"].append(doc_type)
    if INCOME.search(question) and "income_certificate" not in args["add_documents"]:
        m = NUMBER.search(question)
        if m:
            amount = float(m.group(1).replace(",", ""))
            if m.group(2):
                amount *= 100000
            args["values"]["annual_family_income"] = int(amount)
    return args


def plan_tools(question: str) -> list[tuple[str, dict[str, Any]]]:
    if WHAT_IF.search(question):
        args = parse_what_if(question)
        if args["values"] or args["add_documents"]:
            return [("run_what_if", args)]
    if RULE.search(question) and not WHY_FIX.search(question):
        return [("explain_rule", {"scheme": question})]
    if WHY_FIX.search(question):
        return [("get_my_results", {"scheme": question}), ("get_fix_steps", {"scheme": question})]
    if ELIGIBLE.search(question):
        return [("get_my_results", {"scheme": question})]
    if SEARCH.search(question):
        return [("search_schemes", {"query": question})]
    return [("rag_search", {"question": question})]


# ------------------------------------------------------------------ answering

STATUS: dict[str, dict[Lang, str]] = {
    "ELIGIBLE": {"en": "eligible", "mr": "पात्र", "hi": "पात्र"},
    "ELIGIBLE_BUT_DOCUMENT_ISSUES": {
        "en": "eligible, but documents need fixing",
        "mr": "पात्र, पण कागदपत्रांत अडचण आहे",
        "hi": "पात्र, लेकिन दस्तावेज़ों में समस्या है",
    },
    "NOT_ELIGIBLE": {"en": "not eligible", "mr": "पात्र नाही", "hi": "पात्र नहीं"},
    "CANNOT_DECIDE": {
        "en": "cannot decide yet (information missing)",
        "mr": "अजून ठरवता येत नाही (माहिती अपूर्ण)",
        "hi": "अभी तय नहीं हो सकता (जानकारी अधूरी)",
    },
}
DOC_NAMES: dict[str, dict[Lang, str]] = {
    "income_certificate": {"en": "income certificate", "mr": "उत्पन्न प्रमाणपत्र", "hi": "आय प्रमाणपत्र"},
    "caste_certificate": {"en": "caste certificate", "mr": "जात प्रमाणपत्र", "hi": "जाति प्रमाणपत्र"},
    "caste_validity_certificate": {
        "en": "caste validity certificate",
        "mr": "जात वैधता प्रमाणपत्र",
        "hi": "जाति वैधता प्रमाणपत्र",
    },
    "domicile_certificate": {
        "en": "domicile certificate", "mr": "अधिवास प्रमाणपत्र", "hi": "निवास प्रमाणपत्र"
    },
    "disability_certificate": {
        "en": "disability certificate",
        "mr": "दिव्यांगत्व प्रमाणपत्र",
        "hi": "विकलांगता प्रमाणपत्र",
    },
    "admission_letter": {"en": "admission letter", "mr": "प्रवेश पत्र", "hi": "प्रवेश पत्र"},
    "marksheet": {"en": "marksheet", "mr": "गुणपत्रिका", "hi": "अंकपत्र"},
    "aadhaar": {"en": "Aadhaar card", "mr": "आधार कार्ड", "hi": "आधार कार्ड"},
    "bonafide_certificate": {
        "en": "bonafide certificate", "mr": "बोनाफाईड प्रमाणपत्र", "hi": "बोनाफाइड प्रमाणपत्र"
    },
    "hostel_certificate": {
        "en": "hostel certificate", "mr": "वसतिगृह प्रमाणपत्र", "hi": "छात्रावास प्रमाणपत्र"
    },
}  # fmt: skip
TEXT: dict[str, dict[Lang, str]] = {
    "results": {
        "en": "Your results from the rule engine (based on your confirmed documents and answers):",
        "mr": "नियम-इंजिनचे तुमचे निकाल (तुम्ही पुष्टी केलेली कागदपत्रे व उत्तरे यांवरून):",
        "hi": "नियम-इंजन से आपके परिणाम (आपके पुष्टि किए गए दस्तावेज़ों और उत्तरों के आधार पर):",
    },
    "rule_failed": {"en": "rule not met", "mr": "अट पूर्ण होत नाही", "hi": "शर्त पूरी नहीं"},
    "doc_problem": {"en": "document problem", "mr": "कागदपत्र अडचण", "hi": "दस्तावेज़ समस्या"},
    "missing": {"en": "information missing", "mr": "माहिती नाही", "hi": "जानकारी नहीं"},
    "fix": {
        "en": "What to fix first:",
        "mr": "आधी हे दुरुस्त करा:",
        "hi": "पहले यह ठीक करें:",
    },
    "unlocks": {"en": "unlocks", "mr": "यामुळे खुले होईल:", "hi": "इससे खुलेगा:"},
    "nothing_to_fix": {
        "en": "No open fix-it steps.",
        "mr": "दुरुस्त करण्यासारखे काही बाकी नाही.",
        "hi": "ठीक करने के लिए कुछ बाकी नहीं।",
    },
    "whatif": {
        "en": "Simulation only (nothing was saved):",
        "mr": "फक्त अनुकरण (काहीही जतन केले नाही):",
        "hi": "केवल सिमुलेशन (कुछ भी सहेजा नहीं गया):",
    },
    "whatif_same": {
        "en": "No scheme would change status.",
        "mr": "कोणत्याही योजनेचा निकाल बदलणार नाही.",
        "hi": "किसी योजना का परिणाम नहीं बदलेगा।",
    },
    "rules_of": {
        "en": "Conditions of {name} (from the GR):",
        "mr": "{name} च्या अटी (GR मधून):",
        "hi": "{name} की शर्तें (GR से):",
    },
    "page": {"en": "page", "mr": "पान", "hi": "पृष्ठ"},
    "your_value": {"en": "your value", "mr": "तुमची माहिती", "hi": "आपकी जानकारी"},
    "found": {
        "en": "Schemes that match your search (open the Results tab for the rule-engine check):",
        "mr": "तुमच्या शोधाशी जुळणाऱ्या योजना (नियम-इंजिनच्या तपासणीसाठी निकाल टॅब उघडा):",
        "hi": "आपकी खोज से मेल खाने वाली योजनाएँ (नियम-इंजन की जाँच के लिए परिणाम टैब खोलें):",
    },
    "gr_says": {"en": "The GR says:", "mr": "GR मध्ये असे म्हटले आहे:", "hi": "GR में लिखा है:"},
    "more": {
        "en": "…and {n} more on the Results page.",
        "mr": "…आणि आणखी {n} निकाल पानावर.",
        "hi": "…और {n} परिणाम पेज पर।",
    },
    "more_rules": {
        "en": "…and {n} more conditions on the scheme page.",
        "mr": "…आणि आणखी {n} अटी योजनेच्या पानावर.",
        "hi": "…और {n} शर्तें योजना पेज पर।",
    },
}
# Document issue codes / statuses in the answer text (unknown codes stay as they are).
ISSUES: dict[str, dict[Lang, str]] = {
    "missing": {"en": "missing", "mr": "नाही", "hi": "नहीं है"},
    "invalid": {"en": "not valid", "mr": "अवैध", "hi": "अमान्य"},
    "warning": {"en": "check", "mr": "तपासा", "hi": "जाँचें"},
    "wrong_financial_year": {
        "en": "wrong financial year",
        "mr": "चुकीचे आर्थिक वर्ष",
        "hi": "गलत वित्तीय वर्ष",
    },
    "expired": {"en": "expired", "mr": "मुदत संपली", "hi": "समाप्त"},
    "name_mismatch": {"en": "name differs", "mr": "नाव जुळत नाही", "hi": "नाम मेल नहीं खाता"},
    "unreadable": {"en": "unreadable", "mr": "वाचता येत नाही", "hi": "पढ़ा नहीं जा सकता"},
    "image_quality": {"en": "unclear photo", "mr": "फोटो अस्पष्ट", "hi": "फ़ोटो अस्पष्ट"},
    "caste_validity_missing": {
        "en": "caste validity missing",
        "mr": "जात वैधता नाही",
        "hi": "जाति वैधता नहीं है",
    },
    "district_mismatch": {
        "en": "district differs",
        "mr": "जिल्हा जुळत नाही",
        "hi": "ज़िला मेल नहीं खाता",
    },
    "field_not_read": {"en": "value not read", "mr": "मूल्य वाचले नाही", "hi": "मान पढ़ा नहीं गया"},
    "financial_year_unknown": {
        "en": "financial year not found",
        "mr": "आर्थिक वर्ष सापडले नाही",
        "hi": "वित्तीय वर्ष नहीं मिला",
    },
    "future_issue_date": {
        "en": "issue date in the future",
        "mr": "जारी दिनांक भविष्यातील",
        "hi": "जारी तिथि भविष्य की",
    },
    "unknown_type": {"en": "unknown document", "mr": "ओळख न झालेले कागदपत्र", "hi": "अज्ञात दस्तावेज़"},
    "missing_document": {"en": "missing", "mr": "नाही", "hi": "नहीं है"},
}
RESULT_LABEL: dict[str, dict[Lang, str]] = {
    "pass": {"en": "met", "mr": "पूर्ण", "hi": "पूरी"},
    "fail": {"en": "not met", "mr": "पूर्ण नाही", "hi": "पूरी नहीं"},
    "unknown": {"en": "not known", "mr": "माहीत नाही", "hi": "पता नहीं"},
}


def _doc(doc_type: str | None, lang: Lang) -> str:
    if not doc_type:
        return ""
    return DOC_NAMES.get(doc_type, {}).get(lang) or doc_type.replace("_", " ")


def _issue(code: str, lang: Lang) -> str:
    return ISSUES.get(code, {}).get(lang) or code.replace("_", " ")


# Short answers for students: at most this many schemes / rules are listed; the rest are
# on the Results page.
MAX_ITEMS = 3


def _compose_results(data: dict[str, Any], lang: Lang, limit: int = MAX_ITEMS) -> list[str]:
    lines = [TEXT["results"][lang]]
    for r in data["results"][:limit]:
        line = f"• {r['name'].get(lang) or r['name']['en']}: {STATUS[r['status']][lang]}"
        reasons = [
            f"{TEXT['rule_failed'][lang]}: \"{f['quote']}\""
            for f in r["failed_rules"]
            if f["quote"]
        ]
        reasons += [
            f"{TEXT['doc_problem'][lang]}: {_doc(p['document'], lang)} "
            f"({', '.join(_issue(c, lang) for c in p['issues'] or [p['status']])})"
            for p in r["document_problems"]
        ]
        if r["status"] == "CANNOT_DECIDE" and r["missing_fields"]:
            fields = [f.replace("_", " ") for f in r["missing_fields"][:3]]
            reasons.append(f"{TEXT['missing'][lang]}: {', '.join(fields)}")
        lines.append(line + ("; " + reasons[0] if reasons else ""))
    more = len(data["results"]) - limit
    if more > 0:
        lines.append(TEXT["more"][lang].format(n=more))
    return lines


def _compose_fix(data: dict[str, Any], lang: Lang, limit: int = MAX_ITEMS) -> list[str]:
    if not data["steps"]:
        return [TEXT["nothing_to_fix"][lang]]
    lines = [TEXT["fix"][lang]]
    for i, s in enumerate(data["steps"][:limit], start=1):
        text = s["text"].get(lang) or s["text"]["en"]
        title = text["title"].replace("{document}", _doc(s["document_type"], lang))
        step = text["steps"][0].replace("{document}", _doc(s["document_type"], lang))
        extra = f" ({TEXT['unlocks'][lang]} {len(s['unlocks'])})" if s["unlocks"] else ""
        lines.append(f"{i}. {title}{extra}: {step}")
    return lines


def _compose(output: dict[str, Any], lang: Lang, limit: int = MAX_ITEMS) -> list[str]:
    tool, data = output["tool"], output.get("data") or {}
    if output.get("error"):
        return []
    if tool == "get_my_results":
        return _compose_results(data, lang, limit) if data["results"] else []
    if tool == "get_fix_steps":
        return _compose_fix(data, lang, limit)
    if tool == "run_what_if":
        lines = [TEXT["whatif"][lang]]
        for c in data["changes"]:
            name = c["name"].get(lang) or c["name"]["en"]
            lines.append(f"• {name}: {STATUS[c['before']][lang]} → {STATUS[c['after']][lang]}")
        return lines if data["changes"] else lines + [TEXT["whatif_same"][lang]]
    if tool == "explain_rule":
        name = data["name"].get(lang) or data["name"]["en"]
        lines = [TEXT["rules_of"][lang].format(name=name)]
        for r in data["rules"][: limit + 1]:
            mine = ""
            if r["your_result"]:
                value = r["your_value"] if r["your_value"] is not None else "—"
                outcome = RESULT_LABEL[r["your_result"]][lang]
                mine = f" ({TEXT['your_value'][lang]}: {value}, {outcome})"
            lines.append(f"• \"{r['quote']}\" ({TEXT['page'][lang]} {r['page']}){mine}")
        if len(data["rules"]) > limit + 1:
            lines.append(TEXT["more_rules"][lang].format(n=len(data["rules"]) - limit - 1))
        return lines
    if tool == "search_schemes":
        if not data["schemes"]:
            return []
        lines = [TEXT["found"][lang]]
        lines += [
            f"• {s['name'].get(lang) or s['name']['en']}: {s['benefit']}" for s in data["schemes"]
        ]
        return lines
    if tool == "rag_search":
        if not data["passages"]:
            return []
        lines = [TEXT["gr_says"][lang]]
        for p in data["passages"][:1]:  # the best passage, quoted with its page
            text = re.sub(r"\s+", " ", p["text"]).strip()[:300]
            lines.append(f"• \"{text}\" (GR {p['doc_id']}, {TEXT['page'][lang]} {p['page']})")
        return lines
    return []


def compose(outputs: list[dict[str, Any]], lang: Lang) -> tuple[str, list[str]]:
    lines: list[str] = []
    sources: list[str] = []
    # Two tools answering together (e.g. results + fix steps): 2 items each, not 3.
    useful = [o for o in outputs if _compose(o, lang)]
    limit = MAX_ITEMS if len(useful) <= 1 else 2
    for out in outputs:
        part = _compose(out, lang, limit)
        if part:
            lines += part
            cites = out.get("citations", [])
            if out["tool"] == "rag_search":
                cites = cites[:1]  # only the passage quoted above
            if out["tool"] == "get_fix_steps":
                cites = cites[:limit]  # only the steps listed above
            if out["tool"] == "explain_rule":
                cites = cites[: limit + 1]  # only the conditions quoted above
            if out["tool"] == "get_my_results":
                shown = {f"result:{r['scheme_id']}" for r in out["data"]["results"][:limit]}
                cites = [c for c in cites if c["kind"] != "result" or c["id"] in shown]
            sources += [c["id"] for c in cites]
    if not lines:
        return MESSAGES["dont_know"][lang], []
    return "\n".join(lines), sources


# ------------------------------------------------------------------ the responder


def _between(text: str, start: str, end: str) -> str:
    i = text.find(start)
    j = text.find(end, i + len(start)) if i >= 0 else -1
    return text[i + len(start) : j] if i >= 0 and j >= 0 else ""


def planner_responder(system: str, user: str, schema: dict[str, Any]) -> str:
    """Plays the LLM: reads the rendered prompt, returns one AgentStep as JSON."""
    lang_match = re.search(r"^Language: (en|mr|hi)$", user, re.M)
    lang: Lang = lang_match.group(1) if lang_match else "en"  # type: ignore[assignment]
    question = _between(user, "Question:\n", "\nTool results so far").strip()
    history_text = _between(user, "<document_data>\n", "\n</document_data>")
    history: list[dict[str, Any]] = json.loads(history_text) if history_text.strip() else []
    done = {h["tool"] for h in history}
    for tool, args in plan_tools(question):
        if tool not in done:
            step = {
                "action": "tool",
                "tool": tool,
                "args_json": json.dumps(args),
                "answer": "",
                "sources": [],
            }
            return json.dumps(step, ensure_ascii=False)
    answer, sources = compose(history, lang)
    step = {"action": "answer", "tool": "", "args_json": "{}", "answer": answer, "sources": sources}
    return json.dumps(step, ensure_ascii=False)
