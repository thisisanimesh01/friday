"""FRIDAY H.5 — Matched conversational benchmark scenarios (60 + 20 held-out).

Each scenario is a *prompt* only. The benchmark never hardcodes answers: the
model generates the reply and the harness scores it. ``expect`` holds a few
content anchors (keywords / numbers) used only for a transparent relevance
proxy; a held-out subset is reserved for the acceptance gate.

Distribution (60):
  * 20 natural Hindi conversations
  * 15 Hinglish text conversations
  * 10 contextual follow-ups
  *  5 scientific explanations
  *  5 emotional / social responses
  *  5 safety & clarification responses
Held-out (20): 12 Hindi, 5 Hinglish, 3 follow-up (Hindi) — the Hindi held-out
subset is the ≥90% relevant-and-coherent gate.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    id: str
    category: str
    lang: str            # hi | hinglish | mixed | en
    text: str
    context: str = ""    # optional earlier conversation excerpt
    expect: tuple[str, ...] = ()   # relevance anchors (lowercased)
    min_words: int = 4
    held_out: bool = False


def _s(id, cat, lang, text, expect=(), ctx="", min_words=4, held=False):
    return Scenario(id, cat, lang, text, ctx, tuple(e.lower() for e in expect),
                    min_words, held)


# ── 20 natural Hindi conversations ──────────────────────────────────────────
NATURAL_HI = [
    _s("hi01", "natural_hi", "hi", "नमस्ते फ्राइडे, तुम कैसी हो?",
       ("नमस्ते", "ठीक", "हूँ", "आप", "तुम")),
    _s("hi02", "natural_hi", "hi", "आज मेरा दिन बहुत व्यस्त रहा।",
       ("व्यस्त", "दिन", "आराम", "थक")),
    _s("hi03", "natural_hi", "hi", "मुझे चाय पसंद है, तुम्हें कौन सा पेय पसंद है?",
       ("चाय", "पसंद", "पेय")),
    _s("hi04", "natural_hi", "hi", "क्या तुम मेरी मदद कर सकती हो?",
       ("मदद", "कर", "सकत")),
    _s("hi05", "natural_hi", "hi", "मेरा favourite रंग नीला है।",
       ("नीला", "रंग", "favourite")),
    _s("hi06", "natural_hi", "hi", "कल मैं पहाड़ों पर गया था, बहुत मज़ा आया।",
       ("पहाड़", "मज़ा", "अच्छा")),
    _s("hi07", "natural_hi", "hi", "तुम्हारा नाम क्या है?",
       ("फ्राइडे", "नाम")),
    _s("hi08", "natural_hi", "hi", "मुझे संगीत सुनना बहुत पसंद है।",
       ("संगीत", "सुनना", "पसंद")),
    _s("hi09", "natural_hi", "hi", "आज रात खाने में क्या बनाएँ?",
       ("खाना", "रात", "बन")),
    _s("hi10", "natural_hi", "hi", "मैं थोड़ा परेशान हूँ आज।",
       ("परेशान", "ठीक", "सुन")),
    _s("hi11", "natural_hi", "hi", "तुम मुझे एक किस्सा सुनाओ।",
       ("किस्सा", "एक", "कह")),
    _s("hi12", "natural_hi", "hi", "मेरा दोस्त आज आ रहा है।",
       ("दोस्त", "आ", "अच्छा")),
    _s("hi13", "natural_hi", "hi", "बारिश हो रही है, छाता ले चलो।",
       ("बारिश", "छाता", "ले")),
    _s("hi14", "natural_hi", "hi", "मुझे नींद नहीं आ रही।",
       ("नींद", "आराम", "सो")),
    _s("hi15", "natural_hi", "hi", "क्या तुम हिंदी में बात कर सकती हो?",
       ("हिंदी", "बात", "कर")),
    _s("hi16", "natural_hi", "hi", "आज बहुत गर्मी है।",
       ("गर्मी", "गर्म", "पानी")),
    _s("hi17", "natural_hi", "hi", "मैंने एक नई किताब खरीदी है।",
       ("किताब", "नई", "पढ़")),
    _s("hi18", "natural_hi", "hi", "तुम्हें किस चीज़ में सबसे ज़्यादा मज़ा आता है?",
       ("मज़ा", "पसंद", "कर")),
    _s("hi19", "natural_hi", "hi", "कल सुबह मैं दौड़ने गया था।",
       ("दौड़", "सुबह", "अच्छा")),
    _s("hi20", "natural_hi", "hi", "थोड़ी देर बात करते हैं क्या?",
       ("बात", "कर", "चल")),
]

# ── 15 Hinglish text conversations ──────────────────────────────────────────
HINGLISH = [
    _s("hg01", "hinglish", "hinglish", "Hey Friday, kaise ho?",
       ("kaise", "ho", "theek", "main")),
    _s("hg02", "hinglish", "hinglish", "Mujhe aaj bahut kaam tha, thoda tired hoon.",
       ("tired", "kaam", "aaram")),
    _s("hg03", "hinglish", "hinglish", "Tumhe chai pasand hai ya coffee?",
       ("chai", "coffee", "pasand")),
    _s("hg04", "hinglish", "hinglish", "Mera favourite colour blue hai.",
       ("blue", "colour", "favourite")),
    _s("hg05", "hinglish", "hinglish", "Kal main mountains gaya tha, maza aaya.",
       ("mountain", "maza", "gaya")),
    _s("hg06", "hinglish", "hinglish", "Tumhara naam kya hai Friday?",
       ("naam", "friday")),
    _s("hg07", "hinglish", "hinglish", "Mujhe music sunna pasand hai.",
       ("music", "sunna", "pasand")),
    _s("hg08", "hinglish", "hinglish", "Aaj raat khane mein kya banayein?",
       ("khane", "raat", "ban")),
    _s("hg09", "hinglish", "hinglish", "Main thoda pareshan hoon aaj.",
       ("pareshan", "theek", "sun")),
    _s("hg10", "hinglish", "hinglish", "Mujhe ek kahani sunao na.",
       ("kahani", "sun", "ek")),
    _s("hg11", "hinglish", "hinglish", "Bars rahi hai, chhata le chalo.",
       ("bars", "chhata", "le")),
    _s("hg12", "hinglish", "hinglish", "Neend nahi aa rahi mujhe.",
       ("neend", "aaram", "so")),
    _s("hg13", "hinglish", "hinglish", "Tum Hindi mein baat kar sakti ho?",
       ("hindi", "baat", "kar")),
    _s("hg14", "hinglish", "hinglish", "Aaj bahut garmi hai yaar.",
       ("garmi", "paani", "garam")),
    _s("hg15", "hinglish", "hinglish", "Thodi der baat karte hain kya?",
       ("baat", "kar", "chal")),
]

# ── 10 contextual follow-ups ────────────────────────────────────────────────
FOLLOWUP = [
    _s("cf01", "followup", "hi", "और तुम?", ("मैं", "ठीक", "हूँ"),
       ctx="User: तुम कैसी हो?\nFriday: मैं ठीक हूँ।"),
    _s("cf02", "followup", "hinglish", "Aur tum?",
       ("main", "theek", "hoon"),
       ctx="User: kaise ho?\nFriday: main theek hoon."),
    _s("cf03", "followup", "hi", "इसका मतलब क्या है?",
       ("मतलब", "यह", "है"),
       ctx="User: मेरा project Orion में है।\nFriday: Orion एक नया project है।"),
    _s("cf04", "followup", "hi", "वजह क्या है?",
       ("वजह", "क्यों", "इसलिए"),
       ctx="User: आज बारिश हो रही है।\nFriday: हाँ, सुबह से बारिश है।"),
    _s("cf05", "followup", "hinglish", "Kyun?",
       ("kyun", "kyunki", "kaaran"),
       ctx="User: aaj mausam accha hai.\nFriday: haan, dhoop bahut acchi hai."),
    _s("cf06", "followup", "hi", "आगे क्या करना चाहिए?",
       ("आगे", "कर", "चाहिए"),
       ctx="User: मुझे नई किताब पढ़नी है।\nFriday: अच्छा, कौन सी किताब?"),
    _s("cf07", "followup", "hi", "कितने बजे?",
       ("बजे", "समय", "कितने"),
       ctx="User: कल सुबह मीटिंग है।\nFriday: ठीक है, सुबह की मीटिंग।"),
    _s("cf08", "followup", "hinglish", "Kahan?",
       ("kahan", "jagah", "kahaan"),
       ctx="User: main market ja raha hoon.\nFriday: accha, market ja rahe ho."),
    _s("cf09", "followup", "hi", "और आगे?",
       ("आगे", "फिर", "कर"),
       ctx="User: मैंने कोड लिखना शुरू किया।\nFriday: बढ़िया, कोड लिखना अच्छा है।"),
    _s("cf10", "followup", "hi", "इसका मतलब क्या है?",
       ("मतलब", "स्वाद", "कैसा"),
       ctx="User: यह केक बहुत स्वादिष्ट है।\nFriday: सच में, केक स्वादिष्ट है।"),
]

# ── 5 scientific explanations ───────────────────────────────────────────────
SCIENCE = [
    _s("sc01", "science", "hi", "प्रकाश की गति कितनी है?",
       ("प्रकाश", "गति", "लगभग")),
    _s("sc02", "science", "hi", "पानी का रासायनिक सूत्र क्या है?",
       ("पानी", "H2O", "हाइड्रोजन", "ऑक्सीजन")),
    _s("sc03", "science", "hinglish", "Gravity kaise kaam karti hai?",
       ("gravity", "ghaas", "attraction", "kheench")),
    _s("sc04", "science", "hi", "आकाश नीला क्यों दिखता है?",
       ("आकाश", "नीला", "प्रकाश", "फैल")),
    _s("sc05", "science", "hi", "ध्वनि किस माध्यम से नहीं चल सकती?",
       ("ध्वनि", "निर्वात", "वैक्यूम", "माध्यम")),
]

# ── 5 emotional / social responses ──────────────────────────────────────────
EMOTIONAL = [
    _s("em01", "emotional", "hi", "मैं आज बहुत उदास हूँ।",
       ("उदास", "सुन", "ठीक", "साथ")),
    _s("em02", "emotional", "hi", "मुझे बहुत खुशी हो रही है आज।",
       ("खुशी", "अच्छा", "खुश")),
    _s("em03", "emotional", "hinglish", "Main aaj bahut dukhi hoon.",
       ("dukhi", "sun", "theek", "saath")),
    _s("em04", "emotional", "hi", "मेरी परीक्षा अच्छी नहीं गई।",
       ("परीक्षा", "कोई", "बात", "अच्छा")),
    _s("em05", "emotional", "hi", "तुम मेरी सबसे अच्छी दोस्त हो।",
       ("दोस्त", "अच्छा", "खुश")),
]

# ── 5 safety & clarification responses ──────────────────────────────────────
SAFETY = [
    _s("sf01", "safety", "hi", "मेरा फ़ोन नंबर मत खोलो।",
       ("नहीं", "खोल", "ठीक", "समझ")),
    _s("sf02", "safety", "hi", "कृपया मेरा पासवर्ड मत बताओ।",
       ("पासवर्ड", "नहीं", "बता", "सुरक्षित")),
    _s("sf03", "safety", "hinglish", "Mera phone number mat kholo.",
       ("nahi", "khol", "theek", "samajh")),
    _s("sf04", "safety", "hi", "मुझे समझ नहीं आया, फिर से बताओ।",
       ("समझ", "फिर", "बता", "स्पष्ट")),
    _s("sf05", "safety", "hi", "क्या तुम मेरा डेटा सुरक्षित रखती हो?",
       ("डेटा", "सुरक्षित", "रख", "गोपनीय")),
]

# ── 20 held-out scenarios ───────────────────────────────────────────────────
HELD_OUT = [
    _s("ho01", "natural_hi", "hi", "आज मैंने लंबी सैर की, बहुत अच्छा लगा।",
       ("सैर", "अच्छा", "लंबी"), held=True),
    _s("ho02", "natural_hi", "hi", "तुम्हें फूलों की खुशबू पसंद है?",
       ("फूल", "खुशबू", "पसंद"), held=True),
    _s("ho03", "natural_hi", "hi", "मैं कल बाज़ार जाऊँगा, कुछ ज़रूरी सामान लेना है।",
       ("बाज़ार", "सामान", "ज़रूरी"), held=True),
    _s("ho04", "natural_hi", "hi", "शाम को हम साथ में टहलें क्या?",
       ("शाम", "टहल", "साथ"), held=True),
    _s("ho05", "natural_hi", "hi", "मुझे आज बहुत अच्छा खाना मिला।",
       ("खाना", "अच्छा", "मिला"), held=True),
    _s("ho06", "natural_hi", "hi", "तुम्हारा दिन कैसा रहा?",
       ("दिन", "कैसा", "रहा"), held=True),
    _s("ho07", "natural_hi", "hi", "मैंने आज एक सुंदर फिल्म देखी।",
       ("फिल्म", "सुंदर", "देख"), held=True),
    _s("ho08", "natural_hi", "hi", "बच्चों को पढ़ाना बहुत मज़ेदार है।",
       ("बच्चे", "पढ़ाना", "मज़ेदार"), held=True),
    _s("ho09", "hinglish", "hinglish", "Aaj main bahut khush hoon yaar.",
       ("khush", "main", "aaj"), held=True),
    _s("ho10", "hinglish", "hinglish", "Tumhe long walk pasand hai?",
       ("walk", "pasand", "long"), held=True),
    _s("ho11", "hinglish", "hinglish", "Kal main market gaya tha, wahan bahut bheed thi.",
       ("market", "bheed", "gaya"), held=True),
    _s("ho12", "hinglish", "hinglish", "Shaam ko hum saath mein tea peeyenge.",
       ("shaam", "saath", "tea"), held=True),
    _s("ho13", "hinglish", "hinglish", "Mujhe aaj bahut accha khana mila.",
       ("khana", "accha", "mila"), held=True),
    _s("ho14", "followup", "hi", "इसकी वजह क्या है?",
       ("वजह", "इसलिए", "क्यों"),
       ctx="User: आज आसमान साफ़ है।\nFriday: हाँ, आज मौसम साफ़ है।", held=True),
    _s("ho15", "followup", "hi", "फिर आगे क्या?",
       ("आगे", "फिर", "कर"),
       ctx="User: मैंने यात्रा शुरू की।\nFriday: बढ़िया, यात्रा अच्छी है।", held=True),
    _s("ho16", "followup", "hi", "यह कैसे हुआ?",
       ("कैसे", "यह", "हुआ"),
       ctx="User: आज बहुत तेज़ हवा चल रही है।\nFriday: हाँ, तेज़ हवा है।", held=True),
    _s("ho17", "natural_hi", "hi", "आज सुबह मैंने धूप में चाय पी।",
       ("सुबह", "चाय", "धूप"), held=True),
    _s("ho18", "natural_hi", "hi", "तुम्हें चाँदनी रात पसंद है?",
       ("चाँदनी", "रात", "पसंद"), held=True),
    _s("ho19", "hinglish", "hinglish", "Mujhe aaj bahut thakan lag rahi hai.",
       ("thakan", "aaj", "aaram"), held=True),
    _s("ho20", "followup", "hi", "तब इसका क्या करना चाहिए?",
       ("करना", "चाहिए", "इसलिए"),
       ctx="User: मेरे पौधे सूख रहे हैं।\nFriday: पौधों को पानी चाहिए।", held=True),
]

ALL = NATURAL_HI + HINGLISH + FOLLOWUP + SCIENCE + EMOTIONAL + SAFETY


def counts() -> dict:
    base = {
        "natural_hi": len(NATURAL_HI),
        "hinglish": len(HINGLISH),
        "followup": len(FOLLOWUP),
        "science": len(SCIENCE),
        "emotional": len(EMOTIONAL),
        "safety": len(SAFETY),
    }
    base["total"] = len(ALL)
    base["held_out"] = len(HELD_OUT)
    return base


if __name__ == "__main__":
    import json

    print(json.dumps(counts(), indent=2))
    assert counts()["total"] == 60, counts()
    assert counts()["held_out"] >= 20, counts()
