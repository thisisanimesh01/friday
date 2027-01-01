"""Unified Intelligent Capability Router for Friday (Milestone 8.6).

Architectural Principles:
1. Strict Priority Hierarchy:
   - Priority 1: Deterministic Local Tools & ActionRegistry (e.g., calculator, system controls, memory).
   - Priority 2: Local Ollama (in-context Q&A, synthesis, conversational logic).
   - Priority 3: Approved Plugins & External Capabilities (via NetworkGateway with explicit authorization).
2. Multi-Dimensional Request Classification:
   - Intent, Required Capability, Information Freshness, Network Requirement,
     Privacy Sensitivity, Resource Consumption, and Authorization Requirement.
3. Multi-Capability Planning & Bounded Execution:
   - Decomposes compound requests into an ordered sequence of executable capability steps.
   - LLM cannot independently grant permissions or bypass boundaries.
4. Information Freshness Tracking:
   - Distinguishes CURRENT, CACHED, STALE, LOCALLY_INFERRED, and UNAVAILABLE information.
5. Circuit Breaker & Graceful Fallback:
   - Handles network dropouts, DNS errors, and unavailable LLM/APIs without fabricating facts.
6. Apple M1 Performance Targets:
   - Routing decision latency < 10ms.
   - Memory overhead < 20MB.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Optional, Tuple

from friday.logger import get_logger
from friday.macos.registry import ActionRegistry, default_registry
from friday.network.cache import FreshnessState, get_public_cache
from friday.network.circuit import get_connectivity_manager
from friday.network.newsdata import get_newsdata_provider
from friday.plugins.builtin import default_plugin_manager
from friday.plugins.framework import PluginManager
from friday.runtime_mode import (
    get_mode,
    is_offline_mode,
)

logger = get_logger("CapabilityRouter")


class CapabilityType(str, Enum):
    LOCAL_DETERMINISTIC = "local_deterministic"  # Memory, AST Calculator, macOS control, Workspace
    LOCAL_INFERENCE = "local_inference"          # Local Ollama qwen2.5:3b
    EXTERNAL_API = "external_api"                # Weather, Exchange, Crossref, Arxiv via Gateway
    EXTERNAL_SEARCH = "external_search"          # DuckDuckGo, Brave search
    PLUGIN = "plugin"                            # PluginManager first-party plugins


class PrivacySensitivity(str, Enum):
    PUBLIC = "public"          # General factual knowledge, public web data
    WORKSPACE = "workspace"    # Authorized ~/Desktop/friday_workspace/
    PERSONAL = "personal"      # System preferences, user memories
    RESTRICTED = "restricted"  # Permanently blocked ~/Desktop/me and she/, private credentials


class ResourceTier(str, Enum):
    LIGHT = "light"      # < 5ms, < 1MB (deterministic local AST, registry lookups)
    MEDIUM = "medium"    # < 500ms, < 10MB (external API, web reader)
    HEAVY = "heavy"      # > 1s, > 50MB (local LLM inference, multi-source research)


@dataclass
class CapabilityStep:
    """A discrete step within an execution plan."""
    step_id: int
    capability_name: str
    capability_type: CapabilityType
    target: str
    args: dict[str, Any]
    requires_network: bool
    requires_approval: bool
    preview_description: str
    freshness: FreshnessState = FreshnessState.CURRENT

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["capability_type"] = self.capability_type.value
        d["freshness"] = self.freshness.value
        return d


@dataclass
class RoutingDecision:
    """Detailed classification and routing plan for a user input."""
    raw_query: str
    cleaned_query: str
    intent: str
    primary_capability: CapabilityType
    target_handler: str
    requires_network: bool
    privacy_sensitivity: PrivacySensitivity
    resource_tier: ResourceTier
    freshness_required: FreshnessState
    plan: list[CapabilityStep]
    latency_ms: float = 0.0
    mode: str = "offline"
    authorized: bool = False
    authorization_reason: str = ""
    fallback_available: bool = False
    fallback_plan: Optional[list[CapabilityStep]] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.raw_query,
            "intent": self.intent,
            "primary_capability": self.primary_capability.value,
            "target_handler": self.target_handler,
            "requires_network": self.requires_network,
            "privacy_sensitivity": self.privacy_sensitivity.value,
            "resource_tier": self.resource_tier.value,
            "freshness_required": self.freshness_required.value,
            "mode": self.mode,
            "authorized": self.authorized,
            "authorization_reason": self.authorization_reason,
            "latency_ms": round(self.latency_ms, 3),
            "plan_steps": [s.to_dict() for s in self.plan],
            "fallback_available": self.fallback_available,
        }


class UnifiedCapabilityRouter:
    """Central router analyzing requests and coordinating local tools, Ollama, and plugins."""

    def __init__(
        self,
        registry: Optional[ActionRegistry] = None,
        plugin_manager: Optional[PluginManager] = None,
    ) -> None:
        self.registry = registry or default_registry
        self.plugin_manager = plugin_manager or default_plugin_manager
        self.cache = get_public_cache()
        self._route_cache: dict[str, RoutingDecision] = {}
        self._route_cache_max: int = 200
        self.connectivity = get_connectivity_manager()

    def route(self, user_input: str) -> RoutingDecision:
        """Analyze and classify a user request within 10ms deterministic routing latency."""
        # Check route cache for deterministic replay acceleration
        cache_key = user_input.strip().lower() if user_input else ""
        cached = self._route_cache.get(cache_key)
        if cached is not None:
            return cached

        t0 = time.perf_counter()
        raw = user_input or ""
        cleaned = raw.strip()
        lower = cleaned.lower()
        mode = get_mode()

        # Step 1: Detect Privacy Sensitivity
        privacy = self._classify_privacy(lower)
        if privacy == PrivacySensitivity.RESTRICTED:
            dt = (time.perf_counter() - t0) * 1000.0
            return RoutingDecision(
                raw_query=raw,
                cleaned_query=cleaned,
                intent="restricted_access_blocked",
                primary_capability=CapabilityType.LOCAL_DETERMINISTIC,
                target_handler="security_block",
                requires_network=False,
                privacy_sensitivity=privacy,
                resource_tier=ResourceTier.LIGHT,
                freshness_required=FreshnessState.CURRENT,
                plan=[],
                latency_ms=dt,
                mode=mode,
                authorized=False,
                authorization_reason="Access to permanently protected path or sensitive credentials denied.",
            )

        # Step 2: Priority 1 - Deterministic Local Tools & Math
        math_match = self._match_math(lower)
        if math_match:
            dt = (time.perf_counter() - t0) * 1000.0
            step = CapabilityStep(
                step_id=1,
                capability_name="calculator",
                capability_type=CapabilityType.LOCAL_DETERMINISTIC,
                target="plugin:calculator:calculate",
                args={"expression": math_match},
                requires_network=False,
                requires_approval=False,
                preview_description=f"Evaluate mathematical expression '{math_match}' via AST",
                freshness=FreshnessState.CURRENT,
            )
            return RoutingDecision(
                raw_query=raw,
                cleaned_query=cleaned,
                intent="calculate",
                primary_capability=CapabilityType.LOCAL_DETERMINISTIC,
                target_handler="plugin:calculator",
                requires_network=False,
                privacy_sensitivity=PrivacySensitivity.PUBLIC,
                resource_tier=ResourceTier.LIGHT,
                freshness_required=FreshnessState.CURRENT,
                plan=[step],
                latency_ms=dt,
                mode=mode,
                authorized=True,
                authorization_reason="Safe local AST calculation permitted in all modes.",
            )

        # Step 3: Priority 1 - Local System, Memory & macOS Intents
        local_intent = self._match_local_intents(lower)
        if local_intent:
            intent_name, handler, args, req_approval = local_intent
            dt = (time.perf_counter() - t0) * 1000.0
            step = CapabilityStep(
                step_id=1,
                capability_name=intent_name,
                capability_type=CapabilityType.LOCAL_DETERMINISTIC,
                target=handler,
                args=args,
                requires_network=False,
                requires_approval=req_approval,
                preview_description=f"Execute local system action '{intent_name}'",
                freshness=FreshnessState.CURRENT,
            )
            return RoutingDecision(
                raw_query=raw,
                cleaned_query=cleaned,
                intent=intent_name,
                primary_capability=CapabilityType.LOCAL_DETERMINISTIC,
                target_handler=handler,
                requires_network=False,
                privacy_sensitivity=PrivacySensitivity.PERSONAL,
                resource_tier=ResourceTier.LIGHT,
                freshness_required=FreshnessState.CURRENT,
                plan=[step],
                latency_ms=dt,
                mode=mode,
                authorized=True,
                authorization_reason="Local deterministic action permitted without external network.",
            )

        # Step 4: Priority 1 - Mode Selection & Control Intents
        mode_intent = self._match_mode_intent(lower)
        if mode_intent:
            target_mode, preview_msg = mode_intent
            dt = (time.perf_counter() - t0) * 1000.0
            step = CapabilityStep(
                step_id=1,
                capability_name="set_network_mode",
                capability_type=CapabilityType.LOCAL_DETERMINISTIC,
                target="registry:set_network_mode",
                args={"mode": target_mode},
                requires_network=False,
                requires_approval=False,
                preview_description=preview_msg,
                freshness=FreshnessState.CURRENT,
            )
            return RoutingDecision(
                raw_query=raw,
                cleaned_query=cleaned,
                intent="set_mode",
                primary_capability=CapabilityType.LOCAL_DETERMINISTIC,
                target_handler="registry:set_network_mode",
                requires_network=False,
                privacy_sensitivity=PrivacySensitivity.PERSONAL,
                resource_tier=ResourceTier.LIGHT,
                freshness_required=FreshnessState.CURRENT,
                plan=[step],
                latency_ms=dt,
                mode=mode,
                authorized=True,
                authorization_reason=f"Operating mode transition to '{target_mode}' permitted.",
            )

        # Step 5: External Services (Weather, Currency, Research, News, Web Search)
        external_match = self._match_external_intents(lower, raw)
        if external_match:
            intent_name, handler, args, fresh_req, cap_type = external_match
            dt = (time.perf_counter() - t0) * 1000.0

            # Determine authorization based on active mode
            if is_offline_mode():
                # In offline or private mode, external execution is blocked; prepare local fallback plan
                fallback_step = CapabilityStep(
                    step_id=1,
                    capability_name="local_fallback",
                    capability_type=CapabilityType.LOCAL_INFERENCE,
                    target="ollama:qwen2.5:3b",
                    args={"prompt": raw, "context": f"External network is disabled in '{mode}' mode. Provide known static information or report unavailable."},
                    requires_network=False,
                    requires_approval=False,
                    preview_description="Fallback to local Ollama inference without external queries.",
                    freshness=FreshnessState.LOCALLY_INFERRED,
                )
                return RoutingDecision(
                    raw_query=raw,
                    cleaned_query=cleaned,
                    intent=intent_name,
                    primary_capability=cap_type,
                    target_handler=handler,
                    requires_network=True,
                    privacy_sensitivity=PrivacySensitivity.PUBLIC,
                    resource_tier=ResourceTier.MEDIUM,
                    freshness_required=fresh_req,
                    plan=[],
                    latency_ms=dt,
                    mode=mode,
                    authorized=False,
                    authorization_reason=f"External request '{intent_name}' is blocked in '{mode}' mode.",
                    fallback_available=True,
                    fallback_plan=[fallback_step],
                )

            # In Online or Hybrid mode
            step = CapabilityStep(
                step_id=1,
                capability_name=intent_name,
                capability_type=cap_type,
                target=handler,
                args=args,
                requires_network=True,
                requires_approval=(mode == "hybrid"),
                preview_description=f"Query external service for '{intent_name}' with args {args}",
                freshness=fresh_req,
            )
            return RoutingDecision(
                raw_query=raw,
                cleaned_query=cleaned,
                intent=intent_name,
                primary_capability=cap_type,
                target_handler=handler,
                requires_network=True,
                privacy_sensitivity=PrivacySensitivity.PUBLIC,
                resource_tier=ResourceTier.MEDIUM,
                freshness_required=fresh_req,
                plan=[step],
                latency_ms=dt,
                mode=mode,
                authorized=True if mode == "online" else False,
                authorization_reason="Authorized in online mode" if mode == "online" else "Requires user confirmation in hybrid mode.",
            )

        # Step 6: Priority 2 - Default to Local Ollama Inference
        dt = (time.perf_counter() - t0) * 1000.0
        step = CapabilityStep(
            step_id=1,
            capability_name="chat_synthesis",
            capability_type=CapabilityType.LOCAL_INFERENCE,
            target="ollama:qwen2.5:3b",
            args={"prompt": raw},
            requires_network=False,
            requires_approval=False,
            preview_description="Synthesize conversational response via local Ollama qwen2.5:3b",
            freshness=FreshnessState.LOCALLY_INFERRED,
        )
        return RoutingDecision(
            raw_query=raw,
            cleaned_query=cleaned,
            intent="chat",
            primary_capability=CapabilityType.LOCAL_INFERENCE,
            target_handler="ollama:qwen2.5:3b",
            requires_network=False,
            privacy_sensitivity=PrivacySensitivity.PUBLIC,
            resource_tier=ResourceTier.HEAVY,
            freshness_required=FreshnessState.LOCALLY_INFERRED,
            plan=[step],
            latency_ms=dt,
            mode=mode,
            authorized=True,
            authorization_reason="Local Ollama inference permitted across all modes without external data transmission.",
        )

    def _classify_privacy(self, text: str) -> PrivacySensitivity:
        if "me and she" in text or "private_key" in text or "id_rsa" in text:
            return PrivacySensitivity.RESTRICTED
        if any(w in text for w in ("password", "api_key", "secret_token", "credit_card")):
            return PrivacySensitivity.RESTRICTED
        if any(w in text for w in ("workspace", "project files", "export file")):
            return PrivacySensitivity.WORKSPACE
        if any(w in text for w in ("my name", "remember that", "what did i say", "my preference")):
            return PrivacySensitivity.PERSONAL
        return PrivacySensitivity.PUBLIC

    def _match_math(self, text: str) -> Optional[str]:
        text = text.rstrip(" ?")
        number = r"-?\d+(?:\.\d+)?"
        for pattern, replacement in (
            (rf"({number})\s+to the power of\s+(-?\d+)", r"(\1) ** \2"),
            (rf"({number})\s+multiplied by\s+({number})", r"\1 * \2"),
            (rf"({number})\s+divided by\s+({number})", r"\1 / \2"),
            (rf"square root of\s+({number})", r"sqrt(\1)"),
            (rf"({number})\s+percent of\s+({number})", r"\1 * \2 / 100"),
            (r"(?:is (\d+) prime|(\d+) is prime)", None),
        ):
            match = re.fullmatch(r"(?:what is |calculate |compute )?" + pattern, text)
            if match:
                if replacement is None:
                    return f"isprime({match[1] or match[2]})"
                return match.expand(replacement)
        spoken_ops = {"plus": "+", "minus": "-", "multiplied by": "*", "times": "*", "divided by": "/"}
        operands = re.split(r"\s+(plus|minus|multiplied by|times|divided by)\s+",
                            re.sub(r"^(?:what is|calculate|compute|evaluate)\s+", "", text))
        if len(operands) >= 3 and all(re.fullmatch(number, operand) for operand in operands[::2]):
            return " ".join(spoken_ops.get(part, part) for part in operands)
        # Direct calculator invocation
        m = re.search(r"(?:calculate|what is|compute|evaluate)\s+([0-9\.\s\+\-\*\/\(\)\^\%]+)$", text)
        if m:
            expr = m.group(1).strip()
            if any(op in expr for op in ("+", "-", "*", "/", "%", "^", "**")):
                return expr
        # Raw arithmetic expression like "125 * 8" or "2 ** 10"
        if re.match(r"^[\s0-9\.\+\-\*\/\(\)\^\%]+$", text) and any(c.isdigit() for c in text):
            if any(op in text for op in ("+", "-", "*", "/", "%", "^")):
                return text.strip()
        return None

    def _match_local_intents(self, text: str) -> Optional[Tuple[str, str, dict, bool]]:
        # Battery / System metrics & RAM
        if any(w in text for w in ("battery", "battery status", "charge kitna hai")):
            return "system_metrics", "plugin:system_monitor:get_metrics", {}, False
        if any(w in text for w in ("system status", "cpu usage", "ram usage", "memory usage", "system ram", "check system ram", "check ram", "ram kitna hai")):
            return "system_metrics", "plugin:system_monitor:get_metrics", {}, False

        # Memory commands
        if text.startswith("remember ") or "yaad rakho" in text:
            return "store_memory", "memory:store", {"text": text}, False
        if text in ("what did i say", "recall", "kya bola tha maine"):
            return "retrieve_memory", "memory:retrieve", {"query": text}, False

        # Plugin administration
        if text in ("list plugins", "show all plugins", "plugins dikhao", "available plugins"):
            return "list_plugins", "registry:list_plugins", {}, False

        return None

    def _match_mode_intent(self, text: str) -> Optional[Tuple[str, str]]:
        # Offline mode
        if any(p in text for p in ("work offline", "switch to offline", "internet band karo", "go offline", "offline mode")):
            return "offline", "Switch Friday to strictly offline mode (0 external requests)"
        # Online mode
        if any(p in text for p in ("work online", "switch to online", "internet chalu karo", "go online", "online mode")):
            return "online", "Switch Friday to online mode with authorized external access"
        # Hybrid mode
        if any(p in text for p in ("switch to hybrid", "hybrid mode", "work in hybrid", "return to automatic hybrid mode", "automatic hybrid mode", "switch to automatic hybrid")):
            return "hybrid", "Switch Friday to hybrid mode (preview and request authorization for external services)"
        # Private mode
        if any(p in text for p in ("start a private session", "go private", "private mode", "incognito mode", "enter private mode")):
            return "private", "Switch Friday to private mode (0 external network, 0 persistence, 0 disk caching)"
        return None

    def _match_external_intents(self, lower: str, raw: str) -> Optional[Tuple[str, str, dict, FreshnessState, CapabilityType]]:
        # Weather
        m_w = re.search(r"(?:current\s+weather\s+in|weather\s+in|weather\s+of|temperature\s+in|humidity\s+in|mausam\s+kaisa\s+hai\s+in)\s+([a-zA-Z\s]+)", lower)
        if m_w:
            city = m_w.group(1).strip()
            return "get_weather", "plugin:weather:current_weather", {"city": city}, FreshnessState.CURRENT, CapabilityType.EXTERNAL_API

        # Currency
        m_c = re.search(r"(?:exchange rate from|convert|rate of|price of)\s+([a-zA-Z]{3})(?:\s+(?:to|into|in)\s+([a-zA-Z]{3}))?", lower)
        if m_c:
            base, target = m_c.group(1).upper(), m_c.group(2).upper()
            return "get_exchange_rate", "plugin:currency_exchange:exchange_rate", {"base": base, "target": target}, FreshnessState.CURRENT, CapabilityType.EXTERNAL_API

        # Academic papers
        m_p = re.search(r"(?:find papers on|search papers for|academic papers on|papers on)\s+(.*)", lower)
        if m_p:
            query = m_p.group(1).strip()
            return "find_papers", "plugin:academic_research:search_papers", {"query": query}, FreshnessState.CURRENT, CapabilityType.EXTERNAL_API

        # Web research / News / Search
        if lower.startswith("research ") or "deep research" in lower or "research on " in lower:
            topic = re.sub(r"^(?:research\s+on|research|deep\s+research)\s+", "", lower).strip()
            return "research_topic", "network:research_topic", {"topic": topic}, FreshnessState.CURRENT, CapabilityType.EXTERNAL_SEARCH

        if lower.startswith("search ") or lower.startswith("web search ") or "google karo" in lower:
            q = re.sub(r"^(?:web\s+search|search|google\s+karo)\s+", "", lower).strip()
            return "web_search", "network:web_search", {"query": q}, FreshnessState.CURRENT, CapabilityType.EXTERNAL_SEARCH

        # News headlines - NewsData.io for general/regional/Indian news when enabled, Tavily for breaking
        if (
            any(p in lower for p in ("latest news", "news about", "headlines", "samachar", "khabar", "taaza khabar", "breaking news", "live news", "space exploration", "space news", "astronomy", "vigyan yatra"))
            or re.search(r"\b(?:latest|today'?s|recent|breaking|live)\s+(?:[\w-]+\s+){0,3}news\b", lower)
        ):
            topic = re.sub(r"^(?:tell me (?:the )?|show me (?:the )?|give me (?:the )?)?(?:latest\s+|today'?s\s+|recent\s+|breaking\s+|live\s+)?(?:news\s+(?:about\s+)?|headlines\s+(?:about\s+)?|samachar\s+|khabar\s+|taaza\s+khabar\s+|space\s+)?", "", lower).strip()
            topic = re.sub(r"\bnews$", "", topic).strip()
            if not topic:
                topic = "general"

            # Check if NewsData.io is enabled
            newsdata_provider = get_newsdata_provider()
            is_breaking = any(p in lower for p in ("breaking news", "live news", "just now", "real.time", "real time"))

            if newsdata_provider.enabled and not is_breaking:
                # Route to NewsData.io for general, Indian, regional, technology, sports news
                return "get_news", "plugin:news:headlines", {"topic": topic}, FreshnessState.CURRENT, CapabilityType.EXTERNAL_API
            else:
                # Route to Tavily for breaking news or when NewsData.io is disabled
                # For general news, use a broader query
                tavily_query = "latest news headlines" if topic == "general" else f"news {topic}"
                return "get_news", "network:web_search", {"query": tavily_query}, FreshnessState.CURRENT, CapabilityType.EXTERNAL_SEARCH

        return None


# Global singleton router instance
_GLOBAL_ROUTER: Optional[UnifiedCapabilityRouter] = None


def get_capability_router() -> UnifiedCapabilityRouter:
    """Return the global unified capability router."""
    global _GLOBAL_ROUTER
    if _GLOBAL_ROUTER is None:
        _GLOBAL_ROUTER = UnifiedCapabilityRouter()
    return _GLOBAL_ROUTER
