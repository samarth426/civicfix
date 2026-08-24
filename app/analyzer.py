import json
import os
import re
from difflib import SequenceMatcher

import httpx

CATEGORIES: dict[str, str] = {
    "Pothole / Road Damage": "Public Works - Roads Division",
    "Streetlight Outage": "Public Works - Street Lighting",
    "Garbage & Waste": "Sanitation Department",
    "Water Leak": "Water Department",
    "Sewage / Drainage": "Water Department - Sewer Division",
    "Graffiti / Vandalism": "Property Maintenance",
    "Parks & Trees": "Parks & Recreation",
    "Traffic Signal Issue": "Transportation Department",
    "Noise Complaint": "Police - Non-Emergency",
    "Other": "City Services Desk",
}

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Pothole / Road Damage": [
        "pothole", "pot hole", "crater", "road damage", "crack in the road", "broken road",
        "sinkhole", "asphalt", "pavement", "uneven road", "road surface", "street damage",
        "road collapse", "gravel road",
    ],
    "Streetlight Outage": [
        "streetlight", "street light", "street lamp", "lamp post", "lamppost", "light out",
        "light not working", "dark street", "flashing light", "pole light", "lights flickering",
    ],
    "Garbage & Waste": [
        "garbage", "trash", "litter", "dumping", "dumped", "rubbish", "waste", "bin full",
        "not collected", "missed pickup", "overflowing bin", "junk", "debris pile", "illegal dumping",
    ],
    "Water Leak": [
        "water leak", "leaking water", "burst pipe", "broken pipe", "water main", "hydrant leaking",
        "fire hydrant", "puddle of water", "running water", "water gushing", "wet spot growing",
    ],
    "Sewage / Drainage": [
        "sewage", "sewer", "raw sewage", "drain blocked", "blocked drain", "clogged drain",
        "storm drain", "manhole overflowing", "foul smell", "effluent", "drainage", "flooding water",
        "smell like waste",
    ],
    "Graffiti / Vandalism": [
        "graffiti", "vandalism", "vandalized", "spray paint", "tagged", "broken window",
        "damaged property", "defaced", "keyed car", "smashed",
    ],
    "Parks & Trees": [
        "tree fallen", "fallen tree", "tree branch", "overgrown", "park", "playground",
        "bench broken", "trail", "weeds", "tree limbs", "landscaping", "grass not cut", "fallen branch",
    ],
    "Traffic Signal Issue": [
        "traffic light", "traffic signal", "signal out", "stop light", "crosswalk signal",
        "pedestrian signal", "signal stuck", "red light broken", "signal flashing", "missing sign",
        "stop sign",
    ],
    "Noise Complaint": [
        "noise", "loud music", "loud party", "construction noise", "barking dog", "loud neighbors",
        "nighttime noise", "honking", "generator noise",
    ],
}

SEVERITY_BASE: dict[str, float] = {
    "Sewage / Drainage": 6.5,
    "Water Leak": 5.5,
    "Traffic Signal Issue": 6.0,
    "Pothole / Road Damage": 4.5,
    "Streetlight Outage": 4.0,
    "Garbage & Waste": 3.5,
    "Parks & Trees": 3.0,
    "Graffiti / Vandalism": 2.5,
    "Noise Complaint": 2.0,
    "Other": 3.0,
}

SEVERITY_KEYWORDS: list[tuple[str, float]] = [
    (r"danger|dangerous|hazard|hazardous|accident waiting", 2.5),
    (r"injur\w*|hurt|crash|collision|fell|fall risk|trip", 2.5),
    (r"raw sewage|flood(ing|ed)?|gushing|burst", 2.5),
    (r"exposed wire|sparking|spark|shock|electrocut\w*", 3.0),
    (r"child(ren)?|school|playground|elderly|disabled", 1.0),
    (r"blocked|blocking|obstruct\w*|cannot pass|can't pass|impassable", 1.5),
    (r"overflow\w*|swarm|infest\w*|rats|vermin|maggots", 1.5),
    (r"deep|huge|massive|large|wide|entire", 1.0),
    (r"week(s)? now|month(s)? now|still not|no response", 1.0),
    (r"urgent|emergency|immediately|asap", 1.5),
]

VALID_SEVERITIES = ["Low", "Medium", "High", "Critical"]

RECOMMENDED_ACTIONS: dict[str, str] = {
    "Critical": "Escalate immediately - request urgent inspection within 24 hours.",
    "High": "Schedule an inspection within 3 business days.",
    "Medium": "Route to the responsible department's standard maintenance queue.",
    "Low": "Log for monitoring and include in the next scheduled maintenance round.",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def classify_category(description: str) -> tuple[str, float]:
    text = _norm(description)
    scores: dict[str, int] = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in text)
        if hits:
            scores[category] = hits
    if not scores:
        return "Other", 0.0
    best = max(scores, key=lambda c: scores[c])
    total_words = max(len(text.split()), 1)
    confidence = min(scores[best] / max(total_words * 0.06, 1), 1.0)
    return best, round(confidence, 2)


def score_severity(description: str, category: str) -> tuple[float, str]:
    text = _norm(description)
    score = SEVERITY_BASE.get(category, 3.0)
    for pattern, weight in SEVERITY_KEYWORDS:
        if re.search(pattern, text):
            score += weight
    score = max(0.0, min(score, 10.0))
    if score >= 8:
        band = "Critical"
    elif score >= 6:
        band = "High"
    elif score >= 3:
        band = "Medium"
    else:
        band = "Low"
    return round(score, 1), band


def build_summary(category: str, severity: str, description: str, address: str, department: str) -> str:
    loc = f" near {address.strip()}" if address.strip() else ""
    snippet = description.strip()
    if len(snippet) > 180:
        snippet = snippet[:177].rstrip() + "..."
    return f"[{severity}] {category} reported{loc}. \"{snippet}\" Recommended routing: {department}."


DEFAULT_PROVIDER_MODELS: dict[str, str] = {
    "groq": "openai/gpt-oss-120b",
    "gemini": "gemini-3.6-flash",
    "openrouter": "nvidia/nemotron-3-super-120b-a12b:free",
    "openai": "gpt-4o-mini",
}

_last_working_index = 0


def _split_models(value: str | None, default: str) -> list[str]:
    models = [m.strip() for m in (value or "").split(",") if m.strip()]
    return models or [default]


def _provider_chain() -> list[tuple[str, str, str, str]]:
    chain: list[tuple[str, str, str, str]] = []
    providers = [
        ("GROQ_API_KEY", "https://api.groq.com/openai/v1", "GROQ_MODEL", "groq"),
        ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_MODEL", "gemini"),
        ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1", "OPENROUTER_MODEL", "openrouter"),
        ("OPENAI_API_KEY", os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"), "OPENAI_MODEL", "openai"),
    ]
    for key_var, base_url, model_var, name in providers:
        api_key = os.environ.get(key_var)
        if not api_key:
            continue
        for model in _split_models(os.environ.get(model_var), DEFAULT_PROVIDER_MODELS[name]):
            chain.append((base_url, api_key, model, name))
    return chain


def _extract_json(text: str) -> dict | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    match = re.search(r"\{.*\}", text, flags=re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def llm_refine(description: str, address: str) -> tuple[dict | None, str | None, bool]:
    """Try providers in order. Returns (normalized_fields, provider_name, fallback_used)."""
    global _last_working_index
    chain = _provider_chain()
    if not chain:
        return None, None, False
    categories = ", ".join(CATEGORIES)
    departments = ", ".join(dict.fromkeys(CATEGORIES.values()))
    system_prompt = (
        "You are a municipal report triage assistant. Given a citizen's issue report, respond with "
        "ONLY a JSON object with keys: category (one of: " + categories + "), "
        "severity_score (number 0-10), department (one of: " + departments + "), "
        "summary (one-sentence structured summary), "
        "recommended_action (one short sentence telling city staff what to do next). No extra text."
    )
    user_text = description
    if address.strip():
        user_text += f"\nLocation: {address.strip()}"

    primary_provider = chain[0][3]
    order = list(range(len(chain)))
    start = min(_last_working_index, len(order) - 1)
    order = order[start:] + order[:start]

    data = None
    used = None
    for i in order:
        base_url, api_key, model, name = chain[i]
        try:
            resp = httpx.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_text},
                    ],
                    "temperature": 0,
                },
                timeout=20,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = _extract_json(content)
            if parsed is not None:
                data = parsed
                used = i
                break
        except Exception:
            continue

    if data is None:
        return None, None, True
    _last_working_index = used
    provider = chain[used][3]

    category = data.get("category") if data.get("category") in CATEGORIES else None
    department = data.get("department") or ""
    if department not in departments:
        department = CATEGORIES[category] if category else ""
    try:
        severity_score = max(0.0, min(float(data.get("severity_score", 5)), 10.0))
    except (TypeError, ValueError):
        severity_score = 5.0
    try:
        confidence = max(0.0, min(float(data.get("confidence", 0.85)), 1.0))
    except (TypeError, ValueError):
        confidence = 0.85
    return {
        "category": category,
        "department": department,
        "severity_score": round(severity_score, 1),
        "summary": str(data.get("summary") or "")[:500],
        "recommended_action": str(data.get("recommended_action") or "")[:300],
        "confidence": round(confidence, 2),
    }, provider, provider != primary_provider


def analyze_report(description: str, address: str = "", photo_provided: bool = False) -> dict:
    category, heuristic_confidence = classify_category(description)
    severity_score, severity_band = score_severity(description, category)
    department = CATEGORIES[category]
    summary = build_summary(category, severity_band, description, address, department)
    recommended_action = RECOMMENDED_ACTIONS[severity_band]
    provider = "heuristics"
    fallback_used = False
    source = "heuristic"

    llm, llm_provider, llm_fallback = llm_refine(description, address)
    if llm:
        fallback_used = llm_fallback
        provider = llm_provider
        source = llm_provider
        if llm["category"]:
            category = llm["category"]
            department = llm["department"] or CATEGORIES[category]
        elif llm["department"]:
            department = llm["department"]
        severity_score = llm["severity_score"]
        if severity_score >= 8:
            severity_band = "Critical"
        elif severity_score >= 6:
            severity_band = "High"
        elif severity_score >= 3:
            severity_band = "Medium"
        else:
            severity_band = "Low"
        if llm["summary"]:
            summary = llm["summary"]
        if llm["recommended_action"]:
            recommended_action = llm["recommended_action"]

    notes = []
    if photo_provided:
        notes.append("Photo attached - available for reviewer inspection.")
    if provider == "heuristics":
        fallback_used = llm_fallback
        if llm_fallback:
            notes.append("AI providers unavailable - classified with built-in rule-based triage.")
    if category == "Other" and provider == "heuristics" and heuristic_confidence < 0.2:
        notes.append("Category could not be confidently determined; manual triage recommended.")

    return {
        "category": category,
        "severity": severity_band,
        "department": department,
        "summary": summary,
        "recommended_action": recommended_action,
        "severity_score": severity_score,
        "confidence": round(heuristic_confidence, 2) if provider == "heuristics" else llm["confidence"],
        "provider": provider,
        "fallback_used": fallback_used,
        "source": source,
        "notes": notes,
    }


def similar_text_ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()
