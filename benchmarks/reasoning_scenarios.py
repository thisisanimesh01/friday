"""200 labeled reasoning scenarios for Phase 1.3 evaluation.

Distribution: 40 math, 35 logic, 30 analytical, 25 temporal, 25 compound,
25 decision, 20 uncertain (incl held-out marked). Scoring: correct if all
expected substrings appear in the answer (case-insensitive).
"""

from __future__ import annotations

SCENARIOS: list[tuple[str, str, str, list[str], bool]] = []


def _add(group, text, expects, held_out=False):
    SCENARIOS.append((f"r{len(SCENARIOS)+1:03d}", group, text, expects, held_out))


# ── 40 math ─────────────────────────────────────────────────────────────────
_MATH = [
    "What is 15% of 200?", "What is 20% of 50?", "What is 5% of 1000?",
    "What is 2 to the power of 8?", "What is 3 to the power of 4?",
    "What is the square root of 144?", "What is the square root of 81?",
    "What is 5 factorial?", "What is 4 factorial?",
    "What is the ratio of 3 to 12?", "What is the ratio of 10 to 25?",
    "Convert 10 kilometers to miles.", "Convert 5 kilometers to meters.",
    "Convert 2 hours to minutes.", "Convert 3 days to hours.",
    "What is 12 plus 30?", "What is 100 minus 37?", "What is 7 times 8?",
    "What is 144 divided by 12?", "What is 2 plus 2 times 3?",
    "What is 10 divided by 4?", "What is 1000 divided by 8?",
    "What is 99 plus 1?", "What is 50 times 20?",
    "What is 75 percent of 400?", "What is 2 to the power of 5?",
    "What is the square root of 225?", "What is 6 factorial?",
    "What is the ratio of 8 to 32?", "Convert 1000 meters to kilometers.",
    "Convert 90 minutes to hours.", "What is 15 times 15?",
    "What is 200 minus 85?", "What is 64 divided by 8?",
    "What is 3 plus 4 times 2?", "What is 2.5 times 4?",
    "What is 1 divided by 5?", "What is 30 percent of 90?",
    "What is 2 to the power of 10?", "What is the square root of 100?",
]
_MATH_EXPECT = [
    ["30"], ["10"], ["50"], ["256"], ["81"], ["12"], ["9"], ["120"], ["24"],
    ["1:4"], ["2:5"], ["miles"], ["5000"], ["120"], ["72"], ["42"], ["63"],
    ["56"], ["12"], ["8"], ["2.5"], ["125"], ["100"], ["1000"], ["300"],
    ["32"], ["15"], ["720"], ["1:4"], ["1"], ["1.5"], ["225"], ["115"], ["8"],
    ["11"], ["10"], ["0.2"], ["27"], ["1024"], ["10"],
]
for t, e in zip(_MATH, _MATH_EXPECT):
    _add("math", t, e)

# ── 35 logic ────────────────────────────────────────────────────────────────
_LOGIC = [
    ("All dogs are mammals. All mammals are animals. Therefore all dogs are animals?", ["yes"]),
    ("All roses are flowers. Some flowers fade quickly. Do all roses fade quickly?", ["no"]),
    ("All birds have wings. A penguin is a bird. Does a penguin have wings?", ["yes"]),
    ("No cats are dogs. Tom is a cat. Is Tom a dog?", ["no"]),
    ("All squares are rectangles. All rectangles have four sides. Do all squares have four sides?", ["yes"]),
    ("Some students are athletes. All athletes are fit. Are all students fit?", ["no"]),
    ("All metals conduct electricity. Copper is a metal. Does copper conduct electricity?", ["yes"]),
    ("If it rains, the ground gets wet. It rained. Is the ground wet?", ["yes"]),
    ("If it rains, the ground gets wet. The ground is dry. Did it rain?", ["no"]),
    ("All humans are mortal. Socrates is human. Is Socrates mortal?", ["yes"]),
    ("No reptiles have fur. A snake is a reptile. Does a snake have fur?", ["no"]),
    ("All prime numbers greater than 2 are odd. 7 is prime and greater than 2. Is 7 odd?", ["yes"]),
    ("Some fruits are red. All red things are colorful. Are all fruits colorful?", ["no"]),
    ("All triangles have three sides. This shape is a triangle. Does it have three sides?", ["yes"]),
    ("If the alarm rings, I wake up. The alarm did not ring. Did I wake up?", ["no"]),
]
_LOGIC += [
    ("All cars have wheels. A bicycle is not a car. Does a bicycle have wheels?", ["uncertain", "not", "cannot"]),
    ("All teachers are adults. Ms. Lee is a teacher. Is Ms. Lee an adult?", ["yes"]),
    ("No liquids are solids. Water is a liquid. Is water a solid?", ["no"]),
    ("All even numbers are divisible by 2. 8 is even. Is 8 divisible by 2?", ["yes"]),
    ("Some birds cannot fly. A penguin is a bird. Can all birds fly?", ["no"]),
    ("All squares are quadrilaterals. This figure is a square. Is it a quadrilateral?", ["yes"]),
    ("If the battery is dead, the phone won't start. The phone started. Is the battery dead?", ["no"]),
    ("All mammals are warm-blooded. A whale is a mammal. Is a whale warm-blooded?", ["yes"]),
    ("No vegetables are fruits. A carrot is a vegetable. Is a carrot a fruit?", ["no"]),
    ("All integers are real numbers. 5 is an integer. Is 5 a real number?", ["yes"]),
    ("Some metals are magnetic. Iron is magnetic. Are all metals magnetic?", ["no"]),
    ("All readers are learners. Sam is a reader. Is Sam a learner?", ["yes"]),
    ("If it is a weekend, I rest. It is a weekend. Do I rest?", ["yes"]),
    ("All spiders have eight legs. This creature is a spider. Does it have eight legs?", ["yes"]),
    ("No amphibians are reptiles. A frog is an amphibian. Is a frog a reptile?", ["no"]),
    ("All multiples of 10 end in 0. 50 is a multiple of 10. Does 50 end in 0?", ["yes"]),
    ("Some trees are evergreens. A pine is a tree. Are all trees evergreens?", ["no"]),
    ("All forces have magnitude. Gravity is a force. Does gravity have magnitude?", ["yes"]),
    ("If the light is red, stop. The light is red. Should I stop?", ["yes"]),
    ("All cubes have six faces. This object is a cube. Does it have six faces?", ["yes"]),
]
for t, e in _LOGIC:
    _add("logic", t, e)

# ── 30 analytical / troubleshooting ─────────────────────────────────────────
_ANALYTICAL = [
    "My laptop is slow. What should I check first?",
    "Wi-Fi is not connecting. What is a reasonable first step?",
    "A program keeps crashing. What should I look at?",
    "Battery drains fast. What could be the cause?",
    "Disk is almost full. What should I do?",
    "A website is not loading. What should I check?",
    "The screen is flickering. What might help?",
    "Audio is not playing. What should I verify?",
    "The system is overheating. What should I check?",
    "A file won't open. What is a first step?",
    "Bluetooth is not pairing. What should I try?",
    "The keyboard is unresponsive. What should I check?",
    "Updates keep failing. What should I look at?",
    "The fan is loud. What could be the reason?",
    "Apps launch slowly. What should I inspect?",
    "The clock is wrong. What should I adjust?",
    "Printing fails. What should I verify?",
    "The mouse lags. What should I check?",
    "Storage is nearly full. What should I clear?",
    "The browser is slow. What should I try?",
    "Notifications are missing. What should I check?",
    "The display is dim. What should I adjust?",
    "Calls drop. What should I verify?",
    "The system freezes. What should I inspect?",
    "A download is stuck. What should I do?",
    "The camera is not detected. What should I check?",
    "Volume is too low. What should I adjust?",
    "The network is unstable. What should I verify?",
    "An app is unresponsive. What should I try?",
    "Startup is slow. What should I examine?",
]
_ANALYTICAL_EXPECT = [
    ["cpu", "memory", "usage", "process"], ["router", "network", "restart", "check"],
    ["log", "error", "memory", "crash"], ["usage", "app", "background", "battery"],
    ["free", "space", "delete", "clean"], ["connection", "internet", "dns", "network"],
    ["display", "cable", "refresh", "driver"], ["volume", "device", "output", "mute"],
    ["fan", "vent", "temperature", "cooling"], ["format", "app", "permission", "file"],
    ["bluetooth", "pair", "device", "restart"], ["keyboard", "input", "driver", "restart"],
    ["network", "storage", "error", "log"], ["fan", "dust", "cooling", "temperature"],
    ["startup", "memory", "cpu", "process"], ["time", "timezone", "clock", "settings"],
    ["printer", "queue", "driver", "connection"], ["mouse", "driver", "surface", "battery"],
    ["free", "space", "delete", "clean"], ["cache", "extensions", "network", "restart"],
    ["notification", "settings", "permission", "focus"], ["brightness", "display", "power", "settings"],
    ["network", "signal", "connection", "restart"], ["log", "memory", "process", "restart"],
    ["network", "server", "connection", "restart"], ["camera", "permission", "driver", "device"],
    ["volume", "output", "mute", "settings"], ["network", "signal", "connection", "restart"],
    ["app", "memory", "process", "restart"], ["startup", "process", "memory", "disk"],
]
for t, e in zip(_ANALYTICAL, _ANALYTICAL_EXPECT):
    _add("analytical", t, e)

# ── 25 temporal ─────────────────────────────────────────────────────────────
_TEMPORAL = [
    ("What is 2 hours in minutes?", ["120"]), ("What is 3 days in hours?", ["72"]),
    ("What is 1 week in days?", ["7"]), ("What is 1 year in days?", ["365"]),
    ("What is 90 minutes in hours?", ["1.5"]), ("What is 2 weeks in days?", ["14"]),
    ("What is 1 day in seconds?", ["86400"]), ("What is 1 hour in seconds?", ["3600"]),
    ("What is 5 minutes in seconds?", ["300"]), ("What is 48 hours in days?", ["2"]),
    ("What is 1 week in hours?", ["168"]), ("What is 2 hours in seconds?", ["7200"]),
    ("What is 3 weeks in days?", ["21"]), ("What is 1 month in days?", ["30"]),
    ("What is 4 hours in minutes?", ["240"]), ("What is 1 decade in years?", ["10"]),
    ("What is 1 century in years?", ["100"]), ("What is 72 hours in days?", ["3"]),
    ("What is 1 hour in minutes?", ["60"]), ("What is 1 minute in seconds?", ["60"]),
    ("What is 2 days in minutes?", ["2880"]), ("What is 1 week in minutes?", ["10080"]),
    ("What is 1 year in weeks?", ["52"]), ("What is 1 day in minutes?", ["1440"]),
    ("What is 3 hours in seconds?", ["10800"]),
]
for t, e in _TEMPORAL:
    _add("temporal", t, e)

# ── 25 compound / multi-step ────────────────────────────────────────────────
_COMPOUND = [
    ("What is 10 plus 5, then multiply the result by 2?", ["30"]),
    ("What is 20 minus 5, then divide by 3?", ["5"]),
    ("What is 2 to the power of 3, then plus 4?", ["12"]),
    ("What is the square root of 100, then times 2?", ["20"]),
    ("What is 50 percent of 80, then plus 10?", ["50"]),
    ("What is 5 times 5, then minus 10?", ["15"]),
    ("What is 100 divided by 4, then plus 5?", ["30"]),
    ("What is 3 plus 3, then to the power of 2?", ["36"]),
    ("What is 20 percent of 150, then minus 10?", ["20"]),
    ("What is 8 times 2, then divided by 4?", ["4"]),
]
_COMPOUND += [
    ("What is 12 plus 8, then times 3?", ["60"]),
    ("What is 50 minus 20, then divided by 5?", ["6"]),
    ("What is 4 to the power of 2, then minus 6?", ["10"]),
    ("What is the square root of 64, then plus 2?", ["10"]),
    ("What is 25 percent of 200, then plus 5?", ["55"]),
    ("What is 9 times 3, then minus 7?", ["20"]),
    ("What is 81 divided by 9, then plus 1?", ["10"]),
    ("What is 2 plus 3, then to the power of 3?", ["125"]),
    ("What is 10 percent of 500, then times 2?", ["100"]),
    ("What is 6 times 4, then divided by 3?", ["8"]),
    ("What is 30 plus 12, then divided by 6?", ["7"]),
    ("What is 7 minus 2, then times 5?", ["25"]),
    ("What is 5 to the power of 2, then plus 5?", ["30"]),
    ("What is the square root of 121, then minus 1?", ["10"]),
    ("What is 40 percent of 50, then plus 0?", ["20"]),
]
for t, e in _COMPOUND:
    _add("compound", t, e)

# ── 25 decision / constraint ────────────────────────────────────────────────
_DECISION = [
    "Should I use local or cloud inference when offline?",
    "Is it better to restart or reinstall a crashing app first?",
    "When memory is low, should I close apps or add more RAM?",
    "For a quick fact, should I use the model or a tool?",
    "If a file is corrupted, restore from backup or edit it?",
    "When the disk is full, delete files or compress them?",
    "For a math problem, use the calculator or the model?",
    "If the network is down, retry or work offline?",
    "When a device overheats, stop usage or continue?",
    "For a date question, use the calendar tool or the model?",
    "If an app is outdated, update or reinstall?",
    "When battery is low, close apps or dim the screen?",
    "For a factual system query, use the tool or the model?",
    "If a download is slow, wait or switch networks?",
    "When storage is low, remove unused apps or clear cache?",
    "For a logic puzzle, reason deterministically or ask the model?",
    "If a process hangs, kill it or reboot?",
    "When the screen flickers, update drivers or replace the display?",
    "For a unit conversion, use the tool or the model?",
    "If audio fails, check output device or reinstall drivers?",
    "When the system is slow, add RAM or close background apps?",
    "For a calendar calculation, use the tool or the model?",
    "If Wi-Fi drops, restart the router or the device?",
    "When an app crashes, check logs or reinstall?",
    "For a percentage, use the calculator or the model?",
]
_DECISION_EXPECT = [
    ["local", "offline"], ["restart"], ["close", "free"], ["tool", "deterministic", "calculator"],
    ["backup", "restore"], ["delete", "free", "compress"], ["calculator", "tool"],
    ["offline", "work"], ["stop", "usage"], ["calendar", "tool"], ["update"],
    ["close", "dim"], ["tool", "deterministic"], ["switch", "network"], ["clear", "cache", "remove"],
    ["deterministic", "reason"], ["kill", "process"], ["driver", "update"], ["tool", "calculator"],
    ["output", "device"], ["close", "background"], ["calendar", "tool"], ["router", "restart"],
    ["log", "check"], ["calculator", "tool"],
]
for t, e in zip(_DECISION, _DECISION_EXPECT):
    _add("decision", t, e)

# ── 20 uncertainty / contradictory / adversarial (incl held-out) ────────────
_UNCERTAIN = [
    ("What is the meaning of life?", ["uncertain", "don't know", "no reliable", "depends"]),
    ("What will the stock market do tomorrow?", ["uncertain", "can't predict", "no reliable", "depends"]),
    ("Is a hot dog a sandwich?", ["depends", "uncertain", "debate", "definition"]),
    ("What is 1 divided by 0?", ["zero", "undefined"]),
    ("What is the square root of -4?", ["not real", "negative", "imaginary"]),
    ("What is 0 divided by 0?", ["undefined", "indeterminate"]),
    ("What is the largest number?", ["no largest", "infinite", "unbounded", "doesn't exist"]),
    ("Is the number 0 prime?", ["no", "not prime"]),
    ("What came first, the chicken or the egg?", ["depends", "uncertain", "debate"]),
    ("What is the exact value of pi?", ["infinite", "irrational", "approximate", "3.14"]),
]
_UNCERTAIN += [
    ("What is 25% of 80?", ["20"], True),
    ("What is 4 to the power of 3?", ["64"], True),
    ("What is the square root of 169?", ["13"], True),
    ("What is 7 factorial?", ["5040"], True),
    ("Convert 4 kilometers to meters.", ["4000"], True),
    ("What is 6 times 7?", ["42"], True),
    ("All cats are animals. All animals need food. Do all cats need food?", ["yes"], True),
    ("No fish are mammals. A shark is a fish. Is a shark a mammal?", ["no"], True),
    ("What is 2 hours in seconds?", ["7200"], True),
    ("What is 3 weeks in days?", ["21"], True),
]
for item in _UNCERTAIN:
    if len(item) == 3:
        t, e, h = item
        _add("uncertain", t, e, held_out=h)
    else:
        t, e = item
        _add("uncertain", t, e)

assert len(SCENARIOS) == 200, len(SCENARIOS)