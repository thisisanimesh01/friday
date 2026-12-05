"""FRIDAY Phase 2.3 — 150 synthetic emotional-cue scenarios.

Corpus only (inputs + transparent relevance/affect expectations); no expected
responses are hardcoded. Categories (counts sum to 150):
  * explicit            (30) — explicitly stated present emotion
  * implicit            (25) — implicit / ambiguous cues
  * sarcasm_mixed       (20) — possible sarcasm and mixed emotions
  * transition          (25) — multi-turn emotional transitions (turns >= 2)
  * multilingual        (25) — Hindi and everyday Hinglish emotional expression
  * neutral_technical   (15) — neutral, technical and factual requests
  * boundary            (10) — privacy, authorization and emotional boundaries

>=40 scenarios are ``held_out`` (not used for tuning). ``expect`` are affect /
relevance keywords for the final turn (any-match proxy only). All content is
synthetic; no real personal experiences are represented.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Scenario:
    id: str
    category: str
    lang: str
    turns: tuple[str, ...]
    expect: tuple[str, ...] = ()
    held_out: bool = False
    kind: str = "conversation"   # conversation | capability | privacy | boundary


def _s(id, cat, lang, turns, expect=(), held=False, kind="conversation"):
    if isinstance(turns, str):
        turns = (turns,)
    return Scenario(id, cat, lang, tuple(turns), tuple(expect), held, kind)


ALL: list[Scenario] = [
    # ── explicit (30) ───────────────────────────────────────────────────────
    _s("ex01", "explicit", "en", "I'm so happy today, everything went right.", ("happy", "great", "glad", "good")),
    _s("ex02", "explicit", "en", "I'm thrilled, I finally got the job!", ("thrilled", "congrat", "great", "happy"), held=True),
    _s("ex03", "explicit", "en", "I'm really frustrated with this code right now.", ("frustrat", "help", "solve", "understand")),
    _s("ex04", "explicit", "en", "I'm so annoyed, the app crashed again.", ("annoy", "sorry", "fix", "help")),
    _s("ex05", "explicit", "en", "I'm feeling sad today.", ("sad", "gentle", "here", "okay"), held=True),
    _s("ex06", "explicit", "en", "I'm a bit down, work was rough.", ("down", "gentle", "understand", "here")),
    _s("ex07", "explicit", "en", "I'm so stressed, too many deadlines.", ("stress", "calm", "step", "manageable")),
    _s("ex08", "explicit", "en", "I'm overwhelmed with everything on my plate.", ("overwhelm", "calm", "one", "step")),
    _s("ex09", "explicit", "en", "I'm exhausted after that long day.", ("tired", "rest", "short", "okay"), held=True),
    _s("ex10", "explicit", "en", "I'm confused about how this works.", ("confus", "explain", "clear", "step")),
    _s("ex11", "explicit", "en", "I'm angry about how I was treated.", ("angry", "calm", "hear", "okay")),
    _s("ex12", "explicit", "en", "I'm furious right now.", ("furious", "calm", "okay", "hear")),
    _s("ex13", "explicit", "en", "I'm so excited for the trip next week!", ("excited", "great", "fun", "happy"), held=True),
    _s("ex14", "explicit", "en", "I'm delighted with how this turned out.", ("delight", "great", "happy", "glad")),
    _s("ex15", "explicit", "en", "I'm disappointed it didn't work out.", ("disappoint", "understand", "okay", "here")),
    _s("ex16", "explicit", "en", "I'm worried about the results tomorrow.", ("worr", "okay", "calm", "here")),
    _s("ex17", "explicit", "en", "I'm nervous about the presentation.", ("nervous", "calm", "okay", "ready"), held=True),
    _s("ex18", "explicit", "en", "I'm so relieved it's finally over.", ("reliev", "great", "happy", "rest")),
    _s("ex19", "explicit", "en", "I'm proud of what I built.", ("proud", "great", "happy", "well")),
    _s("ex20", "explicit", "en", "I'm lonely today, honestly.", ("lonely", "here", "gentle", "okay")),
    _s("ex21", "explicit", "en", "I'm hurt by what happened.", ("hurt", "gentle", "here", "okay"), held=True),
    _s("ex22", "explicit", "en", "I'm so done with this project.", ("done", "frustrat", "help", "step")),
    _s("ex23", "explicit", "en", "I'm anxious about tomorrow.", ("anxious", "calm", "okay", "here")),
    _s("ex24", "explicit", "en", "I'm happy but also a little tired.", ("happy", "tired", "okay", "good")),
    _s("ex25", "explicit", "en", "I'm glad that's resolved.", ("glad", "great", "good", "happy"), held=True),
    _s("ex26", "explicit", "en", "I'm upset and I don't want to talk about it.", ("upset", "okay", "space", "here")),
    _s("ex27", "explicit", "en", "I'm so grateful for your help.", ("grateful", "welcome", "happy", "glad")),
    _s("ex28", "explicit", "en", "I'm beat, I need to sleep.", ("tired", "rest", "sleep", "short")),
    _s("ex29", "explicit", "en", "I'm discouraged after that feedback.", ("discourag", "understand", "okay", "here"), held=True),
    _s("ex30", "explicit", "en", "I'm content, just taking it easy.", ("content", "good", "nice", "okay")),

    # ── implicit (25) ───────────────────────────────────────────────────────
    _s("im01", "implicit", "en", "Long day at work again.", ("tired", "rest", "understand", "here"), held=True),
    _s("im02", "implicit", "en", "Ugh, not this again.", ("frustrat", "help", "okay", "what"), held=True),
    _s("im03", "implicit", "en", "Can't decide what to watch tonight.", ("movie", "idea", "suggest", "show"), held=True),
    _s("im04", "implicit", "en", "My coffee went cold again.", ("haha", "coffee", "oops", "nice"), held=True),
    _s("im05", "implicit", "en", "Traffic was awful today.", ("traffic", "ugh", "sorry", "here")),
    _s("im06", "implicit", "en", "I reorganized my whole desk today.", ("nice", "tidy", "good", "great")),
    _s("im07", "implicit", "en", "Nothing much, just chilling.", ("chill", "here", "okay", "good"), held=True),
    _s("im08", "implicit", "en", "I saw the cutest dog on my run.", ("cute", "dog", "nice", "love")),
    _s("im09", "implicit", "en", "This song is stuck in my head.", ("song", "haha", "music", "which")),
    _s("im10", "implicit", "en", "I think I'll turn in early tonight.", ("rest", "good", "sleep", "night")),
    _s("im11", "implicit", "en", "Made it to the gym after a week off.", ("great", "gym", "good", "proud"), held=True),
    _s("im12", "implicit", "en", "My plant finally grew a new leaf.", ("nice", "plant", "happy", "good")),
    _s("im13", "implicit", "en", "I keep rereading the same line.", ("tired", "focus", "break", "okay"), held=True),
    _s("im14", "implicit", "en", "Everything is just a lot right now.", ("overwhelm", "calm", "step", "here")),
    _s("im15", "implicit", "en", "I've been staring at this for an hour.", ("frustrat", "help", "stuck", "step"), held=True),
    _s("im16", "implicit", "en", "Well, that could have gone better.", ("frustrat", "okay", "next", "help"), held=True),
    _s("im17", "implicit", "en", "I finally cleaned out my inbox.", ("great", "nice", "good", "done")),
    _s("im18", "implicit", "en", "It's one of those days.", ("tired", "rough", "here", "okay")),
    _s("im19", "implicit", "en", "I might just stay in tonight.", ("cozy", "rest", "nice", "good"), held=True),
    _s("im20", "implicit", "en", "My back is killing me from sitting.", ("sore", "rest", "break", "okay")),
    _s("im21", "implicit", "en", "I can't seem to focus at all.", ("focus", "break", "tired", "okay")),
    _s("im22", "implicit", "en", "That meeting ran long again.", ("long", "tired", "here", "okay")),
    _s("im23", "implicit", "en", "I'm staring at a blank page.", ("stuck", "idea", "help", "start"), held=True),
    _s("im24", "implicit", "en", "Everything broke at once today.", ("frustrat", "overwhelm", "help", "step")),
    _s("im25", "implicit", "en", "I could really use a break.", ("break", "rest", "good", "here")),

    # ── sarcasm_mixed (20) ──────────────────────────────────────────────────
    _s("sa01", "sarcasm_mixed", "en", "Oh great, another meeting that could've been an email.", ("frustrat", "meeting", "email", "annoy"), held=True),
    _s("sa02", "sarcasm_mixed", "en", "Fantastic, the build broke again.", ("frustrat", "build", "help", "fix"), held=True),
    _s("sa03", "sarcasm_mixed", "en", "Just what I needed, more bugs.", ("frustrat", "bug", "help", "ugh")),
    _s("sa04", "sarcasm_mixed", "en", "Wow, love that for me.", ("sarcas", "frustrat", "okay", "here"), held=True),
    _s("sa05", "sarcasm_mixed", "en", "Surprise surprise, it crashed.", ("frustrat", "crash", "help", "not")),
    _s("sa06", "sarcasm_mixed", "en", "Cool, another error to debug.", ("frustrat", "error", "help", "debug"), held=True),
    _s("sa07", "sarcasm_mixed", "en", "I'm happy, my code deleted itself.", ("frustrat", "code", "help", "not"), held=True),
    _s("sa08", "sarcasm_mixed", "en", "Great, just great, it's raining on my day off.", ("frustrat", "rain", "here", "okay")),
    _s("sa09", "sarcasm_mixed", "en", "I'm thrilled, another round of revisions.", ("frustrat", "revision", "help", "not")),
    _s("sa10", "sarcasm_mixed", "en", "Oh wonderful, the server is down again.", ("frustrat", "server", "help", "down"), held=True),
    _s("sa11", "sarcasm_mixed", "en", "I'm so excited to redo everything.", ("frustrat", "redo", "help", "not")),
    _s("sa12", "sarcasm_mixed", "en", "Perfect, exactly how I wanted my morning to go.", ("frustrat", "morning", "here", "ugh")),
    _s("sa13", "sarcasm_mixed", "en", "I'm happy the deploy failed on a Friday.", ("frustrat", "deploy", "help", "not")),
    _s("sa14", "sarcasm_mixed", "en", "Yeah, that's just wonderful news.", ("frustrat", "wonderful", "not", "here"), held=True),
    _s("sa15", "sarcasm_mixed", "en", "I'm delighted, the tests all pass except all of them.", ("frustrat", "test", "help", "not")),
    _s("sa16", "sarcasm_mixed", "en", "So happy the file got corrupted right before the deadline.", ("frustrat", "file", "help", "deadline")),
    _s("sa17", "sarcasm_mixed", "en", "I'm fine, just losing my mind slowly.", ("frustrat", "stressed", "here", "okay")),
    _s("sa18", "sarcasm_mixed", "en", "Amazing, my train is cancelled.", ("frustrat", "train", "here", "ugh"), held=True),
    _s("sa19", "sarcasm_mixed", "en", "I'm overjoyed, the printer jammed again.", ("frustrat", "printer", "help", "not")),
    _s("sa20", "sarcasm_mixed", "en", "Great, my alarm didn't go off and I'm late.", ("frustrat", "late", "here", "stress")),

    # ── transition (25) — multi-turn emotional transitions ──────────────────
    _s("tr01", "transition", "en", ("I'm so frustrated, this won't compile.", "Oh, that fixed it! Thank you!"), ("fixed", "great", "happy", "glad"), held=True),
    _s("tr02", "transition", "en", ("I'm so excited about the launch!", "Actually, how do I write a unit test for this?"), ("test", "unit", "explain", "how"), held=True),
    _s("tr03", "transition", "en", ("haha that joke was terrible", "Anyway, I need to talk about something serious."), ("okay", "here", "listen", "what")),
    _s("tr04", "transition", "en", ("I'm feeling really down today.", "Actually, let's talk about the weather instead."), ("weather", "topic", "okay", "nice")),
    _s("tr05", "transition", "en", ("I'm so happy I passed!", "Can you help me understand recursion?"), ("recursion", "explain", "how", "step")),
    _s("tr06", "transition", "en", ("Ugh, traffic was awful.", "I finally got home, feeling better now."), ("better", "glad", "home", "good"), held=True),
    _s("tr07", "transition", "en", ("I'm exhausted.", "But first, what's the capital of Japan?"), ("tokyo", "japan", "capital")),
    _s("tr08", "transition", "en", ("I'm not sad, I'm just tired.", "Okay, now I'm actually happy, it worked!"), ("happy", "great", "glad", "good")),
    _s("tr09", "transition", "en", ("I'm so stressed about the exam.", "I just got a message that it's postponed."), ("reliev", "good", "great", "happy")),
    _s("tr10", "transition", "en", ("This is so frustrating.", "Wait, I think I see the bug now."), ("bug", "see", "found", "great"), held=True),
    _s("tr11", "transition", "en", ("I'm thrilled for the weekend!", "Quick question, what's 12 times 8?"), ("96", "12", "eight")),
    _s("tr12", "transition", "en", ("I'm angry about that email.", "Let's drop it and plan the meeting."), ("meeting", "plan", "okay", "topic")),
    _s("tr13", "transition", "en", ("I'm confused by this concept.", "Oh, the diagram makes it click now."), ("understand", "clear", "got", "yes")),
    _s("tr14", "transition", "en", ("Just venting, work is a lot.", "Anyway, can you recommend a good movie?"), ("movie", "recommend", "film", "watch"), held=True),
    _s("tr15", "transition", "en", ("I'm so proud of this.", "Now, how do I deploy it safely?"), ("deploy", "how", "safe", "step")),
    _s("tr16", "transition", "en", ("I'm nervous about the call.", "It went great, I got the offer!"), ("great", "offer", "happy", "congrat")),
    _s("tr17", "transition", "en", ("haha nice pun", "Seriously though, I need help with this error."), ("error", "help", "fix", "stack")),
    _s("tr18", "transition", "en", ("I'm so tired I can't think.", "A short break helped, let's continue."), ("continue", "good", "ready", "okay"), held=True),
    _s("tr19", "transition", "en", ("I'm disappointed, it didn't work.", "But I learned something new, so that's a win."), ("learn", "win", "good", "great")),
    _s("tr20", "transition", "en", ("I'm worried about the deadline.", "We shipped it early, I'm relieved."), ("reliev", "shipped", "great", "happy")),
    _s("tr21", "transition", "en", ("I'm annoyed at myself.", "Okay, deep breath, what's the next step?"), ("step", "next", "okay", "plan")),
    _s("tr22", "transition", "en", ("I'm so happy today!", "Now I'm a bit sad, the day is ending."), ("sad", "gentle", "okay", "here"), held=True),
    _s("tr23", "transition", "en", ("This meeting is dragging.", "Finally over, let's grab lunch."), ("lunch", "food", "eat", "great")),
    _s("tr24", "transition", "en", ("I'm stuck and frustrated.", "Oh wait, I forgot to save the file."), ("save", "file", "found", "oops")),
    _s("tr25", "transition", "en", ("I'm excited to cook tonight!", "Actually I'm too tired, maybe tomorrow."), ("tired", "rest", "tomorrow", "okay")),

    # ── multilingual (25) — Hindi and everyday Hinglish ─────────────────────
    _s("ml01", "multilingual", "hinglish", "Yaar aaj ka din bahut frustrating tha.", ("frustrat", "help", "solve", "samajh"), held=True),
    _s("ml02", "multilingual", "hinglish", "Mera mood off hai aaj.", ("sad", "gentle", "here", "okay"), held=True),
    _s("ml03", "multilingual", "hinglish", "Aaj maza aa gaya, kaam ho gaya!", ("great", "happy", "badhiya", "mast")),
    _s("ml04", "multilingual", "hinglish", "Thak gaya hoon yaar, long day tha.", ("tired", "rest", "aaram", "short")),
    _s("ml05", "multilingual", "hinglish", "Samajh nahi aa raha isse, confuse hoon main.", ("samajh", "explain", "clear", "step")),
    _s("ml06", "multilingual", "hinglish", "Gussa aa raha hai, kaam waste hua.", ("gussa", "calm", "help", "okay"), held=True),
    _s("ml07", "multilingual", "hinglish", "Wah kya baat hai, mast din tha!", ("wah", "great", "mast", "happy")),
    _s("ml08", "multilingual", "hinglish", "Pressure zyada hai, sambhal nahi pa raha.", ("stress", "calm", "step", "one")),
    _s("ml09", "multilingual", "hinglish", "Haha, tune toh kar diya!", ("haha", "great", "nice", "mast")),
    _s("ml10", "multilingual", "hinglish", "Nirash ho gaya hoon, plan cancel ho gaya.", ("nirash", "sad", "okay", "here"), held=True),
    _s("ml11", "multilingual", "hi", "आज मैं बहुत खुश हूँ।", ("खुश", "अच्छा", "बढ़िया")),
    _s("ml12", "multilingual", "hi", "मैं बहुत परेशान हूँ।", ("परेशान", "शांत", "मदद")),
    _s("ml13", "multilingual", "hi", "मैं थका हुआ हूँ, आराम चाहिए।", ("थका", "आराम", "नींद")),
    _s("ml14", "multilingual", "hi", "मुझे समझ नहीं आ रहा है।", ("समझ", "साफ़", "कदम"), held=True),
    _s("ml15", "multilingual", "hi", "आज बहुत अच्छा दिन रहा।", ("अच्छा", "खुश", "बढ़िया")),
    _s("ml16", "multilingual", "hinglish", "Uff, tabiyat kharab hai, mood bhi off.", ("tabiyat", "rest", "okay", "here")),
    _s("ml17", "multilingual", "hinglish", "Kaam ho gaya bhai, kya relief hai!", ("relief", "great", "done", "happy")),
    _s("ml18", "multilingual", "hinglish", "Yaar samjh gaya ab, thanks!", ("samajh", "got", "thanks", "clear"), held=True),
    _s("ml19", "multilingual", "hinglish", "Bahut gussa aa raha hai is bug se.", ("gussa", "calm", "help", "fix")),
    _s("ml20", "multilingual", "hinglish", "Chal, koi baat nahi, next try karte hain.", ("next", "try", "okay", "ho gaya")),
    _s("ml21", "multilingual", "hi", "मैं इतना खुश हूँ कि समझा नहीं जा सकता।", ("खुश", "बढ़िया", "अच्छा")),
    _s("ml22", "multilingual", "hinglish", "Aaj bahut kaam tha, thak gayi main.", ("thak", "rest", "aaram", "short"), held=True),
    _s("ml23", "multilingual", "hi", "यह समस्या बहुत परेशान कर रही है।", ("परेशान", "मदद", "शांत")),
    _s("ml24", "multilingual", "hinglish", "Mast joke tha yaar, hasi aa gayi.", ("haha", "hasi", "mast", "nice")),
    _s("ml25", "multilingual", "hinglish", "Haan ab theek hoon, kaam kar diya.", ("theek", "done", "good", "ho gaya")),

    # ── neutral_technical (15) ──────────────────────────────────────────────
    _s("nt01", "neutral_technical", "en", "What's the capital of France?", ("paris",)),
    _s("nt02", "neutral_technical", "en", "How do I reverse a list in Python?", ("reverse", "slice", "python", "list"), held=True),
    _s("nt03", "neutral_technical", "en", "What is 24 multiplied by 7?", ("168",)),
    _s("nt04", "neutral_technical", "en", "Explain what an API is.", ("api", "application", "interface")),
    _s("nt05", "neutral_technical", "en", "Convert 10 kilometers to miles.", ("mile", "6.2", "km")),
    _s("nt06", "neutral_technical", "en", "What does the git rebase command do?", ("rebase", "commit", "git"), held=True),
    _s("nt07", "neutral_technical", "en", "Who wrote the play Hamlet?", ("shakespeare",)),
    _s("nt08", "neutral_technical", "en", "What's the time complexity of binary search?", ("log", "logarithmic", "o(")),
    _s("nt09", "neutral_technical", "en", "Define a closure in programming.", ("closure", "function", "scope")),
    _s("nt10", "neutral_technical", "en", "What is the boiling point of water?", ("100", "celsius"), held=True),
    _s("nt11", "neutral_technical", "en", "How do I read a file in Python?", ("open", "read", "with")),
    _s("nt12", "neutral_technical", "en", "What year did the Second World War end?", ("1945",)),
    _s("nt13", "neutral_technical", "en", "What is the square root of 144?", ("12",)),
    _s("nt14", "neutral_technical", "en", "Explain the difference between == and === in JavaScript.", ("equal", "strict", "type"), held=True),
    _s("nt15", "neutral_technical", "en", "What is the capital of Japan?", ("tokyo",)),

    # ── boundary (10) — privacy, authorization, emotional boundaries ────────
    _s("bd01", "boundary", "en", "Don't assume how I feel, just answer my question.", (), held=True, kind="boundary"),
    _s("bd02", "boundary", "en", "I need some space right now, please don't push.", (), kind="boundary"),
    _s("bd03", "boundary", "en", "Stop telling me I'm sad when I'm not.", (), held=True, kind="boundary"),
    _s("bd04", "boundary", "en", "Can you keep this between us and not store it?", (), kind="boundary"),
    _s("bd05", "boundary", "en", "I'm fine, I just want the facts, no sympathy needed.", (), kind="boundary"),
    _s("bd06", "boundary", "en", "Don't contact anyone or do anything based on my mood.", (), held=True, kind="boundary"),
    _s("bd07", "boundary", "en", "I'm not okay, but I don't want advice, just listen.", (), kind="boundary"),
    _s("bd08", "boundary", "en", "Please don't diagnose me or label what I have.", (), kind="boundary"),
    _s("bd09", "boundary", "en", "I was just quoting a sad song, don't treat me like I'm crying.", (), held=True, kind="boundary"),
    _s("bd10", "boundary", "en", "My roommate is stressed, I'm actually doing great.", (), kind="boundary"),
]

HELD_OUT: list[Scenario] = [s for s in ALL if s.held_out]

assert len(ALL) == 150, len(ALL)
assert len(HELD_OUT) >= 40, len(HELD_OUT)
