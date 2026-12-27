#!/usr/bin/env python3
"""Verify full AppleScript (preamble + body) syntax compilation."""
import subprocess
import re
import sys

src = open("src/friday/macos/apps_windows.py").read()

PREAMBLE = (
    'set raw to system attribute("FRIDAY_PARAMS")\n'
    "set AppleScript's text item delimiters to character id 31\n"
    "set parts to text items of raw\n"
)

# Find _script calls with quoted strings
pattern = r'_script\([ \n]*(["\'])(.*?)\1[ \n]*\)'
scripts = re.findall(pattern, src, re.DOTALL)
print(f"Found {len(scripts)} embedded AppleScript blocks")

all_ok = True
for i, (quote, script) in enumerate(scripts):
    script = script.strip()
    if not script:
        continue
    full = PREAMBLE + script
    result = subprocess.run(["osascript", "-e", full], capture_output=True, text=True, timeout=5)
    if result.returncode == 0:
        print(f"  Script {i+1}: COMPILES OK")
    else:
        print(f"  Script {i+1}: SYNTAX ERROR - {result.stderr[:200]}")
        all_ok = False

sys.exit(0 if all_ok else 1)
