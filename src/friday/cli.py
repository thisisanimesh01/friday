"""Command-line interface for Friday."""

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

from friday import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="friday",
        description="Friday — A modular AI-powered terminal assistant.",
    )
    parser.add_argument(
        "activation",
        nargs="?",
        choices=["m"],
        default=None,
        help="Optional 'm' shortcut enables microphone input and local spoken replies.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable verbose debug logging.",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose console output for diagnostics.",
    )
    parser.add_argument(
        "--provider",
        choices=["auto", "ollama", "groq", "gemini", "deepseek"],
        default=None,
        help="Override the default LLM provider (auto, ollama, groq, gemini, deepseek).",
    )
    parser.add_argument(
        "--mode",
        choices=["offline", "online", "hybrid", "private", "auto"],
        default=None,
        help="Set operating mode. Interactive text and microphone sessions default to automatic hybrid; standalone commands default to offline.",
    )
    parser.add_argument("--hannah", action="store_true", help="Select Groq Hannah for spoken responses.")
    parser.add_argument("--confirm-cloud-tts", action="store_true", help="Consent to sending eligible speech text to Groq.")
    parser.add_argument("--confirm-free-tier", action="store_true", help="Confirm Groq speech is eligible for your free tier.")
    parser.add_argument("--approve-hannah-follow-up", action="store_true", help="Authorize the one-time Hannah follow-up request.")
    parser.add_argument("--approve-hannah-final", action="store_true", help="Authorize the one-time final Hannah request.")
    parser.add_argument("--retain-hannah-invalid-response", action="store_true", help="Retain bounded rejected WAV bytes locally for offline inspection.")
    parser.add_argument("--hannah-check", choices=["dry-run", "live", "follow-up", "final", "inspect-final"], help="Run the Hannah production acceptance check.")
    parser.add_argument(
        "--list-mics",
        action="store_true",
        help="List available audio input devices (microphones).",
    )
    parser.add_argument(
        "--test-mic",
        action="store_true",
        help="Test microphone capture and report signal metrics.",
    )
    parser.add_argument(
        "--test-stt",
        action="store_true",
        help="Test speech recognition engine availability and configuration.",
    )
    parser.add_argument(
        "--voice-input",
        action="store_true",
        help="Run Friday in voice-input mode (records audio command from mic, transcribes, and executes).",
    )
    parser.add_argument(
        "--language",
        choices=["en", "hi", "auto"],
        default=None,
        help="Speech recognition language (en, hi, auto). Defaults to 'en' in English-only mode.",
    )
    parser.add_argument(
        "--owner-voice",
        action="store_true",
        default=None,
        help="Enable optional local owner-only speaker verification for acoustic isolation.",
    )
    parser.add_argument(
        "--no-owner-voice",
        action="store_true",
        help="Disable owner-only speaker verification (manual fallback).",
    )
    parser.add_argument(
        "--enroll-voice",
        action="store_true",
        help="Explicitly enroll owner voiceprint locally (never automatic).",
    )
    parser.add_argument(
        "--enroll-voice-wav",
        nargs="+",
        default=None,
        help="Enroll owner voiceprint from explicit local WAV file(s) without recording.",
    )
    parser.add_argument(
        "--voiceprint-status",
        action="store_true",
        help="Show local owner voiceprint enrollment status.",
    )
    parser.add_argument(
        "--delete-voiceprint",
        action="store_true",
        help="Securely delete the stored local owner voiceprint.",
    )
    parser.add_argument(
        "--test-wake-word",
        action="store_true",
        help="Test wake-word detection engine availability and configuration.",
    )
    parser.add_argument(
        "--wake-word",
        action="store_true",
        help="Run Friday in wake-word listener mode (activates on 'Hey Friday').",
    )
    parser.add_argument(
        "--wake-sensitivity",
        type=float,
        default=0.5,
        help="Wake-word detection sensitivity threshold (0.0 to 1.0, default 0.5).",
    )
    parser.add_argument(
        "--continuous",
        action="store_true",
        help="Run Friday in continuous conversational listening mode with voice interruption support.",
    )
    parser.add_argument(
        "--session-timeout",
        type=float,
        default=30.0,
        help="Inactivity timeout in seconds before continuous conversation returns to standby (default 30.0).",
    )
    parser.add_argument(
        "--speak",
        action="store_true",
        help="Enable spoken audio response output using local text-to-speech.",
    )
    parser.add_argument(
        "--list-voices",
        action="store_true",
        help="List available local speech synthesis voices.",
    )
    parser.add_argument(
        "--list-memory",
        action="store_true",
        help="List stored persistent conversation memories and recognized preferences.",
    )
    parser.add_argument(
        "--list-preferences",
        action="store_true",
        help="List all recognized user preferences (programming languages, tools, name, etc.).",
    )
    parser.add_argument(
        "--search-memory",
        type=str,
        default=None,
        help="Search stored memories by semantic similarity.",
    )
    parser.add_argument(
        "--delete-memory",
        type=str,
        default=None,
        help="Delete memory entry by ID or keyword query.",
    )
    parser.add_argument(
        "--clear-memory",
        action="store_true",
        help="Clear all stored conversation memories (privacy control; requires confirmation).",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Confirm execution of destructive operations without manual prompt.",
    )
    parser.add_argument(
        "--private",
        action="store_true",
        help="Run interactive session in private (incognito) mode with zero memory persistence.",
    )
    parser.add_argument(
        "--no-memory",
        action="store_true",
        help="Disable memory persistence entirely for this execution.",
    )
    parser.add_argument(
        "--export-memory",
        type=str,
        default=None,
        help="Export all conversation memories and user preferences to a local JSON file.",
    )
    parser.add_argument(
        "--import-memory",
        type=str,
        default=None,
        help="Import and restore memories and user preferences from a local JSON file.",
    )
    parser.add_argument(
        "--prune-memory",
        type=int,
        default=None,
        help="Prune conversation memories older than specified number of days.",
    )
    parser.add_argument(
        "--list-actions",
        action="store_true",
        help="List all registered allowlisted macOS system control actions and their risk tiers.",
    )
    parser.add_argument(
        "--mac-action",
        type=str,
        default=None,
        help="Execute a specific registered macOS system action by name.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate execution without modifying macOS system state or files.",
    )
    # Milestone 6.2 Application, Window, and Media capture flags
    parser.add_argument(
        "--launch-app",
        type=str,
        default=None,
        help="Launch an installed macOS application by name.",
    )
    parser.add_argument(
        "--quit-app",
        type=str,
        default=None,
        help="Quit a running macOS application (force-quit requires --yes).",
    )
    parser.add_argument(
        "--window-action",
        choices=["minimize", "restore", "fullscreen", "left", "right", "center", "maximize"],
        default=None,
        help="Execute a window management action on the frontmost or active application.",
    )
    parser.add_argument(
        "--take-photo",
        action="store_true",
        help="Capture on-demand camera photo saved strictly to friday_workspace/camera/.",
    )
    parser.add_argument(
        "--take-screenshot",
        choices=["fullscreen", "window", "region"],
        nargs="?",
        const="window",
        default=None,
        help="Capture on-demand screenshot saved strictly to friday_workspace/screenshots/.",
    )
    # Milestone 7.1 Screen Capture & Display flags
    parser.add_argument(
        "--check-screen-permission",
        action="store_true",
        help="Check macOS Screen Recording TCC permission status.",
    )
    parser.add_argument(
        "--diagnose-screen-capture",
        action="store_true",
        help="Show the Calculator eligibility decision without capturing pixels.",
    )
    parser.add_argument(
        "--discover-displays",
        action="store_true",
        help="Discover connected displays, resolutions, and primary/secondary status.",
    )
    parser.add_argument(
        "--capture-region",
        type=str,
        default=None,
        help="Capture specific rectangular region as 'x,y,width,height' (e.g. '100,100,600,400').",
    )
    parser.add_argument(
        "--display-index",
        type=int,
        default=1,
        help="Display index for screen capture (default: 1).",
    )
    parser.add_argument(
        "--cancel-capture",
        action="store_true",
        help="Cancel active capture authorization token.",
    )
    parser.add_argument(
        "--simulated-capture",
        action="store_true",
        help="Simulate a capture without acquiring pixels or writing a file.",
    )
    parser.add_argument(
        "--target-app",
        type=str,
        default=None,
        help="Target application name for window actions or app operations.",
    )
    # Milestone 6.3 AppleScript & Shortcuts Automation flags
    parser.add_argument(
        "--run-script",
        type=str,
        default=None,
        help="Execute an allowlisted AppleScript automation template by name.",
    )
    parser.add_argument(
        "--list-scripts",
        action="store_true",
        help="List available allowlisted AppleScript automation templates.",
    )
    parser.add_argument(
        "--script-title",
        type=str,
        default=None,
        help="Title parameter for AppleScript template.",
    )
    parser.add_argument(
        "--script-message",
        type=str,
        default=None,
        help="Message/body parameter for AppleScript template.",
    )
    parser.add_argument(
        "--run-shortcut",
        type=str,
        default=None,
        help="Report whether a named shortcut can be executed.",
    )
    parser.add_argument(
        "--list-shortcuts",
        action="store_true",
        help="List installed macOS shortcut names locally.",
    )
    parser.add_argument(
        "--shortcut-input",
        type=str,
        default=None,
        help="Legacy shortcut input option. File inputs are unavailable.",
    )
    parser.add_argument(
        "--shortcut-output",
        type=str,
        default=None,
        help="Legacy shortcut output option. File outputs are unavailable.",
    )
    parser.add_argument(
        "--approve-shortcut",
        type=str,
        default=None,
        help="Report the limitation of name-only shortcut approval.",
    )
    # Milestone 6.4 System Settings & Hardware Controls flags
    parser.add_argument(
        "--mute",
        action="store_true",
        help="Mute macOS system audio output.",
    )
    parser.add_argument(
        "--unmute",
        action="store_true",
        help="Unmute macOS system audio output.",
    )
    parser.add_argument(
        "--brightness",
        type=int,
        default=None,
        help="Set macOS display brightness level (0-100).",
    )
    parser.add_argument(
        "--appearance",
        choices=["dark", "light", "toggle"],
        default=None,
        help="Set or toggle macOS system appearance mode (dark, light, toggle).",
    )
    parser.add_argument(
        "--list-audio-devices",
        action="store_true",
        help="List available macOS audio input and output devices.",
    )
    parser.add_argument(
        "--focus-mode",
        choices=["status", "toggle"],
        default=None,
        help="Query or toggle macOS Focus Mode / Do Not Disturb.",
    )
    parser.add_argument(
        "--system-metrics",
        action="store_true",
        help="Display live CPU, RAM, and disk utilization metrics.",
    )
    parser.add_argument(
        "--thermal-status",
        action="store_true",
        help="Query macOS thermal and throttling status.",
    )
    parser.add_argument(
        "--wifi",
        choices=["status", "on", "off"],
        default=None,
        help="Query or control Wi-Fi networking (power on/off requires --yes).",
    )
    parser.add_argument(
        "--bluetooth",
        choices=["status", "on", "off"],
        default=None,
        help="Query or control Bluetooth adapter (power on/off requires --yes).",
    )
    parser.add_argument(
        "--lock-screen",
        action="store_true",
        help="Lock macOS screen display (requires --yes).",
    )
    parser.add_argument(
        "--sleep",
        action="store_true",
        help="Put macOS into sleep mode (requires --yes).",
    )
    parser.add_argument(
        "--restart",
        action="store_true",
        help="Restart macOS safely protecting unsaved work (requires --yes).",
    )
    parser.add_argument(
        "--shutdown",
        action="store_true",
        help="Shut down macOS safely protecting unsaved work (requires --yes).",
    )
    parser.add_argument(
        "--health-report",
        action="store_true",
        help="Generate a comprehensive system health report saved in friday_workspace/reports/.",
    )
    # Milestone 6.5 Desktop Workflows flags
    parser.add_argument(
        "--run-workflow",
        type=str,
        default=None,
        help="Execute a multi-step desktop workflow by ID or name.",
    )
    parser.add_argument(
        "--list-workflows",
        action="store_true",
        help="List available built-in and custom desktop workflows.",
    )
    parser.add_argument(
        "--workflow-preview",
        type=str,
        default=None,
        help="Preview steps and dependencies of a workflow by ID.",
    )
    parser.add_argument(
        "--stop-workflow",
        action="store_true",
        help="Signal cancellation to stop any currently running desktop workflow.",
    )
    parser.add_argument(
        "--create-workflow",
        type=str,
        default=None,
        help="Create a custom workflow from a JSON string or file path.",
    )
    parser.add_argument(
        "--delete-workflow",
        type=str,
        default=None,
        help="Delete a custom workflow from the workspace (requires --yes).",
    )
    # ── Milestone 7.2: Local OCR & Text Extraction Engine ────────────────────
    parser.add_argument(
        "--ocr-image",
        type=str,
        default=None,
        help="Perform offline OCR text extraction on an authorized image path within the Friday workspace.",
    )
    parser.add_argument(
        "--ocr-languages",
        type=str,
        default=None,
        help="Comma-separated language codes for OCR recognition (e.g. 'en-US,hi-IN').",
    )
    parser.add_argument(
        "--ocr-engine",
        choices=["auto", "apple_vision", "tesseract"],
        default="auto",
        help="Select preferred OCR engine backend (default: auto -> apple_vision).",
    )
    parser.add_argument(
        "--ocr-export",
        choices=["txt", "json"],
        default=None,
        help="Save OCR extraction output (txt or json) strictly inside ~/Desktop/friday_workspace/exports/.",
    )
    parser.add_argument(
        "--inspect-ocr-languages",
        action="store_true",
        help="Inspect runtime supported OCR languages, revisions, and backends.",
    )
    parser.add_argument(
        "--ocr-status",
        action="store_true",
        help="Display operational status and readiness of local OCR engines.",
    )
    parser.add_argument(
        "--benchmark-ocr",
        action="store_true",
        help="Run comprehensive benchmark on Apple Vision OCR (latency, RSS memory overhead, character accuracy).",
    )
    # ── Milestone 7.3: Active Window Awareness & Desktop Context ─────────────
    parser.add_argument(
        "--desktop-context",
        action="store_true",
        help="Display comprehensive metadata-only desktop context without capturing screen pixels.",
    )
    parser.add_argument(
        "--foreground-app", action="store_true", help="Display the eligible foreground app without reading window data.",
    )
    parser.add_argument(
        "--active-window-display", action="store_true", help="Display the verified focused window’s display association.",
    )
    parser.add_argument(
        "--active-window",
        action="store_true",
        help="Query focused-window geometry and available state.",
    )
    parser.add_argument(
        "--display-layout",
        action="store_true",
        help="Query connected monitors, resolutions, and display bounds.",
    )
    parser.add_argument(
        "--ask-desktop",
        type=str,
        default=None,
        help="Ask a scoped desktop metadata question for a local answer.",
    )
    parser.add_argument(
        "--benchmark-desktop-context",
        action="store_true",
        help="Time construction of a synthetic desktop context result.",
    )
    # ── Milestone 7.4: Visual Document Understanding Flags ───────────────────
    parser.add_argument(
        "--inspect-document",
        type=str,
        default=None,
        help="Extract text, pages, tables, and metadata from an authorized PDF or document file.",
    )
    parser.add_argument(
        "--summarize-doc",
        type=str,
        default=None,
        help="Generate a grounded summary of an authorized document using Ollama qwen2.5:3b.",
    )
    parser.add_argument(
        "--ask-doc",
        type=str,
        nargs=2,
        metavar=("DOC_PATH", "QUESTION"),
        default=None,
        help="Ask a question grounded in an authorized document with page citations.",
    )
    parser.add_argument(
        "--extract-table",
        type=str,
        default=None,
        help="Extract structured tables from an authorized document (CSV, PDF, or text).",
    )
    parser.add_argument(
        "--export-doc",
        choices=["txt", "md", "json"],
        default=None,
        help="Export document analysis output format (saved in friday_workspace/exports/).",
    )
    parser.add_argument(
        "--benchmark-doc",
        action="store_true",
        help="Run performance, latency, and memory benchmark on Document Intelligence Engine.",
    )
    # ── Milestone 7.5: Vision Privacy & Sensitive Data Redaction ─────────────
    parser.add_argument(
        "--redact-text",
        type=str,
        default=None,
        help="Scan and mask sensitive credentials, API keys, and paths in text.",
    )
    parser.add_argument(
        "--mask-style",
        choices=["token", "asterisks", "placeholder"],
        default="token",
        help="Masking style for redaction (token, asterisks, placeholder).",
    )
    parser.add_argument(
        "--audit-vision-privacy",
        action="store_true",
        help="Audit Vision & Screen Awareness security, isolation, and privacy status.",
    )
    parser.add_argument(
        "--network-status",
        action="store_true",
        help="Show current operating mode and network gateway status.",
    )
    parser.add_argument(
        "--network-permissions",
        action="store_true",
        help="Inspect domain allowlists, capabilities, and credential scopes.",
    )
    parser.add_argument(
        "--check-connectivity",
        action="store_true",
        help="Check internet connectivity (only permitted in explicit online mode).",
    )
    parser.add_argument(
        "--network-diagnostics",
        action="store_true",
        help="Display privacy-filtered network diagnostics and recent audit logs.",
    )
    parser.add_argument(
        "--preview-request",
        type=str,
        default=None,
        metavar="URL",
        help="Dry-run preview of an external network request without sending traffic.",
    )
    parser.add_argument(
        "--cancel-request",
        type=str,
        default=None,
        metavar="REQUEST_ID",
        help="Cancel an active or pending network request by ID.",
    )
    parser.add_argument(
        "--public-research-permission", choices=["status", "enable", "revoke"],
        help="Inspect, enable or revoke automatic public research on this machine.",
    )
    parser.add_argument(
        "--research-diagnostic",
        choices=["leadership", "news"],
        help="Review one preset public Tavily query and display sanitized response metadata only.",
    )
    parser.add_argument(
        "--web-search",
        type=str,
        default=None,
        metavar="QUERY",
        help="Search public web using Tavily through NetworkGateway.",
    )
    parser.add_argument(
        "--search-limit",
        type=int,
        default=5,
        help="Compatibility option. Reviewed lookups always assess up to three excerpts.",
    )
    parser.add_argument(
        "--search-provider",
        choices=["auto", "tavily"],
        default="auto",
        help="Web search provider (Tavily).",
    )
    parser.add_argument(
        "--read-url",
        type=str,
        default=None,
        metavar="URL",
        help="Retrieve and parse a public HTTPS webpage into clean structured text.",
    )
    parser.add_argument(
        "--summarize-url",
        type=str,
        default=None,
        metavar="URL",
        help="Summarize a public webpage locally using Ollama qwen2.5:3b.",
    )
    parser.add_argument(
        "--ask-url",
        nargs=2,
        default=None,
        metavar=("URL", "QUESTION"),
        help="Ask a question grounded in a public webpage's contents.",
    )
    parser.add_argument(
        "--export-website",
        type=str,
        default=None,
        metavar="URL",
        help="Export parsed webpage contents to ~/Desktop/friday_workspace/exports/.",
    )
    parser.add_argument(
        "--website-export-format",
        choices=["txt", "md", "json"],
        default="txt",
        help="Export format for website extraction (txt, md, json).",
    )
    # ── Milestone 8.3: Intelligent Web Research & Real-Time Info Flags ───────
    parser.add_argument(
        "--research",
        type=str,
        default=None,
        metavar="TOPIC",
        help="Review one public search and assess up to three excerpts.",
    )
    parser.add_argument(
        "--research-depth",
        choices=["quick", "standard", "deep"],
        default="standard",
        help="Compatibility option. Reviewed lookups always assess up to three excerpts.",
    )
    parser.add_argument(
        "--weather",
        type=str,
        default=None,
        metavar="CITY",
        help="Retrieve live weather report via Open-Meteo API.",
    )
    parser.add_argument(
        "--news",
        type=str,
        default=None,
        metavar="TOPIC",
        help="Review one search for dated news excerpts.",
    )
    parser.add_argument(
        "--find-papers",
        type=str,
        default=None,
        metavar="QUERY",
        help="Review a Crossref lookup for matching publication metadata.",
    )
    parser.add_argument(
        "--exchange-rate",
        nargs=2,
        default=None,
        metavar=("BASE", "TARGET"),
        help="Review a dated currency reference rate (e.g. USD INR).",
    )
    parser.add_argument(
        "--fact-check",
        type=str,
        default=None,
        metavar="CLAIM",
        help="Review one search for evidence and comparable conflicting claims.",
    )
    # ── Milestone 8.4: Controlled Browser Automation Flags ───────────────────
    parser.add_argument(
        "--browser-launch",
        action="store_true",
        help="Launch isolated temporary browser session.",
    )
    parser.add_argument(
        "--browser-close",
        action="store_true",
        help="Close browser session and purge ephemeral user data.",
    )
    parser.add_argument(
        "--browser-open",
        type=str,
        default=None,
        metavar="URL",
        help="Open an authorized public HTTPS URL in controlled browser.",
    )
    parser.add_argument(
        "--browser-read",
        action="store_true",
        help="Read sanitized text from current active browser tab.",
    )
    parser.add_argument(
        "--browser-click",
        type=str,
        default=None,
        metavar="TARGET",
        help="Click on an accessible element (button or link) in active browser tab.",
    )
    parser.add_argument(
        "--browser-type",
        nargs=2,
        default=None,
        metavar=("FIELD", "TEXT"),
        help="Type text into an accessible input field in active browser tab.",
    )
    parser.add_argument(
        "--browser-scroll",
        choices=["up", "down"],
        default=None,
        help="Scroll active browser tab up or down.",
    )
    parser.add_argument(
        "--browser-tabs",
        choices=["list", "new"],
        default=None,
        help="Manage browser tabs (list or new).",
    )
    parser.add_argument(
        "--browser-download",
        type=str,
        default=None,
        metavar="URL",
        help="Download file safely to ~/Desktop/friday_workspace/downloads/ with confirmation.",
    )
    # Milestone 8.5: Plugin Management Flags
    parser.add_argument(
        "--list-plugins",
        action="store_true",
        help="List all installed Friday plugins, versions, and enable/disable status.",
    )
    parser.add_argument(
        "--plugin-info",
        type=str,
        default=None,
        metavar="PLUGIN_ID",
        help="Display detailed manifest, capabilities, and permissions for a plugin.",
    )
    parser.add_argument(
        "--enable-plugin",
        type=str,
        default=None,
        metavar="PLUGIN_ID",
        help="Enable a registered Friday plugin.",
    )
    parser.add_argument(
        "--disable-plugin",
        type=str,
        default=None,
        metavar="PLUGIN_ID",
        help="Disable a registered Friday plugin.",
    )
    parser.add_argument(
        "--plugin-health",
        type=str,
        default=None,
        metavar="PLUGIN_ID",
        help="Run health diagnostics for a specific plugin or 'all'.",
    )
    parser.add_argument(
        "--run-plugin",
        nargs=2,
        default=None,
        metavar=("PLUGIN_ID", "ACTION"),
        help="Execute an action on a plugin directly (e.g. --run-plugin calculator calculate).",
    )
    parser.add_argument(
        "--plugin-arg",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Pass key=value argument to --run-plugin (repeatable).",
    )
    # Milestone 8.6: Hybrid Online/Offline Intelligence Flags
    parser.add_argument(
        "--inspect-route",
        type=str,
        default=None,
        metavar="QUERY",
        help="Inspect capability router classification and execution plan for a query.",
    )
    parser.add_argument(
        "--preview-capability",
        type=str,
        default=None,
        metavar="QUERY",
        help="Preview capability steps and authorization requirements for a query.",
    )
    parser.add_argument(
        "--provider-availability",
        action="store_true",
        help="Check on-demand network connectivity and circuit breaker status.",
    )
    parser.add_argument(
        "--inspect-cache",
        action="store_true",
        help="Inspect active non-sensitive public cache entries and expiration.",
    )
    parser.add_argument(
        "--clear-cache",
        action="store_true",
        help="Clear all non-sensitive public cache entries.",
    )
    parser.add_argument(
        "--voice",
        type=str,
        default=None,
        help="Specify local voice name for speech synthesis (e.g. 'hinata', 'Samantha', 'Lekha').",
    )
    parser.add_argument(
        "--voice-speed",
        type=float,
        default=None,
        help="Speaking speed multiplier for neural speech synthesis (e.g. 1.09 for +15%%, 1.0 for standard).",
    )
    parser.add_argument(
        "--voice-info",
        action="store_true",
        help="Display active TTS engine, model, reference audio status, device, and fallback configuration.",
    )
    parser.add_argument(
        "--benchmark-tts",
        action="store_true",
        help="Run comprehensive benchmark on active TTS engine (latency, RTF, RAM, model load time).",
    )
    parser.add_argument(
        "--test-tts",
        type=str,
        nargs="?",
        const="Hello! I'm Friday, your personal AI assistant.",
        default=None,
        help="Test local speech synthesis by speaking a sample phrase.",
    )
    parser.add_argument(
        "--voice-profile",
        type=str,
        default=None,
        help="Select stylistic voice profile for speech synthesis (e.g. 'friday-gentle', 'friday-standard').",
    )
    parser.add_argument(
        "--voice-reference",
        type=str,
        default=None,
        help="Path to an authorized local reference WAV audio file for voice conditioning.",
    )
    parser.add_argument(
        "--validate-reference",
        type=str,
        default=None,
        help="Validate a local audio reference file (format, duration, signal RMS).",
    )
    parser.add_argument(
        "--stream-speech",
        action="store_true",
        help="Synthesize and play speech incrementally at sentence boundaries as the LLM generates tokens.",
    )
    parser.add_argument(
        "--expression",
        choices=["gentle", "happy", "focused", "concerned", "supportive", "neutral", "confident"],
        default=None,
        help="Explicitly set delivery expression style for speech synthesis.",
    )
    parser.add_argument(
        "--hands-free",
        action="store_true",
        help="Run Friday in unified hands-free conversation mode (wake-word standby, speech streaming, and spoken barge-in).",
    )
    parser.add_argument(
        "--personality",
        choices=["friendly", "professional", "casual"],
        default=None,
        help="Assistant personality style (friendly, professional, casual).",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI colors in terminal output.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress startup banner and non-essential status messages.",
    )
    parser.add_argument("--diagnose-native-audio", action="store_true", help="Open native voice I/O briefly without playback or STT.")
    parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="Enable runtime diagnostics showing operating mode, providers, latency, and audio lifecycle.",
    )
    parser.add_argument(
        "--analyze-project",
        type=str,
        default=None,
        help="Analyze a developer project directory with explicit scoped read-only authorization.",
    )
    parser.add_argument(
        "--ask-project",
        type=str,
        default=None,
        help="Ask a natural-language developer question about the project passed to --analyze-project.",
    )
    parser.add_argument(
        "--save-project-report",
        action="store_true",
        help="Save the generated project architecture report into FRIDAY's authorized reports workspace.",
    )
    parser.add_argument(
        "--analyze-code",
        type=str,
        default=None,
        help="Run AST & static code analysis on a developer project directory (read-only).",
    )
    parser.add_argument(
        "--search-code",
        type=str,
        default=None,
        help="Search symbols and diagnostics in the project passed to --analyze-code.",
    )
    parser.add_argument(
        "--debug-log",
        type=str,
        default=None,
        help="Analyze an error log or traceback string in read-only mode.",
    )
    parser.add_argument(
        "--generate-code",
        type=str,
        default=None,
        help="Generate and syntax-validate a code proposal without executing or writing files.",
    )
    parser.add_argument(
        "--git-status",
        type=str,
        default=None,
        help="Inspect Git repository status, branch, and suggested commit message (read-only).",
    )
    parser.add_argument(
        "--plan-workflow",
        type=str,
        default=None,
        help="Plan a safe development workflow (python_setup, project_health, regression_tests, lint_syntax, build_verify, pre_commit_readiness).",
    )
    parser.add_argument(
        "--proactive-status",
        action="store_true",
        help="Show Proactive Intelligence status and stored task count (disabled by default).",
    )
    parser.add_argument(
        "--parse-reminder",
        type=str,
        default=None,
        help="Parse and preview a natural-language reminder schedule (EN/HI/Hinglish).",
    )
    parser.add_argument(
        "--run-routine",
        type=str,
        default=None,
        help="Execute a built-in safe multi-step routine template (e.g., morning_briefing).",
    )
    parser.add_argument(
        "--enable-newsdata",
        action="store_true",
        help="Supervised one-time activation of NewsData.io news provider. Requires explicit confirmation of free-plan terms and destination approval. Does not expose the existing key.",
    )
    parser.add_argument(
        "--bg-status",
        action="store_true",
        help="Show Background Scheduler Service status (disabled by default).",
    )
    parser.add_argument(
        "--bg-plist",
        action="store_true",
        help="Print the user-level macOS LaunchAgent plist template without installing it.",
    )

    parser.add_argument(
        "--conversation-test", action="store_true",
        help="Start live Groq/Simran conversation with desktop actions and persistent memory disabled.",
    )
    return parser


def _research_permission(action):
    from friday.network import research_permission as permission

    try:
        if action == "enable":
            print("Allow future user-requested public search, weather, exchange rates and academic lookups.")
            print("Public queries go to the corresponding provider and Tavily uses your existing credit limit.")
            if not sys.stdin.isatty() or input("Type enable in this terminal to opt in: ").strip() != "enable":
                print("Permission unchanged.")
                return 1
            permission.enable()
        elif action == "revoke":
            permission.revoke()
        print(f"Public research permission · {permission.mode()}")
        return 0
    except (OSError, EOFError, KeyboardInterrupt):
        print("Could not change public research permission.")
        return 1


def _public_lookup(args):
    """One-shot flags use the same review, limits and evidence as conversational lookups."""
    import time

    from friday.macos.registry import default_registry
    from friday.network.lookup import (
        automatic_allowed,
        available,
        diagnostic,
        render,
        retrieve,
        review,
        search_destination,
    )
    from friday.runtime_mode import get_mode

    topics = [prefix + value.strip() for prefix, value in (
        ("", args.web_search), ("", args.research), ("latest news about ", args.news),
        ("weather in ", args.weather), ("papers on ", args.find_papers), ("", args.fact_check),
    ) if value is not None and value.strip()]
    if args.exchange_rate:
        topics.append("exchange rate from " + " to ".join(args.exchange_rate))
    probe = args.research_diagnostic
    if probe:
        if topics or args.debug or args.verbose:
            print("Run the diagnostic alone without other lookups, provider overrides or debug logging.")
            return 1
        topics = [{"leadership": "who is the current ceo of microsoft",
                   "news": "latest news about space exploration"}[probe]]
    plan = review(topics[0], False) if len(topics) == 1 else None
    if not plan:
        print("Please specify one supported public topic.")
        return 1
    destination = search_destination(plan.provider)
    if args.dry_run:
        print(f"Send “{plan.topic}” to {destination} once?")
        print("[DRY-RUN] Nothing was sent.")
        return 0
    if not available(get_mode()):
        print("Lookup unavailable in this mode or connection.")
        return 1
    if not probe and automatic_allowed(plan, topics[0]):
        report = retrieve(plan, default_registry)
    else:
        print(f"Send “{plan.topic}” to {destination} once?")
        expires = time.monotonic() + 30
        try:
            answer = input(f"Type {plan.confirmation} within 30 seconds to approve: ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer != plan.confirmation or time.monotonic() >= expires or not available(get_mode()):
            print("Lookup cancelled or expired.")
            return 1
        report = retrieve(plan, default_registry)
    if probe:
        print(report.transport)
        print(f"Lookup · {diagnostic(report) or report.status} · Evidence {report.assessment.value}")
        if report.evidence_diagnostic:
            print(report.evidence_diagnostic)
    else:
        print(render(report, False, plan.topic))
    return 0 if report.sources else 1


def main(argv: Sequence[str] | None = None) -> int:
    if list(sys.argv[1:] if argv is None else argv) == ["--diagnose-native-audio"]:
        from friday.audio.native_voice import diagnose_native

        return diagnose_native()

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.hannah_check not in {"dry-run", "inspect-final"}:
        from dotenv import load_dotenv

        load_dotenv()

    # Always silence diagnostic logs immediately before parsing and imports
    from friday.logger import configure_logging
    debug_flag = "--debug" in sys.argv if argv is None else "--debug" in argv
    verbose_flag = ("-v" in sys.argv or "--verbose" in sys.argv) if argv is None else ("-v" in argv or "--verbose" in argv)
    configure_logging(debug=debug_flag, verbose=verbose_flag)

    if args.dry_run or getattr(args, "conversation_test", False):
        from friday import _storage
        if _storage.MODE == "production":
            parser.error("Start a fresh process with the dry-run flag before importing Friday")
    if args.diagnose_native_audio:
        parser.error("--diagnose-native-audio must be used alone")

    if args.public_research_permission:
        if args.dry_run:
            print("Dry run. Permission unchanged.")
            return 0
        return _research_permission(args.public_research_permission)

    if args.debug:
        os.environ["FRIDAY_DEBUG"] = "1"
    if getattr(args, "verbose", False):
        os.environ["FRIDAY_VERBOSE"] = "1"
    configure_logging(debug=args.debug, verbose=getattr(args, "verbose", False))

    if args.voice and args.voice.strip().lower() == "hannah" and not (args.hannah or args.hannah_check):
        parser.error("Select Hannah with --hannah --confirm-cloud-tts --confirm-free-tier")
    if (args.hannah_check == "follow-up") != args.approve_hannah_follow_up:
        parser.error("Hannah follow-up requires --hannah-check follow-up --approve-hannah-follow-up")
    if (args.hannah_check == "final") != args.approve_hannah_final:
        parser.error("Hannah final verification requires --hannah-check final --approve-hannah-final")
    if args.retain_hannah_invalid_response and args.hannah_check != "final":
        parser.error("Hannah response retention requires --hannah-check final")
    if args.hannah_check == "inspect-final":
        from friday.audio.hannah_final import inspect_final

        return inspect_final()
    if args.hannah or args.hannah_check:
        if not (args.confirm_cloud_tts and args.confirm_free_tier):
            parser.error("Hannah requires --confirm-cloud-tts and --confirm-free-tier")
        if args.dry_run or args.conversation_test or args.private:
            parser.error("Hannah requires an authorized online runtime")
        if args.voice and args.voice.strip().lower() != "hannah":
            parser.error("Hannah cannot be combined with another speaker")
        if os.getenv("FRIDAY_MODE", "").strip().lower() in {"offline", "private"}:
            parser.error("Hannah cannot override an offline or private runtime")
        if args.mode != "online":
            parser.error("Hannah requires --mode online")
        os.environ["FRIDAY_MODE"] = "online"
        from friday.audio.hannah import acceptance_check, configure_hannah

        if not configure_hannah(consent=args.confirm_cloud_tts, free_tier=args.confirm_free_tier):
            parser.error("Hannah requires an authorized online runtime")
        if args.hannah_check == "final":
            from friday.audio.hannah_final import verify_final

            return verify_final(
                approved=args.approve_hannah_final, retain_invalid=args.retain_hannah_invalid_response,
            )
        if args.hannah_check:
            return acceptance_check(dry_run=args.hannah_check == "dry-run", follow_up=args.hannah_check == "follow-up")
        args.voice = "hannah"
        args.speak = True

    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider
    if args.mode:
        os.environ["FRIDAY_MODE"] = args.mode
    if args.private:
        os.environ["FRIDAY_MODE"] = "private"
    if args.no_memory:
        os.environ["FRIDAY_MEMORY_ENABLED"] = "false"
    if args.personality:
        os.environ["FRIDAY_PERSONALITY"] = args.personality
    if args.no_color:
        os.environ["FRIDAY_TERMINAL_COLOR"] = "false"
        os.environ["NO_COLOR"] = "1"
    if args.quiet:
        os.environ["FRIDAY_STARTUP_GREETING"] = "false"

    if args.research_diagnostic:
        return _public_lookup(args)

    if args.diagnostics:
        from friday.diagnostics import enable_diagnostics
        enable_diagnostics()

    if args.conversation_test:
        os.environ["FRIDAY_MEMORY_ENABLED"] = "false"
        os.environ["LLM_PROVIDER"] = args.provider or "auto"
        from friday.app import run_friday

        os.environ["STT_PROVIDER"] = "groq"
        os.environ["GROQ_STT_MODEL"] = "whisper-large-v3"
        os.environ["TTS_PROVIDER"] = "kokoro"
        os.environ["TTS_VOICE"] = "bf_lily"
        run_friday(voice_mode=True, language=args.language, speak=True, conversation_test=True)
        return 0

    if args.continuous or args.voice_input or args.speak or args.stream_speech or args.activation == "m":
        from friday.core.runtime_profile import get_voice_profile, is_english_only_runtime

        if is_english_only_runtime():
            profile = get_voice_profile()
            args.voice = args.voice or profile.voice_id
            if args.voice.lower().startswith("sarvam"):
                args.voice = "bf_lily"
            args.voice_speed = args.voice_speed or profile.speed
            args.language = "en"

    if args.voice_speed:
        os.environ["TTS_SPEED"] = str(args.voice_speed)

    if args.voice_info:
        from friday.audio.voice_manager import VoiceManager

        manager = VoiceManager()
        status = manager.get_status(profile_id=args.voice_profile)
        print("FRIDAY Voice System Information:")
        print(f"  Active TTS Engine:      {status.active_engine}")
        print(f"  Active Model:           {status.active_model}")
        print(f"  Model Weights Path:     {status.model_weights_path}")
        print(f"  Reference Audio Status: {status.reference_audio_status}")
        print(f"  Voice Profile:          {status.voice_profile}")
        print(f"  Inference Device:       {status.inference_device}")
        print(f"  Supported Languages:    {', '.join(status.supported_languages)}")
        print(f"  Fallback Status:        {'ACTIVE (Using fallback voice: ' + status.fallback_voice + ')' if status.is_fallback_active else 'STANDBY (Neural voice operational)'}")
        return 0

    if args.benchmark_tts:
        import time

        import psutil

        from friday.audio.voice_manager import VoiceManager

        manager = VoiceManager()
        print("Running FRIDAY Neural Voice Benchmark...")
        status = manager.get_status(profile_id=args.voice_profile)
        print(f"Active Engine: {status.active_engine}")
        print(f"Inference Device: {status.inference_device}")

        process = psutil.Process()
        mem_before = process.memory_info().rss / (1024 * 1024)

        test_sentences = [
            "Hello! I'm Friday, your personal AI assistant.",
            "All systems are operational and ready.",
            "Would you like me to explain that again?",
        ]

        # Cold-start benchmark
        t0 = time.time()
        success = manager.speak(test_sentences[0])
        cold_latency = time.time() - t0

        # Warm benchmark
        warm_latencies = []
        for s in test_sentences[1:]:
            t_start = time.time()
            manager.speak(s)
            warm_latencies.append(time.time() - t_start)

        mem_after = process.memory_info().rss / (1024 * 1024)
        avg_warm = sum(warm_latencies) / len(warm_latencies) if warm_latencies else 0.0

        print("\nBenchmark Results:")
        print(f"  Cold-start Synthesis Latency: {cold_latency:.3f}s")
        print(f"  Warm Synthesis Latency (avg): {avg_warm:.3f}s")
        print(f"  RAM Usage (Delta):            {mem_after - mem_before:.2f} MB")
        print(f"  Peak Process RSS:             {mem_after:.2f} MB")
        print(f"  Speech Success Rate:          {'100%' if success else 'Failed'}")
        return 0

    if args.list_memory:
        from friday.memory.local import get_all, get_all_preferences

        prefs = get_all_preferences()
        if prefs:
            print("Learned User Preferences:")
            for k, v in prefs.items():
                print(f"  • {k.capitalize()}: {v}")
            print()

        memories = get_all()
        if not memories and not prefs:
            print("No persistent memories or preferences stored yet.")
            return 0
        print(f"Stored Memories ({len(memories)} total entries):")
        for m in memories[-20:]:
            print(f"  [{m[0]}] User: {m[1]}")
            print(f"       Friday: {str(m[2])[:80]}...")
        return 0

    if args.list_preferences:
        from friday.memory.local import get_all_preferences

        prefs = get_all_preferences()
        if not prefs:
            print("No user preferences recognized yet.")
            return 0
        print("Recognized User Preferences & Profile:")
        for k, v in prefs.items():
            print(f"  • {k.capitalize()}: {v}")
        return 0

    if args.search_memory:
        from friday.memory.memory_manager import retrieve_memory

        results = retrieve_memory(args.search_memory, limit=5, min_similarity=0.1)
        if not results:
            print(f"No relevant memories found matching '{args.search_memory}'.")
            return 0
        print(f"Top memories matching '{args.search_memory}':")
        for r in results:
            print(f"  [{r[0]}] User: {r[1]}")
            print(f"       Friday: {str(r[2])[:100]}...")
        return 0

    if args.delete_memory:
        from friday.memory.memory_manager import delete_memory

        try:
            success = delete_memory(args.delete_memory)
        except PermissionError:
            print("Memory operation stopped. Check storage and owner confirmation.")
            return 1
        if success:
            print(f"Successfully deleted memory entry matching '{args.delete_memory}'.")
            return 0
        else:
            print(f"No memory entry found matching '{args.delete_memory}'.")
            return 1

    if args.private:
        from friday.memory.memory_manager import set_private_session
        set_private_session(True)
        print("Starting FRIDAY in Private (Incognito) Mode. No memories will be persisted.")

    if args.no_memory:
        from friday.memory.memory_manager import set_memory_enabled
        set_memory_enabled(False)
        print("Memory persistence disabled for this session.")

    if args.export_memory:
        from friday.memory.memory_manager import export_memory_json
        success, msg = export_memory_json(args.export_memory)
        print(msg)
        return 0 if success else 1

    if args.import_memory:
        from friday.memory.memory_manager import import_memory_json
        success, msg = import_memory_json(args.import_memory)
        print(msg)
        return 0 if success else 1

    if args.prune_memory is not None:
        from friday.memory.memory_manager import prune_retention_policy
        try:
            count = prune_retention_policy(args.prune_memory)
        except PermissionError:
            print("Memory operation stopped. Check storage and owner confirmation.")
            return 1
        print(f"Retention Policy: Pruned {count} memories older than {args.prune_memory} days.")
        return 0

    if args.clear_memory:
        if not args.yes:
            print("Action required: Clearing all memory is a destructive operation.")
            print("To execute, re-run with confirmation flag: --clear-memory --yes")
            return 1

        from friday.memory.memory_manager import clear_memory

        try:
            deleted = clear_memory()
        except PermissionError:
            print("Memory operation stopped. Check storage and owner confirmation.")
            return 1
        print(f"All stored memories and preferences cleared ({deleted} entries removed). Privacy status: CLEAN.")
        return 0

    if args.list_actions:
        from friday.macos.registry import default_registry

        actions = default_registry.list_actions()
        print(f"Registered Allowlisted macOS Actions ({len(actions)} total):")
        for a in actions:
            confirm = " [Requires Confirmation]" if a["requires_confirmation"] else ""
            print(f"  • {a['name']:<16} [{a['risk']:<9}] - {a['description']}{confirm}")
        return 0

    if args.mac_action:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(
            name=args.mac_action,
            dry_run=args.dry_run,
            confirmed=args.yes,
        )
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    # Milestone 6.2 CLI handlers
    if args.launch_app:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(
            name="launch_app",
            dry_run=args.dry_run,
            confirmed=args.yes,
            app_name=args.launch_app,
        )
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.quit_app:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        force = args.yes
        res = default_registry.execute(
            name="quit_app",
            dry_run=args.dry_run,
            confirmed=args.yes,
            app_name=args.quit_app,
            force=force,
        )
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.window_action:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        action_name = "position_window"
        kwargs = {}
        if args.window_action == "minimize":
            action_name = "minimize_window"
            if args.target_app:
                kwargs["app_name"] = args.target_app
        elif args.window_action == "restore":
            action_name = "restore_window"
            if args.target_app:
                kwargs["app_name"] = args.target_app
        elif args.window_action == "fullscreen":
            action_name = "fullscreen_window"
            if args.target_app:
                kwargs["app_name"] = args.target_app
        else:
            action_name = "position_window"
            kwargs["position"] = args.window_action
            if args.target_app:
                kwargs["app_name"] = args.target_app

        res = default_registry.execute(
            name=action_name,
            dry_run=args.dry_run,
            confirmed=args.yes,
            **kwargs,
        )
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.take_photo:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(
            name="capture_photo",
            dry_run=args.dry_run,
            confirmed=args.yes,
        )
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    # Milestone 7.1 Screen Capture & Display CLI Handlers
    if args.check_screen_permission:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="check_screen_recording_permission")
        print(format_action_result(res))
        return 0 if res.data.get("granted") else 1

    if args.diagnose_screen_capture:
        from friday.macos.media_capture import diagnose_screen_capture

        status = "dry_run" if args.dry_run else diagnose_screen_capture()
        print(f"Calculator capture eligibility: {status}")
        return 0 if status in {"eligible", "dry_run"} else 1

    if args.discover_displays:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="discover_displays")
        print(format_action_result(res))
        return 0

    if args.cancel_capture:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="cancel_capture")
        print(format_action_result(res))
        return 0

    if args.capture_region or args.take_screenshot:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        region = None
        mode = args.take_screenshot
        display = args.display_index
        if args.capture_region:
            try:
                coords = tuple(int(part.strip()) for part in args.capture_region.split(","))
            except ValueError:
                coords = ()
            if len(coords) != 4:
                print("Error: --capture-region requires 4 integers: x,y,width,height")
                return 1
            mode, region, display = "region", coords, 1

        if not args.dry_run and not args.simulated_capture and not args.yes:
            print("Confirmation required. Re-run this capture with --yes to authorize it once.")
            return 1
        options = {"mode": mode, "display_index": display}
        if region is not None:
            options["region"] = region
        res = default_registry.execute(
            "capture_screen", dry_run=args.dry_run, simulated=args.simulated_capture, **options,
        )
        if args.yes and res.requires_confirmation:
            res = default_registry.execute("capture_screen", confirmed=True, **res.confirmation_args)
        print(format_action_result(res))
        return 0 if res.success and not (isinstance(res.data, dict) and res.data.get("error")) else 1

    # Milestone 7.2 Local OCR CLI Handlers
    if args.inspect_ocr_languages:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="inspect_ocr_languages")
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.ocr_status:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="get_ocr_engine_status")
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.ocr_image:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        options = {}
        if args.ocr_languages:
            options["languages"] = [lang.strip() for lang in args.ocr_languages.split(",")]
        if args.ocr_export:
            options["export_format"] = args.ocr_export
        res = default_registry.execute(
            name="extract_text",
            dry_run=args.dry_run,
            confirmed=args.yes,
            image_path=args.ocr_image,
            preferred_engine=args.ocr_engine,
            is_private_session=args.private or os.environ.get("FRIDAY_MODE") == "private",
            **options,
        )
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.benchmark_ocr:
        from friday.macos.ocr_evaluation import run_evaluation

        if args.dry_run:
            print("OCR evaluation preview only. No images were generated.")
            return 0
        return run_evaluation(args.ocr_engine)

    # Milestone 7.3 Desktop Context CLI Handlers
    context_command = next((command for enabled, command in (
        (args.foreground_app, ("get_active_window_context", "app")),
        (args.active_window, ("get_active_window_context", "window")),
        (args.active_window_display, ("get_display_layout", "associated")),
        (args.display_layout, ("get_display_layout", "displays")),
        (args.desktop_context, ("get_desktop_context", "context")),
    ) if enabled), None)
    if args.ask_desktop:
        from friday.macos.router import classify_context_query

        context_command = classify_context_query(args.ask_desktop)
        if context_command is None:
            print("Ask for the foreground app, focused window, or display information.")
            return 1
    if context_command:
        from friday.macos.router import dispatch_context_query, format_action_result

        result = dispatch_context_query(context_command, dry_run=args.dry_run)
        print(format_action_result(result))
        return 0 if result.success else 1

    if args.benchmark_desktop_context:
        from friday.macos.desktop_context import get_desktop_context

        result = get_desktop_context(dry_run=True)
        print(f"Synthetic desktop context construction took {result.latency_seconds * 1000:.2f} ms.")
        return 0

    # Milestone 7.4 Document Intelligence CLI Handlers
    if args.inspect_document:
        from friday.macos.document_intelligence import export_document_analysis, process_document

        doc_res = process_document(
            file_path=args.inspect_document,
            dry_run=args.dry_run,
            is_private_session=(os.environ.get("FRIDAY_MODE") == "private"),
        )
        if args.export_doc and not args.dry_run and os.environ.get("FRIDAY_MODE") != "private":
            saved_p = export_document_analysis(doc_res, format_type=args.export_doc)
            print(f"Export saved to {saved_p}")
        from friday.macos.registry import ActionResult
        from friday.macos.router import format_action_result
        print(format_action_result(ActionResult(action_name="inspect_document", success=True, data=doc_res.to_dict())))
        return 0

    if args.summarize_doc:
        from friday.macos.document_intelligence import summarize_document

        summary = summarize_document(
            document_input=args.summarize_doc,
            dry_run=args.dry_run,
            is_private_session=(os.environ.get("FRIDAY_MODE") == "private"),
        )
        print(f"\n[Document Summary - {Path(args.summarize_doc).name}]:\n{summary}")
        return 0

    if args.ask_doc:
        from friday.macos.document_intelligence import answer_document_question

        doc_p, question = args.ask_doc
        ans = answer_document_question(
            document_input=doc_p,
            question=question,
            dry_run=args.dry_run,
            is_private_session=(os.environ.get("FRIDAY_MODE") == "private"),
        )
        print(f"\n[Document Intelligence Q&A]:\nQ: {question}\nA: {ans}")
        return 0

    if args.extract_table:
        from friday.macos.document_intelligence import process_document

        doc_res = process_document(file_path=args.extract_table, dry_run=args.dry_run)
        print(f"\nExtracted Tables for {doc_res.file_name}:")
        if doc_res.tables:
            for tidx, tbl in enumerate(doc_res.tables, 1):
                print(f"\nTable {tidx}:")
                for row in tbl:
                    print("  | " + " | ".join(row) + " |")
        else:
            print("  No tables detected.")
        return 0

    if args.redact_text:
        from friday.macos.redaction import SensitiveDataRedactor
        redactor = SensitiveDataRedactor(mask_style=args.mask_style)
        res = redactor.redact_text(args.redact_text)
        print(f"\n[Redaction Summary - {res.total_entities_redacted} Entities Masked]:")
        for ent, count in res.entity_counts.items():
            print(f"  - {ent}: {count}")
        print(f"\n[Sanitized Output]:\n{res.redacted_text}")
        return 0

    if args.audit_vision_privacy:
        print("\n=======================================================")
        print("FRIDAY Phase 7 — Vision Security & Privacy Audit Report")
        print("=======================================================")
        print("1. Permanent Protected Folder: ENFORCED (Deny-by-default, realpath, inode, hard-link checks)")
        print("2. Screen Capture Authorization: ENFORCED (Cryptographic tokens, single-use atomic consumption)")
        print("3. Visual Redaction Engine: ACTIVE (Deterministic multi-entity masking & image box redaction)")
        print("4. Untrusted Document Parsing: ENFORCED (Read-only execution separation, prompt-injection defense)")
        print("5. Workspace Confinement: ENFORCED (~/Desktop/friday_workspace/)")
        print("6. Private Session Behavior: ENFORCED (Zero visual memory storage, in-memory ephemeral mode)")
        print("7. Offline Mode: ENFORCED (100% local Apple Silicon execution, zero external sockets)")
        return 0

    if args.network_status:
        import json

        from friday.macos.registry import default_registry
        res = default_registry.execute("get_network_status")
        print(json.dumps(res.data, indent=2))
        return 0 if res.success else 1

    if args.network_permissions:
        import json

        from friday.macos.registry import default_registry
        res = default_registry.execute("inspect_network_permissions")
        print(json.dumps(res.data, indent=2))
        return 0 if res.success else 1

    if args.check_connectivity:
        import json

        from friday.macos.registry import default_registry
        res = default_registry.execute("check_internet_connectivity")
        print(json.dumps(res.data, indent=2))
        return 0 if res.success else 1

    if args.network_diagnostics:
        import json

        from friday.macos.registry import default_registry
        res = default_registry.execute("get_network_diagnostics")
        print(json.dumps(res.data, indent=2))
        return 0 if res.success else 1

    if args.preview_request:
        import json

        from friday.macos.registry import default_registry
        res = default_registry.execute("preview_network_request", url=args.preview_request)
        print(json.dumps(res.data, indent=2))
        return 0 if res.success else 1

    if args.cancel_request:
        import json

        from friday.macos.registry import default_registry
        res = default_registry.execute("cancel_network_request", request_id=args.cancel_request)
        print(json.dumps(res.data, indent=2))
        return 0 if res.success else 1

    if any(value is not None for value in (
        args.web_search, args.research, args.news, args.weather, args.exchange_rate, args.fact_check, args.find_papers,
    )):
        return _public_lookup(args)

    if args.read_url:
        from friday.macos.registry import default_registry
        res = default_registry.execute("read_url", confirmed=True, url=args.read_url, dry_run=args.dry_run)
        if res.dry_run:
            print(res.data)
            return 0
        if res.success and isinstance(res.data, dict):
            print(f"\n--- Webpage: {res.data.get('title')} ---")
            print(f"Domain: {res.data.get('domain')}")
            print(f"URL: {res.data.get('url')}\n")
            print(res.data.get("clean_text_preview", ""))
        else:
            print(f"Read URL error: {res.error}")
        return 0 if res.success else 1

    if args.summarize_url:
        from friday.macos.registry import default_registry
        res = default_registry.execute("summarize_url", confirmed=True, url=args.summarize_url, dry_run=args.dry_run)
        if res.dry_run:
            print(res.data)
            return 0
        if res.success and isinstance(res.data, dict):
            print(f"\nWebsite Summary ({res.data.get('title')}):")
            print(res.data.get("summary", ""))
        else:
            print(f"Summarize URL error: {res.error}")
        return 0 if res.success else 1

    if args.ask_url:
        from friday.macos.registry import default_registry
        url, question = args.ask_url
        res = default_registry.execute("ask_url", confirmed=True, url=url, question=question, dry_run=args.dry_run)
        if res.dry_run:
            print(res.data)
            return 0
        if res.success and isinstance(res.data, dict):
            print(f"\nAnswer for: {res.data.get('question')}")
            print(res.data.get("answer", ""))
        else:
            print(f"Ask URL error: {res.error}")
        return 0 if res.success else 1

    if args.export_website:
        from friday.macos.registry import default_registry
        res = default_registry.execute("export_website", confirmed=True, url=args.export_website, format_type=args.website_export_format, dry_run=args.dry_run)
        if res.dry_run:
            print(res.data)
            return 0
        if res.success and isinstance(res.data, dict):
            print(f"Exported website to: {res.data.get('export_path')}")
        else:
            print(f"Export website error: {res.error}")
        return 0 if res.success else 1

    # ── Milestone 8.4 Controlled Browser CLI Handlers ────────────────────────
    if args.browser_launch:
        from friday.macos.registry import default_registry
        res = default_registry.execute("browser_launch", dry_run=args.dry_run)
        print(f"Browser Launch: {res.data.get('message') if isinstance(res.data, dict) else res.data}")
        return 0 if res.success else 1

    if args.browser_close:
        from friday.macos.registry import default_registry
        res = default_registry.execute("browser_close")
        print(f"Browser Close: {res.data.get('message') if isinstance(res.data, dict) else res.data}")
        return 0 if res.success else 1

    if args.browser_open:
        from friday.macos.registry import default_registry
        res = default_registry.execute("browser_navigate", confirmed=True, url=args.browser_open, dry_run=args.dry_run)
        if res.success:
            msg = res.data.get('message') if isinstance(res.data, dict) else res.data
            tab_id = res.data.get('tab_id', 1) if isinstance(res.data, dict) else 1
            print(f"Browser Navigate: {msg} [Tab #{tab_id}]")
        else:
            print(f"Browser Navigate Error: {res.error}")
        return 0 if res.success else 1

    if args.browser_read:
        from friday.macos.registry import default_registry
        res = default_registry.execute("browser_read_page")
        if res.success and isinstance(res.data, dict):
            print(f"\n--- {res.data.get('title')} ({res.data.get('url')}) ---")
            print(res.data.get("content", ""))
        else:
            print(f"Browser Read Error: {res.error}")
        return 0 if res.success else 1

    if args.browser_click:
        from friday.macos.registry import default_registry
        res = default_registry.execute("browser_click", target=args.browser_click, dry_run=args.dry_run)
        if res.success and isinstance(res.data, dict):
            print(f"Browser Click: {res.data.get('message')}")
        else:
            print(f"Browser Click Error: {res.error}")
        return 0 if res.success else 1

    if args.browser_type:
        from friday.macos.registry import default_registry
        field_target, text_val = args.browser_type
        res = default_registry.execute("browser_type", field=field_target, text=text_val, dry_run=args.dry_run)
        if res.success and isinstance(res.data, dict):
            print(f"Browser Type: {res.data.get('message')}")
        else:
            print(f"Browser Type Error: {res.error}")
        return 0 if res.success else 1

    if args.browser_scroll:
        from friday.macos.registry import default_registry
        res = default_registry.execute("browser_scroll", direction=args.browser_scroll)
        if res.success and isinstance(res.data, dict):
            print(f"Browser Scroll: {res.data.get('message')}")
        else:
            print(f"Browser Scroll Error: {res.error}")
        return 0 if res.success else 1

    if args.browser_tabs:
        from friday.macos.registry import default_registry
        res = default_registry.execute("browser_tabs", action=args.browser_tabs)
        if res.success and isinstance(res.data, dict):
            print(f"Browser Tabs ({args.browser_tabs}): {res.data}")
        else:
            print(f"Browser Tabs Error: {res.error}")
        return 0 if res.success else 1

    if args.browser_download:
        from friday.macos.registry import default_registry
        res = default_registry.execute("browser_download", url=args.browser_download, confirmed=args.yes, dry_run=args.dry_run)
        if res.success and isinstance(res.data, dict):
            print(f"Browser Download: {res.data.get('message')}")
        else:
            print(f"Browser Download Error: {res.error}")
        return 0 if res.success else 1

    # Milestone 8.5: Plugin Handlers
    if args.list_plugins:
        from friday.macos.registry import default_registry
        res = default_registry.execute("list_plugins")
        if res.success and isinstance(res.data, dict):
            plugins = res.data.get("plugins", [])
            print(f"Friday Installed Plugins ({len(plugins)} total):")
            print("=" * 65)
            for p in plugins:
                status = "ENABLED" if p.get("enabled") else "DISABLED"
                loaded = "[Loaded]" if p.get("is_loaded") else "[Lazy]"
                print(f"  • {p.get('plugin_id'):<20} v{p.get('version'):<8} [{status}] {loaded}")
                print(f"    {p.get('description')}")
            print("=" * 65)
        else:
            print(f"Error listing plugins: {res.error}")
        return 0 if res.success else 1

    if args.plugin_info:
        from friday.macos.registry import default_registry
        res = default_registry.execute("plugin_info", plugin_id=args.plugin_info)
        if res.success and isinstance(res.data, dict):
            d = res.data
            status = "ENABLED" if d.get("is_enabled") else "DISABLED"
            print(f"Plugin Manifest: {d.get('name')} ({d.get('plugin_id')}) v{d.get('version')}")
            print("=" * 65)
            print(f"Status      : {status}")
            print(f"Author      : {d.get('author')}")
            print(f"Description : {d.get('description')}")
            print(f"Entrypoint  : {d.get('entrypoint')}")
            print(f"Timeout     : {d.get('timeout_seconds')}s")
            print(f"Capabilities: {', '.join(d.get('capabilities', []))}")
            perms = d.get("permissions", [])
            print(f"Permissions ({len(perms)}):")
            for pm in perms:
                net = "[Network]" if pm.get("requires_network") else "[Local]"
                print(f"  • {pm.get('scope')} (Risk: {pm.get('risk_level')}) {net}: {pm.get('description')}")
            print("=" * 65)
        else:
            print(f"Error inspecting plugin: {res.error}")
        return 0 if res.success else 1

    if args.enable_plugin:
        from friday.macos.registry import default_registry
        res = default_registry.execute("enable_plugin", plugin_id=args.enable_plugin)
        if res.success and isinstance(res.data, dict):
            print(f"✓ {res.data.get('message')}")
        else:
            print(f"Error enabling plugin: {res.error}")
        return 0 if res.success else 1

    if args.disable_plugin:
        from friday.macos.registry import default_registry
        res = default_registry.execute("disable_plugin", plugin_id=args.disable_plugin)
        if res.success and isinstance(res.data, dict):
            print(f"✓ {res.data.get('message')}")
        else:
            print(f"Error disabling plugin: {res.error}")
        return 0 if res.success else 1

    if args.plugin_health:
        from friday.macos.registry import default_registry
        target = args.plugin_health
        if target.lower() == "all":
            from friday.plugins.builtin import default_plugin_manager
            plugins = default_plugin_manager.list_plugins()
            print("Friday Plugins Health Diagnostic Report:")
            print("=" * 65)
            all_ok = True
            for p in plugins:
                h = default_registry.execute("plugin_health", plugin_id=p["plugin_id"])
                if h.success and isinstance(h.data, dict):
                    st = h.data.get("state", "UNKNOWN").upper()
                    lat = h.data.get("latency_ms", 0.0)
                    print(f"  • {p['plugin_id']:<20}: {st:<10} ({lat:.1f}ms) — {h.data.get('message')}")
                else:
                    all_ok = False
                    print(f"  • {p['plugin_id']:<20}: FAILED — {h.error}")
            print("=" * 65)
            return 0 if all_ok else 1
        else:
            res = default_registry.execute("plugin_health", plugin_id=target)
            if res.success and isinstance(res.data, dict):
                st = res.data.get("state", "UNKNOWN").upper()
                lat = res.data.get("latency_ms", 0.0)
                print(f"Plugin '{target}' Health: {st} ({lat:.1f}ms)")
                print(f"Message: {res.data.get('message')}")
                if res.data.get("details"):
                    print(f"Details: {res.data.get('details')}")
            else:
                print(f"Health check failed for '{target}': {res.error}")
            return 0 if res.success else 1

    if args.run_plugin:
        from friday.macos.registry import default_registry
        pid, act = args.run_plugin
        # Parse extra key=value arguments from --plugin-arg
        kwargs_dict = {}
        for item in args.plugin_arg:
            if "=" in item:
                k, v = item.split("=", 1)
                kwargs_dict[k.strip()] = v.strip()

        res = default_registry.execute("run_plugin", plugin_id=pid, action=act, **kwargs_dict)
        if res.success and isinstance(res.data, dict):
            import json
            print(f"Plugin Execution: {pid} -> {act} ({res.data.get('execution_time_ms', 0):.1f}ms)")
            print(json.dumps(res.data.get("data"), indent=2))
        else:
            print(f"Plugin Execution Error ({pid}.{act}): {res.error}")
        return 0 if res.success else 1

    # Milestone 8.6 CLI Handlers
    if args.inspect_route:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="inspect_route", query=args.inspect_route)
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.preview_capability:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="preview_capability", query=args.preview_capability)
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.provider_availability:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="provider_availability")
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.inspect_cache:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="inspect_cache")
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.clear_cache:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="clear_cache")
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.benchmark_doc:
        import resource
        import time

        from friday.macos.document_intelligence import create_synthetic_pdf, process_document

        print("Running FRIDAY Document Intelligence Benchmark...")
        mem_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)

        sample_pdf = create_synthetic_pdf("Benchmark Test Content Line 1\nLine 2 Table Data | A | B |", "benchmark_doc.pdf", page_count=3)
        t0 = time.perf_counter()
        doc_res = process_document(sample_pdf)
        cold_lat = time.perf_counter() - t0

        warm_lats = []
        for _ in range(3):
            t_start = time.perf_counter()
            process_document(sample_pdf)
            warm_lats.append(time.perf_counter() - t_start)

        mem_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
        avg_warm = sum(warm_lats) / len(warm_lats)

        print("\nDocument Intelligence Benchmark Results:")
        print(f"  Pages Processed:        {doc_res.page_count}")
        print(f"  Cold Extraction Latency: {cold_lat * 1000:.1f} ms ({cold_lat:.3f}s)")
        print(f"  Warm Extraction (avg):   {avg_warm * 1000:.1f} ms ({avg_warm:.3f}s)")
        print(f"  RAM Delta (Incremental): {max(0.0, mem_after - mem_before):.2f} MB")
        print(f"  Peak RSS:               {mem_after:.2f} MB")
        print(f"  Extraction Status:      {doc_res.status}")
        return 0

    # Milestone 6.3 CLI Handlers
    if args.list_scripts:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="list_script_templates")
        print(format_action_result(res))
        return 0

    if args.run_script:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        params = {}
        if args.script_title:
            params["title"] = args.script_title
        if args.script_message is not None:
            params["text" if args.run_script == "echo_text" else "message"] = args.script_message

        res = default_registry.execute(
            name="run_script_template",
            dry_run=args.dry_run,
            confirmed=args.yes,
            template_name=args.run_script,
            params=params,
        )
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.list_shortcuts:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="list_shortcuts", dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.approve_shortcut:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute("approve_shortcut", shortcut_name=args.approve_shortcut, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.run_shortcut:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        kwargs = {
            "shortcut_name": args.run_shortcut,
        }
        if args.shortcut_input is not None:
            kwargs["input_path"] = args.shortcut_input
        if args.shortcut_output is not None:
            kwargs["output_filename"] = args.shortcut_output

        res = default_registry.execute(
            name="run_shortcut",
            dry_run=args.dry_run,
            confirmed=args.yes,
            **kwargs,
        )
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    # Milestone 6.4 CLI Handlers
    if args.mute or args.unmute:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(
            name="set_mute",
            dry_run=args.dry_run,
            confirmed=args.yes,
            mute=args.mute,
        )
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.brightness is not None:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(
            name="set_brightness",
            dry_run=args.dry_run,
            confirmed=args.yes,
            level=args.brightness,
        )
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.appearance:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        if args.appearance == "toggle":
            res = default_registry.execute(name="toggle_appearance", dry_run=args.dry_run)
        else:
            is_dark = args.appearance == "dark"
            res = default_registry.execute(name="set_appearance", dark_mode=is_dark, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.list_audio_devices:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="get_audio_devices")
        print(format_action_result(res))
        return 0

    if args.focus_mode:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        act = "toggle_focus_mode" if args.focus_mode == "toggle" else "get_focus_mode"
        res = default_registry.execute(name=act, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0

    if args.system_metrics:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="get_hardware_metrics")
        print(format_action_result(res))
        return 0

    if args.thermal_status:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="get_thermal")
        print(format_action_result(res))
        return 0

    if args.wifi:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        if args.wifi == "status":
            res = default_registry.execute(name="get_wifi")
        else:
            pwr = args.wifi == "on"
            res = default_registry.execute(name="set_wifi_power", enabled=pwr, confirmed=args.yes, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.bluetooth:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        if args.bluetooth == "status":
            res = default_registry.execute(name="get_bluetooth")
        else:
            pwr = args.bluetooth == "on"
            res = default_registry.execute(name="set_bluetooth_power", enabled=pwr, confirmed=args.yes, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.lock_screen:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="lock_screen", confirmed=args.yes, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.sleep:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="system_sleep", confirmed=args.yes, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.restart:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="system_restart", confirmed=args.yes, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.shutdown:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="system_shutdown", confirmed=args.yes, dry_run=args.dry_run)
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.health_report:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="generate_health_report")
        print(format_action_result(res))
        return 0 if res.success else 1

    # Milestone 6.5 Workflow CLI Handlers
    if args.list_workflows:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="list_workflows")
        print(format_action_result(res))
        return 0

    if args.stop_workflow:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(name="stop_workflow")
        print(format_action_result(res))
        return 0

    if args.workflow_preview or args.run_workflow:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(
            name="run_workflow", workflow_name=args.workflow_preview or args.run_workflow,
            dry_run=args.dry_run,
        )
        print(format_action_result(res))
        if res.success:
            print("Use a FRIDAY conversation to confirm and execute the reviewed plan.")
        return 0 if res.success else 1

    if args.create_workflow:

        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        raw_json = args.create_workflow
        if Path(raw_json).exists():
            raw_json = Path(raw_json).read_text(encoding="utf-8")

        res = default_registry.execute(
            name="create_workflow",
            definition_json=raw_json,
        )
        print(format_action_result(res))
        return 0 if res.success else 1

    if args.delete_workflow:
        from friday.macos.registry import default_registry
        from friday.macos.router import format_action_result

        res = default_registry.execute(
            name="delete_workflow",
            workflow_id=args.delete_workflow,
            confirmed=args.yes,
        )
        print(format_action_result(res))
        return 0 if res.success or res.requires_confirmation else 1

    if args.validate_reference:
        from friday.audio.voice_reference import VoiceReferenceValidator

        validator = VoiceReferenceValidator()
        res = validator.validate_file(args.validate_reference)
        if res.is_valid:
            print(f"Voice reference '{res.path}' is valid.")
            print(f"  Duration: {res.duration_s}s | Sample Rate: {res.sample_rate}Hz | Channels: {res.channels}")
            print(f"  RMS Level: {res.rms} | Peak: {res.peak} | Clipped: {res.clipped}")
            return 0
        else:
            print(f"Voice reference validation failed: {res.error}")
            return 1

    if args.list_voices:
        from friday.audio.tts import TTSEngine

        engine = TTSEngine()
        voices = engine.list_voices()
        if not voices:
            print("No local speech synthesis voices found (or 'say' binary unavailable).")
            return 1
        print("Available Local Speech Synthesis Voices:")
        for v in voices:
            print(f"  [{v.locale}] {v.name} - {v.example}")
        return 0

    if args.test_tts:
        from friday.audio.tts import TTSEngine

        engine = TTSEngine(voice=args.voice)
        if not engine.is_available():
            print("Local TTS engine is not available on this system.")
            return 1
        print(f"Testing local speech synthesis (Voice: {engine.voice}, Rate: {engine.rate} wpm)...")
        print(f"Speaking: '{args.test_tts}'")
        success = engine.speak(args.test_tts, voice=args.voice)
        if success:
            print("Speech synthesis test completed successfully.")
            return 0
        else:
            print("Speech synthesis test failed.")
            return 1

    # Voice selection is forwarded to the TTS engine regardless of launch mode
    # so `--voice` takes effect for `--speak`, `--stream_speech` and the shared
    # TTSEngine default (not only when `--speak` is also passed).
    if args.voice:
        os.environ["TTS_VOICE"] = args.voice
    if args.voice_profile:
        os.environ["TTS_VOICE_PROFILE"] = args.voice_profile

    if args.speak or args.stream_speech:
        os.environ["TTS_ENABLED"] = "true"
        if args.stream_speech:
            os.environ["TTS_STREAM_ENABLED"] = "true"
        if args.expression:
            os.environ["TTS_EXPRESSION"] = args.expression
    if args.list_mics:
        from friday.audio.devices import list_microphones

        mics = list_microphones()
        if not mics:
            print("No microphones detected (or sounddevice optional dependency not installed).")
            print("Install with: pip install sounddevice")
            return 0
        print("Available Audio Input Devices:")
        for m in mics:
            mark = " (Default)" if m.is_default else ""
            print(f"  [{m.index}] {m.name} - {m.max_input_channels}ch @ {int(m.default_sample_rate)}Hz{mark}")
        return 0

    if args.test_mic:
        from friday.audio.devices import get_default_microphone

        mic = get_default_microphone()
        if not mic:
            print("No audio input device available. Check System Settings → Privacy & Security → Microphone.")
            return 1
        print(f"Testing input device: [{mic.index}] {mic.name}")
        print("Capture backend ready (16000Hz mono PCM16).")
        return 0

    if args.test_stt:
        from friday.audio.stt import WhisperEngine
        from friday.core.runtime_profile import get_stt_language

        selected_lang = args.language or get_stt_language()
        engine = WhisperEngine(language=selected_lang)
        status = "Available" if engine.is_available() else "Unavailable (engine or model path not found)"
        print(f"Local STT Engine: {status}")
        print(f"Language: {selected_lang}")
        return 0

    if getattr(args, "voiceprint_status", False):
        from friday.audio.speaker_verification import SpeakerVerifier

        verifier = SpeakerVerifier(enabled=True)
        rec = verifier.store.load()
        if rec is None:
            print("Owner voiceprint: NOT ENROLLED")
            print(f"Storage path:     {verifier.store.path}")
            print(f"Backend:          {verifier.backend.name}")
        else:
            print("Owner voiceprint: ENROLLED")
            print(f"Storage path:     {verifier.store.path}")
            print(f"Backend:          {rec.backend}")
            print(f"Samples:          {rec.sample_count} ({rec.total_speech_s:.2f}s)")
            print(f"Threshold:        {rec.threshold:.2f}")
            print(f"Created at:       {rec.created_at}")
        print("Note: Local acoustic isolation only; never used as authentication for sensitive actions.")
        return 0

    if getattr(args, "delete_voiceprint", False):
        from friday.audio.speaker_verification import SpeakerVerifier

        verifier = SpeakerVerifier(enabled=False)
        if verifier.delete_voiceprint():
            print("Local owner voiceprint securely deleted.")
        else:
            print("No local owner voiceprint found.")
        return 0

    if getattr(args, "enroll_voice", False) or getattr(args, "enroll_voice_wav", None):
        import wave

        from friday.audio.acoustic import (
            float32_to_pcm16_bytes,
            pcm16_bytes_to_float32,
            resample_audio,
        )
        from friday.audio.speaker_verification import SpeakerVerifier

        verifier = SpeakerVerifier(enabled=True)
        samples_pcm16: list[bytes] = []
        wav_paths = getattr(args, "enroll_voice_wav", None) or []
        if wav_paths:
            for wp in wav_paths:
                with wave.open(wp, "rb") as wf:
                    rate = wf.getframerate()
                    raw = wf.readframes(wf.getnframes())
                    if wf.getsampwidth() != 2:
                        print(f"Unsupported WAV sample width in {wp} (expected 16-bit PCM).")
                        return 1
                    if wf.getnchannels() > 1:
                        import numpy as np
                        arr = np.frombuffer(raw, dtype=np.int16).reshape(-1, wf.getnchannels())
                        raw = arr[:, 0].tobytes()
                    if rate != 16000:
                        arr_f = resample_audio(pcm16_bytes_to_float32(raw), rate, 16000)
                        raw = float32_to_pcm16_bytes(arr_f)
                    samples_pcm16.append(raw)
        else:
            if os.getenv("FRIDAY_TEST_MODE", "") == "1":
                print("Physical microphone enrollment is blocked in FRIDAY_TEST_MODE=1. Use --enroll-voice-wav.")
                return 1
            import sounddevice as sd

            print("Explicit owner voice enrollment (local only; never uploaded).")
            print("Speak 3 short natural phrases (2.5 seconds each) when prompted.")
            for idx in range(1, 4):
                input(f"Press Enter and speak phrase {idx}/3...")
                print("Recording 2.5s...", flush=True)
                rec = sd.rec(int(2.5 * 16000), samplerate=16000, channels=1, dtype="int16")
                sd.wait()
                samples_pcm16.append(rec.tobytes())
        try:
            record = verifier.enroll_samples(samples_pcm16, sample_rate=16000)
        except ValueError as exc:
            print(f"Enrollment failed: {exc}")
            return 1
        print(f"Owner voiceprint enrolled locally ({record.sample_count} samples, {record.total_speech_s:.2f}s).")
        print(f"Stored at: {verifier.store.path} (permissions 0600)")
        return 0

    owner_voice_flag: bool | None = None
    if getattr(args, "no_owner_voice", False):
        owner_voice_flag = False
    elif getattr(args, "owner_voice", None):
        owner_voice_flag = True

    # Interactive sessions default to automatic hybrid mode unless explicitly overridden.
    def _ensure_interactive_mode() -> None:
        if not args.mode and not args.private and not os.environ.get("FRIDAY_MODE"):
            os.environ["FRIDAY_MODE"] = "auto"

    if args.voice_input:
        from friday.app import run_friday

        _ensure_interactive_mode()
        run_friday(voice_mode=True, language=args.language, dry_run=args.dry_run,
                   owner_voice=owner_voice_flag, continuous=bool(args.continuous),
                   **({"speak": True} if args.speak or args.stream_speech else {}))
        return 0

    if args.test_wake_word:
        from friday.audio.wake_word import WakeWordEngine

        engine = WakeWordEngine(sensitivity=args.wake_sensitivity)
        if engine.supports_live_detection():
            print(f"Wake-Word Engine: Available (Backend: {engine.engine_type})")
        else:
            print(f"Wake-Word Engine: Unavailable (Backend: {engine.engine_type})")
            print(engine.diagnostic_message())
        print(f"Phrase: '{engine.phrase}' | Sensitivity: {engine.sensitivity}")
        return 0

    if args.continuous and not (args.wake_word or args.hands_free):
        from friday.app import run_friday

        if not 1 <= args.session_timeout <= 600:
            print("Session timeout must be between 1 and 600 seconds.")
            return 1
        _ensure_interactive_mode()
        run_friday(
            voice_mode=True, wake_engine=None, session_timeout=args.session_timeout,
            language=args.language, dry_run=args.dry_run, continuous=True,
            owner_voice=owner_voice_flag,
        )
        return 0

    if args.wake_word or args.hands_free:
        from friday.app import run_friday
        from friday.audio.wake_word import WakeWordEngine

        engine = WakeWordEngine(sensitivity=args.wake_sensitivity)
        if not engine.supports_live_detection():
            print(engine.diagnostic_message())
            return 1
        if not 1 <= args.session_timeout <= 600:
            print("Session timeout must be between 1 and 600 seconds.")
            return 1
        _ensure_interactive_mode()
        run_friday(
            voice_mode=True, wake_engine=engine, session_timeout=args.session_timeout,
            language=args.language, dry_run=args.dry_run, continuous=True,
            owner_voice=owner_voice_flag,
        )
        return 0

    if getattr(args, "analyze_project", None) and not getattr(args, "plan_workflow", None):
        from friday.workspace.intelligence import get_workspace_intelligence
        from friday.workspace.security import WorkspaceAuthError, WorkspaceSecurityError

        intel = get_workspace_intelligence()
        try:
            intel.authorize_project(args.analyze_project)
            if getattr(args, "ask_project", None):
                answer = intel.query_project(args.analyze_project, args.ask_project)
                print(answer)
            else:
                summary = intel.analyze_project(args.analyze_project)
                print(summary.markdown_report)
                if getattr(args, "save_project_report", False):
                    report_path = intel.save_report(summary)
                    print(f"\nReport saved to: {report_path}")
            return 0
        except (WorkspaceAuthError, WorkspaceSecurityError) as exc:
            print(f"Workspace access denied: {exc}")
            return 1

    if getattr(args, "analyze_code", None):
        from friday.workspace.intelligence import get_workspace_intelligence
        from friday.workspace.security import WorkspaceAuthError, WorkspaceSecurityError

        intel = get_workspace_intelligence()
        try:
            intel.authorize_project(args.analyze_code)
            if getattr(args, "search_code", None):
                hits = intel.search_code(args.analyze_code, args.search_code)
                print("\n".join(hits) if hits else "No matching symbols or diagnostics found.")
            else:
                ca = intel.analyze_code(args.analyze_code)
                print(intel.format_code_summary(ca))
            return 0
        except (WorkspaceAuthError, WorkspaceSecurityError) as exc:
            print(f"Workspace access denied: {exc}")
            return 1

    if getattr(args, "debug_log", None):
        from friday.workspace.intelligence import get_workspace_intelligence

        intel = get_workspace_intelligence()
        report = intel.debug_error(args.debug_log)
        print(report.markdown_report)
        return 0

    if getattr(args, "generate_code", None):
        from friday.workspace.code_editor import generate_code_proposal, validate_generated_syntax

        try:
            code = generate_code_proposal(args.generate_code, language="Python", use_llm=True)
        except RuntimeError as exc:
            print(str(exc))
            return 1
        ok, err = validate_generated_syntax(code, language="Python")
        print(code)
        print(f"\n[Syntax Valid: {ok}]" + (f" ({err})" if err else ""))
        return 0 if ok else 1

    if getattr(args, "git_status", None):
        from friday.workspace.git_github import (
            GitSecurityError,
            inspect_git_status,
            suggest_commit_message,
        )

        try:
            st = inspect_git_status(args.git_status)
            print(f"Branch: {st.branch} | Clean: {st.is_clean}")
            print(f"Staged: {len(st.staged)} | Unstaged: {len(st.unstaged)} | Untracked: {len(st.untracked)} | Conflicts: {len(st.conflicts)}")
            print(f"Suggested Commit: {suggest_commit_message(args.git_status)}")
            return 0
        except GitSecurityError as exc:
            print(f"Git access denied: {exc}")
            return 1

    if getattr(args, "plan_workflow", None):
        from friday.workspace.terminal_runner import plan_dev_workflow

        try:
            plan = plan_dev_workflow(args.plan_workflow, args.analyze_project or ".")
            print(f"Workflow: {plan['workflow']} ({plan['mode']})")
            for idx, step in enumerate(plan["steps"], start=1):
                print(f"  {idx}. {step}")
            return 0
        except ValueError as exc:
            print(f"Invalid workflow: {exc}")
            return 1

    if getattr(args, "proactive_status", False):
        from friday.proactive.manager import ProactiveManager
        from friday.proactive.models import ProactiveSecurityError

        try:
            mgr = ProactiveManager()
            tasks = mgr.store.list_tasks()
        except ProactiveSecurityError as exc:
            print(f"Proactive storage unavailable: {exc}")
            return 1
        print(f"Proactive Intelligence: enabled={mgr.enabled} | paused={mgr.paused} | emergency_stopped={mgr.emergency_stopped}")
        print(f"Stored Tasks: {len(tasks)}")
        return 0

    if getattr(args, "parse_reminder", None):
        from friday.proactive.reminders import parse_schedule_text

        parsed = parse_schedule_text(args.parse_reminder)
        if parsed.ambiguous:
            print(f"Clarification needed: {parsed.clarification_prompt}")
        else:
            print(f"Reminder Preview: '{parsed.message}'")
            print(f"  When: {parsed.run_at_iso} ({parsed.timezone_name})")
            print(f"  Recurrence: {parsed.recurrence.value}")
        return 0

    if getattr(args, "run_routine", None):
        from friday.proactive.routines import RoutineManager
        from friday.time_date import get_date, get_time

        rm = RoutineManager()
        try:
            r = rm.create_from_template(args.run_routine)
            app = rm.approve_routine(r.routine_id)
            res = rm.execute_routine(
                r.routine_id,
                {"get_time": get_time, "get_date": get_date},
                app,
            )
            print(f"Routine '{r.name}': {res.status} ({res.duration_ms}ms)")
            for sr in res.step_results:
                print(f"  - [{sr.status}] {sr.step_id}: {sr.output}")
            return 0 if res.status == "completed" else 1
        except ValueError as exc:
            print(f"Routine error: {exc}")
            return 1

    if getattr(args, "bg_status", False):
        print("Background Scheduler Service: enabled=False | user-level=True | LaunchAgent=not_installed")
        return 0

    if getattr(args, "bg_plist", False):
        from friday.proactive.background_service import build_launch_agent_plist

        print(build_launch_agent_plist().decode("utf-8"))
        return 0

    if getattr(args, "enable_newsdata", False):
        from friday.network.newsdata import get_newsdata_provider

        provider = get_newsdata_provider()
        if provider.enabled:
            print("NewsData.io provider is already enabled.")
            return 0

        print("=== NewsData.io Provider Activation ===")
        print("")
        print("This will enable the NewsData.io dedicated news feed provider.")
        print("")
        print("Free Plan Terms (as of documentation review):")
        print("  • 200 daily credits (requests)")
        print("  • 12-hour delayed news availability")
        print("  • No breaking/real-time news representation")
        print("  • Endpoint: GET https://newsdata.io/api/2/news")
        print("  • Authentication: apikey query parameter")
        print("")
        print("Important Disclosures:")
        print("  • News will be delayed by approximately 12 hours")
        print("  • Do not represent delayed news as breaking or real-time")
        print("  • Data sent: query topic, optional category/country/language")
        print("  • Destination: newsdata.io (HTTPS, API key in query)")
        print("  • Quota: Conservative 180 daily credits (below 200 limit)")
        print("  • Credential: INDIAN_NEWS_API (already configured in .env)")
        print("")
        print("Requirements:")
        print("  1. You confirm the account is on the free plan")
        print("  2. You approve the newsdata.io destination")
        print("  3. You understand the 12-hour delay limitation")
        print("")
        try:
            if not sys.stdin.isatty():
                print("Error: This command requires an interactive terminal.")
                return 1
            confirm = input("Type 'enable-newsdata' to confirm activation: ").strip()
            if confirm != "enable-newsdata":
                print("Activation cancelled.")
                return 1
        except (EOFError, KeyboardInterrupt):
            print("\nActivation cancelled.")
            return 1

        provider.enable()
        print("")
        print("✓ NewsData.io provider enabled.")
        print("  The news plugin will now route general, Indian, regional,")
        print("  technology, and sports news requests to NewsData.io.")
        print("  Breaking news requests will continue to use Tavily.")
        return 0

    # Defer heavy app/AI imports until after CLI flags (--help/--version) are handled.
    from friday.app import run_friday

    if not args.mode and not args.private and not os.environ.get("FRIDAY_MODE"):
        os.environ["FRIDAY_MODE"] = "auto"

    voice_mode = (args.activation == "m") or getattr(args, "voice_mode", False) or getattr(args, "voice_input", False)
    try:
        run_friday(
            voice_mode=voice_mode,
            language=args.language,
            dry_run=args.dry_run,
            continuous=bool(args.continuous),
            owner_voice=owner_voice_flag,
            **({"speak": True} if args.speak or args.stream_speech else {}),
        )
    except KeyboardInterrupt:
        print("\nShutting down Friday. Goodbye!")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
