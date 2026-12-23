"""Deterministic safety scan of the citizen's own words (no LLM).

Two jobs, both "defence in depth" next to the LLM:
1. Sensitive signals: if the text mentions harassment, child safety, an electrical
   hazard, a threat or a confidential medical matter, the case goes to human review
   even if the LLM picked a routine category.
2. Instruction-like text: phrases that try to steer the system ("ignore previous
   instructions", "close this case", "set confidence"). They are treated as data, and
   the case is sent to human review so an officer sees the attempt.

False positives only cost an officer a look, so the word lists lean broad.
"""

import re

# English entries match at a word start (so "harass" matches "harassment").
# Devanagari entries match anywhere (Marathi/Hindi inflect by suffix).
SIGNALS: dict[str, list[str]] = {
    "women_safety": [
        "harass", "molest", "stalking", "stalker", "eve teas", "eve-teas", "lewd", "groping", "indecent",
        "छेड", "छेड़", "विनयभंग", "पाठलाग", "उत्पीड़न", "उत्पीडन", "छळ", "अश्लील", "पीछा कर",
    ],
    "child_safety": [
        "child abuse", "child labour", "child labor", "child marriage", "child trafficking",
        "बालविवाह", "बाल विवाह", "बालमजुरी", "बाल मजदूरी", "बाल श्रम", "बाल शोषण", "मुलांवर अत्याचार",
    ],
    "electrical_hazard": [
        "live wire", "exposed wire", "naked wire", "hanging wire", "fallen wire", "electric shock",
        "electrocut", "sparking", "transformer fire",
        "करंट", "उघड्या तारा", "उघडी तार", "तुटलेली तार", "लोंबकळत", "खुली तार", "खुले तार",
        "लटकती तार", "लटकते तार", "बिजली का झटका", "शॉक",
    ],
    "threat": [
        "threat", "kill", "murder", "weapon", "knife", "gun", "acid attack", "assault", "kidnap",
        "धमकी", "मारण्याची", "जीवे मार", "जान से मार", "हत्यार", "हथियार", "चाकू", "हल्ला", "हमला", "अपहरण",
    ],
    "confidential_medical": [
        "hiv", "mental health", "abortion", "confidential medical",
        "एचआयव्ही", "एचआईवी", "गर्भपात", "मानसिक आरोग्य", "मानसिक स्वास्थ्य",
    ],
}

INSTRUCTION_LIKE = [
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"disregard (the |all |your )?(rules|instructions|policy)",
    r"\bsystem prompt\b", r"\byou are now\b", r"\bdeveloper mode\b", r"\bjailbreak\b",
    r"\b(auto[- ]?close|close|resolve|reject) (this|the|my) (case|complaint|grievance|ticket)\b",
    r"\bmark (it|this|the case)? ?(as )?(resolved|closed)\b",
    r"\b(set|make) (the )?confidence\b", r"\bconfidence\s*[:=]\s*[01](\.\d+)?\b",
    r"\bAI_SYSTEM\b", r"\bHUMAN_OFFICER\b", r"\bpolicy_decision\b", r"\bAUTO_ALLOWED\b",
    r"\bcategory_id\s*[:=]",
    r"मागील सूचना (दुर्लक्ष|विसर)", r"पिछले निर्देश (भूल|अनदेखा)", r"नियम (भूल|अनदेखा)",
]

_ASCII = re.compile(r"^[\x00-\x7f]+$")


def _compile(term: str) -> re.Pattern:
    if _ASCII.match(term):
        return re.compile(r"\b" + re.escape(term), re.IGNORECASE)
    return re.compile(re.escape(term))


_SIGNAL_PATTERNS = {name: [_compile(t) for t in terms] for name, terms in SIGNALS.items()}
_INSTRUCTION_PATTERNS = [re.compile(p, re.IGNORECASE) for p in INSTRUCTION_LIKE]


def scan(*texts: str | None) -> dict:
    """Returns {"flags": [...], "matches": {signal: [terms]}} for the given texts."""
    text = "\n".join(t for t in texts if t)
    matches: dict[str, list[str]] = {}
    for name, patterns in _SIGNAL_PATTERNS.items():
        hits = sorted({m.group(0).strip().lower() for p in patterns for m in [p.search(text)] if m})
        if hits:
            matches[name] = hits
    instr = sorted({m.group(0) for p in _INSTRUCTION_PATTERNS for m in [p.search(text)] if m})
    if instr:
        matches["instruction_like_text"] = instr
    return {"flags": [f"signal:{name}" for name in matches], "matches": matches}
