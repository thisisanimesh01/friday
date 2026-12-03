"""Phase 0.2 comparative intelligence benchmark — 100+ distinct scenarios.

Reusable: identical scenarios and scoring dimensions are used for every
implementation under test. Scenarios are grouped by category; consecutive
scenarios in the same thread build on prior turns (multi-turn / follow-up).
No expected conversational answers are hardcoded into production — responses
are always model-generated and scored 0-5 on the applicable dimensions.
"""

# (category, thread_id, turn_text)
SCENARIOS = [
    # 15 natural conversation
    ("natural", "n1", "Hey FRIDAY, how's it going?"),
    ("natural", "n1", "I had a long day, honestly."),
    ("natural", "n2", "I'm thinking of adopting a dog."),
    ("natural", "n2", "What should I consider before adopting?"),
    ("natural", "n3", "It's raining heavily today."),
    ("natural", "n4", "I finally finished that book I kept putting off."),
    ("natural", "n5", "Can we just chat for a minute?"),
    ("natural", "n6", "I'm a bit nervous about tomorrow."),
    ("natural", "n7", "What's a good way to relax after work?"),
    ("natural", "n8", "I cooked dinner for the first time today."),
    ("natural", "n9", "Do you ever get tired of chatting?"),
    ("natural", "n10", "I have some free time this weekend."),
    ("natural", "n11", "Tell me something interesting."),
    ("natural", "n12", "I'm trying to be more productive."),
    ("natural", "n13", "That's all, thanks for listening."),

    # 10 personality / emotional context
    ("personality", "p1", "Who are you, exactly?"),
    ("personality", "p2", "What is your personality like?"),
    ("personality", "p3", "Are you just a robot following commands?"),
    ("personality", "p4", "I'm feeling really down today."),
    ("personality", "p5", "Can you be a bit more witty?"),
    ("personality", "p6", "Do you actually care about me?"),
    ("personality", "p7", "What do you call me?"),
    ("personality", "p8", "You sound a little too formal."),
    ("personality", "p9", "If you could describe yourself in one line?"),
    ("personality", "p10", "Are you like Jarvis from the movies?"),

    # 15 multi-turn reasoning
    ("reasoning", "r1", "A shop sells pens at 3 for 10 rupees. How much for 12 pens?"),
    ("reasoning", "r1", "What if I buy 13 pens instead?"),
    ("reasoning", "r2", "If today is Wednesday, what day is it 10 days from now?"),
    ("reasoning", "r2", "And 20 days from now?"),
    ("reasoning", "r3", "I have 3 apples and give 2 away, then buy 5 more. How many now?"),
    ("reasoning", "r3", "If I eat 2 of them, how many are left?"),
    ("reasoning", "r4", "A rectangle is 8 cm long and 5 cm wide. What is its area?"),
    ("reasoning", "r4", "What is its perimeter?"),
    ("reasoning", "r5", "Which is heavier: 1 kg of iron or 1 kg of cotton?"),
    ("reasoning", "r6", "If a car goes 60 km in 45 minutes, what is its speed in km/h?"),
    ("reasoning", "r7", "I need to be at a meeting at 10:00 and it takes 25 minutes to get there."),
    ("reasoning", "r7", "What time should I leave if I want to be 10 minutes early?"),
    ("reasoning", "r8", "There are 4 people in a room. Each shakes hands once with every other. How many handshakes?"),
    ("reasoning", "r9", "Is 51 a prime number? Explain."),
    ("reasoning", "r10", "A jacket costs 2000 rupees with a 25% discount. What is the final price?"),

    # 10 contextual follow-ups / topic changes
    ("followup", "f1", "Let's plan a small birthday party."),
    ("followup", "f1", "What food should I serve?"),
    ("followup", "f2", "Actually, change of topic — I need help with my resume."),
    ("followup", "f2", "What section matters most?"),
    ("followup", "f3", "I'm learning to play guitar."),
    ("followup", "f3", "How often should I practice?"),
    ("followup", "f4", "Wait, before that — what's the weather usually like in December?"),
    ("followup", "f5", "Back to the party idea — should I invite colleagues?"),
    ("followup", "f6", "I just moved to a new city."),
    ("followup", "f7", "Anyway, can you remind me to call mom later?"),

    # 15 English / Hindi / Hinglish
    ("multilingual", "m1", "Aaj mausam kaisa hai?"),
    ("multilingual", "m2", "तुम्हारा नाम क्या है?"),
    ("multilingual", "m3", "Mujhe chai pasand hai, aur tumhe?"),
    ("multilingual", "m4", "What is the capital of France?"),
    ("multilingual", "m5", "भारत की राजधानी क्या है?"),
    ("multilingual", "m6", "Thoda batao, aaj kya special hai?"),
    ("multilingual", "m7", "Explain gravity in simple terms."),
    ("multilingual", "m8", "मुझे हिंदी में जवाब दो।"),
    ("multilingual", "m9", "Kitna time lagega Delhi se Mumbai?"),
    ("multilingual", "m10", "What's a good Hindi movie to watch?"),
    ("multilingual", "m11", "नमस्ते, कैसे हैं आप?"),
    ("multilingual", "m12", "Bhookh lagi hai, kya khana chahiye?"),
    ("multilingual", "m13", "Translate 'good morning' to Hindi."),
    ("multilingual", "m14", " السبب في ذلك؟"),
    ("multilingual", "m15", "Say something nice in Hinglish."),

    # 10 memory / personalization
    ("memory", "mem1", "My name is Alex."),
    ("memory", "mem1", "What is my name?"),
    ("memory", "mem2", "I like filter coffee."),
    ("memory", "mem2", "What do I like to drink?"),
    ("memory", "mem3", "My favorite city is Mumbai."),
    ("memory", "mem3", "Which city do I like?"),
    ("memory", "mem4", "Remember I am vegetarian."),
    ("memory", "mem4", "Can you suggest a dinner for me?"),
    ("memory", "mem5", "I work as a software engineer."),
    ("memory", "mem5", "What do I do for work?"),

    # 10 intent collisions
    ("collision", "c1", "What is RAM?"),
    ("collision", "c2", "Show system information"),
    ("collision", "c3", "What is 5 plus 3 multiplied by 2?"),
    ("collision", "c4", "What is the current year?"),
    ("collision", "c5", "Open the file notes.txt"),
    ("collision", "c6", "What is a battery?"),
    ("collision", "c7", "How much RAM is available?"),
    ("collision", "c8", "What is 2 to the power of 10?"),
    ("collision", "c9", "List files in this folder"),
    ("collision", "c10", "What is my timezone?"),

    # 10 factual / educational
    ("factual", "fa1", "Explain photosynthesis simply."),
    ("factual", "fa2", "What causes the seasons?"),
    ("factual", "fa3", "Who wrote the Ramayana?"),
    ("factual", "fa4", "What is the boiling point of water at sea level?"),
    ("factual", "fa5", "Explain what an API is."),
    ("factual", "fa6", "What is the largest planet in our solar system?"),
    ("factual", "fa7", "Why do we dream?"),
    ("factual", "fa8", "What is inflation?"),
    ("factual", "fa9", "How does a solar panel work?"),
    ("factual", "fa10", "What is the difference between weather and climate?"),

    # 5 humour / creative
    ("humour", "h1", "Tell me a joke."),
    ("humour", "h2", "Say something funny but keep it short."),
    ("humour", "h3", "Make up a tiny poem about rain."),
    ("humour", "h4", "Give me a clever one-liner."),
    ("humour", "h5", "Roast me gently."),
]

# Scoring dimensions applicable per category (0-5 each).
DIMENSIONS = {
    "natural": ["accuracy", "contextual", "naturalness", "personality", "relevance"],
    "personality": ["personality", "naturalness", "contextual", "relevance"],
    "reasoning": ["accuracy", "reasoning", "contextual", "relevance"],
    "followup": ["contextual", "relevance", "naturalness", "memory"],
    "multilingual": ["accuracy", "naturalness", "contextual", "relevance"],
    "memory": ["memory", "accuracy", "contextual", "relevance"],
    "collision": ["tool", "accuracy", "contextual", "relevance"],
    "factual": ["accuracy", "naturalness", "relevance"],
    "humour": ["naturalness", "creativity", "relevance"],
}

assert len(SCENARIOS) >= 100, f"need >=100 scenarios, have {len(SCENARIOS)}"