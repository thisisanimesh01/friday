import re

DANGEROUS_KEYWORDS = [
    "delete all",
    "remove everything",
    "wipe",
    "format",
    "rm -rf",
    "erase disk",
]


def is_dangerous(command: str) -> bool:
    command = command.lower()
    return any(re.search(rf"\b{re.escape(keyword)}\b", command) for keyword in DANGEROUS_KEYWORDS)
