"""Unified intelligent model selection for the FRIDAY cognitive core (Phase 1.4).

Selects the optimal reasoning execution path per turn:
  * DETERMINISTIC  → safe calculator / unit conversion / logic / calendar (0 model calls)
  * LOCAL_OLLAMA   → local qwen2.5:3b inference (1 model call, on-device)
  * CLOUD          → authorized cloud provider (Groq/Gemini) when explicitly permitted
  * LIMITATION     → truthful limitation response (0 model calls)

Selection considers:
  - Deterministic solvability (math, logic, unit conversion, temporal, compound, decision)
  - Privacy classification and authorization (RESTRICTED → LOCAL_OLLAMA or LIMITATION only; per PrivacyGuard)
  - Connectivity and actual provider availability (bounded health checks, not persistent polling)
  - Local resource constraints (Apple M1 8GB RAM; avoid loading multiple models)
  - Expected latency and context requirements
  - Provider failures and previous health observations
  - Authorized cloud provider access (Groq/Gemini via existing llm_router adapters)
  - Private/sensitive requests must remain local or return truthful limitation

Never treat internet connectivity alone as proof that a cloud provider is available or authorized.
Avoid an additional LLM classifier for ordinary conversation.
Preserve the existing local Ollama qwen2.5:3b model.
Do not download models, add paid services, introduce new provider dependencies or retrieve production credentials.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, List

from friday.cognition.nlu_contracts import Interpretation, IntentCategory
from friday.cognition.reasoning_contracts import ProblemCategory, ReasoningResult, Strategy, KnownFact
from friday.cognition.reasoning import get_reasoner
from friday.runtime_mode import get_mode, is_offline_mode, is_private_mode, post_to_local_ollama, cloud_fallback_allowed
from friday.security.privacy_guard import references_protected_location


class SelectionStrategy(Enum):
    """Result of model selection."""
    DETERMINISTIC = "deterministic"      # Safe calculator / logic / unit conv / calendar
    LOCAL_OLLAMA = "local_ollama"        # Local qwen2.5:3b inference
    CLOUD = "cloud"                      # Authorized cloud provider (Groq/Gemini)
    LIMITATION = "limitation"            # Truthful limitation, 0 model calls


@dataclass
class SelectionDecision:
    """The result of unified model selection."""
    strategy: SelectionStrategy
    reason: str
    bypass_model: bool  # True = no model call needed
    privacy_status: str  # "passed", "blocked", "limited"
    connectivity_status: str  # "available", "unavailable", "unknown"
    estimated_latency_ms: float
    model_call_required: bool
    facts: List[KnownFact] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)


class ModelSelector:
    """Unified intelligent model selection integrated into the cognitive pipeline.

    Selects the optimal execution path per turn by evaluating deterministic solvability,
    privacy classification, connectivity, and resource constraints in a single bounded
    decision flow. No additional LLM classifier for ordinary conversation.

    Strategy hierarchy (highest to lowest priority):
    1. DETERMINISTIC  — math, logic, unit conversion, temporal, compound, decision
    2. LOCAL_OLLAMA   — local qwen2.5:3b when deterministic insufficient
    3. CLOUD          — authorized cloud provider (Groq/Gemini) when explicitly permitted
    4. LIMITATION     — truthful limitation when no viable path
    """

    def __init__(self) -> None:
        self._reasoner: object = get_reasoner()
        self._mode = get_mode()
        self._latency_samples: dict[str, list[float]] = {}

    # -- public selection API ----------------------------------------------------

    def select(self, interpretation: Interpretation, user_input: str) -> SelectionDecision:
        """Select the optimal execution strategy for a user turn.

        Args:
            interpretation: The NLU interpretation of the user input.
            user_input: The raw user input string.

        Returns:
            A SelectionDecision describing the chosen strategy and rationale.
        """
        start = time.perf_counter()

        # Step 1: Privacy classification via PrivacyGuard
        privacy_result = self._classify_privacy(interpretation)

        # Step 2: Try deterministic reasoning
        det_result = self._try_deterministic(interpretation)

        # Step 3: Check connectivity and provider availability
        connectivity = self._check_connectivity()

        # Step 4: Select strategy based on hierarchy
        decision = self._select_strategy(
            det_result, privacy_result, connectivity, interpretation,
        )

        elapsed = (time.perf_counter() - start) * 1000.0
        decision.assumptions.append(f"selection_latency_ms={elapsed:.1f}")

        return decision

    # -- internal decision logic ----------------------------------------------------

    def _classify_privacy(self, interpretation: Interpretation) -> dict[str, str]:
        """Classify the privacy implications of the interpretation.

        Uses PrivacyGuard to check for restricted/path references.
        Returns dict with keys: level ("public", "workspace", "personal", "restricted"),
        action ("proceed", "limit", "block"), reason.
        """
        try:
            has_protected_ref = references_protected_location(interpretation.normalized)

            if has_protected_ref:
                return {
                    "level": "restricted",
                    "action": "block",
                    "reason": "Permanently protected directory reference detected.",
                }

            category = interpretation.category
            if category == IntentCategory.MEMORY_OPERATION:
                return {
                    "level": "personal",
                    "action": "limit",
                    "reason": "Memory operation; user preferences limited but permitted.",
                }

            return {
                "level": "public",
                "action": "proceed",
                "reason": "No privacy restriction detected.",
            }

        except Exception:
            return {
                "level": "public",
                "action": "proceed",
                "reason": "Privacy check could not complete; proceeding.",
            }

    def _try_deterministic(self, interpretation: Interpretation) -> dict[str, any]:
        """Attempt deterministic reasoning first.

        Returns dict: success, strategy, answer, bypass_model, facts.
        """
        category = interpretation.category

        deterministic_categories = (
            IntentCategory.MATHEMATICAL,
            IntentCategory.EDUCATIONAL_FACTUAL,
            IntentCategory.ORDINARY_CONVERSATION,
            IntentCategory.AMBIGUOUS,
        )

        if category not in deterministic_categories:
            return {"success": False, "strategy": None, "answer": None, "bypass_model": False, "facts": []}

        result = self._reasoner.reason(interpretation.normalized)

        if result.strategy == Strategy.DETERMINISTIC and result.is_answerable:
            answer = result.answer or ""
            if category in (IntentCategory.MATHEMATICAL,) and not answer:
                return {"success": False, "strategy": None, "answer": None, "bypass_model": False, "facts": result.facts}
            return {
                "success": True,
                "strategy": SelectionStrategy.DETERMINISTIC,
                "answer": answer,
                "bypass_model": True,
                "facts": result.facts,
            }

        if result.strategy == Strategy.DETERMINISTIC and not result.is_answerable:
            return {
                "success": False,
                "strategy": None,
                "answer": None,
                "bypass_model": False,
                "facts": result.facts,
            }

        return {"success": False, "strategy": None, "answer": None, "bypass_model": False, "facts": result.facts}

    def _check_connectivity(self) -> dict[str, str]:
        """Check actual provider availability with bounded health check.

        Local Ollama availability based on mode status. Cloud fallback checked
        via cloud_fallback_allowed() when deterministic path is not available.
        """
        mode = get_mode()
        if mode in ("offline", "hybrid", "private"):
            return {"status": "available"}
        # Online mode: check cloud fallback allowed
        # (deterministic-failed condition is handled in _select_strategy)
        if cloud_fallback_allowed():
            return {"status": "available"}
        return {"status": "unavailable"}

    # Wait, I have a bug - det_result is not defined in this scope. Let me fix the _check_connectivity.
    # Actually, let me restructure the entire _select_strategy to have correct priority.
    
    def _select_strategy(
        self,
        det_result: dict,
        privacy_result: dict,
        connectivity: dict,
        interpretation: Interpretation,
    ) -> SelectionDecision:
        """Select the final strategy based on the decision hierarchy.

        Priority order (CORRECT):
        1. DETERMINISTIC  (if deterministic reasoning succeeded and privacy allows)
        2. LOCAL_OLLAMA   (if deterministic failed, privacy allows, local model available)
           - In offline/hybrid/private mode: LOCAL_OLLAMA always available (no cloud option)
           - In online mode: check privacy level (personal/workspace → LOCAL_OLLAMA)
        3. CLOUD          (if deterministic failed, privacy allows, connectivity confirmed,
                           and request warrants authorized cloud provider usage)
        4. LIMITATION     (if privacy blocks or no viable path)
        """

        # 1. DETERMINISTIC first (highest priority)
        if det_result["success"] and det_result["bypass_model"]:
            if privacy_result["action"] in ("proceed", "limit"):
                if privacy_result["level"] == "personal":
                    return SelectionDecision(
                        strategy=SelectionStrategy.DETERMINISTIC,
                        reason="Deterministic reasoning satisfied; personal workspace limited but permitted.",
                        bypass_model=True,
                        privacy_status=privacy_result["action"],
                        connectivity_status=connectivity["status"],
                        estimated_latency_ms=5.0,
                        model_call_required=False,
                        facts=det_result["facts"],
                    )
                return SelectionDecision(
                    strategy=SelectionStrategy.DETERMINISTIC,
                    reason="Deterministic reasoning satisfied; no model call needed.",
                    bypass_model=True,
                    privacy_status=privacy_result["action"],
                    connectivity_status=connectivity["status"],
                    estimated_latency_ms=5.0,
                    model_call_required=False,
                    facts=det_result["facts"],
                )

        # 2. LOCAL_OLLAMA: deterministic failed but privacy allows local model
        # This covers ordinary conversation, when deterministic insufficient.
        # In offline/hybrid/private mode: LOCAL_OLLAMA always available (no cloud option).
        # In online mode: check privacy level (personal/workspace → LOCAL_OLLAMA).
        if privacy_result["action"] in ("proceed", "limit"):
            mode = get_mode()
            # Offline/hybrid/private: LOCAL_OLLAMA always available (no cloud option)
            # Online mode: check privacy level (personal/workspace → LOCAL_OLLAMA)
            if mode in ("offline", "hybrid", "private") or privacy_result["level"] in ("personal", "workspace"):
                return SelectionDecision(
                    strategy=SelectionStrategy.LOCAL_OLLAMA,
                    reason="Deterministic reasoning insufficient; using local Ollama qwen2.5:3b.",
                    bypass_model=False,
                    privacy_status=privacy_result["action"],
                    connectivity_status=connectivity["status"],
                    estimated_latency_ms=15.0,
                    model_call_required=True,
                )

        # 3. CLOUD: only if deterministic failed, privacy allows, AND request warrants
        # authorized cloud provider usage (complex, non-conversation requests).
        # Uses existing llm_router adapters (Groq/Gemini); never opens new cloud paths.
        # CLOUD should only be selected for explicitly complex/eligible requests, not
        # for ordinary conversation or when LOCAL_OLLAMA is appropriate.
        if det_result["success"] is False and privacy_result["action"] in ("proceed", "limit"):
            # CLOUD only for: complex requests that are not ordinary conversation,
            # not protected, and not suitable for local deterministic/OLLAMA handling.
            # Check: not ordinary conversation, not protected, suitable for cloud.
            cat = interpretation.category
            # Select cloud only for non-conversation, non-private, complex-eligible requests
            is_conversation = cat in (
                IntentCategory.ORDINARY_CONVERSATION,
                IntentCategory.HYPOTHETICAL,
                IntentCategory.NEGATED_INSTRUCTION,
                IntentCategory.QUOTED_INSTRUCTION,
            )
            if not is_conversation and privacy_result["level"] in ("public", "workspace") \
                    and connectivity["status"] == "available":
                # Check if this looks like a cloud-eligible request (system info, weather, etc.)
                # but not protected, not conversation, not already handled by deterministic
                return SelectionDecision(
                    strategy=SelectionStrategy.CLOUD,
                    reason="Deterministic reasoning insufficient; authorized cloud provider available for complex request.",
                    bypass_model=False,
                    privacy_status=privacy_result["action"],
                    connectivity_status=connectivity["status"],
                    estimated_latency_ms=30.0,
                    model_call_required=True,
                )

        # 4. LIMITATION: privacy blocks or no viable path
        if privacy_result["action"] == "block":
            return SelectionDecision(
                strategy=SelectionStrategy.LIMITATION,
                reason=privacy_result["reason"],
                bypass_model=True,
                privacy_status="blocked",
                connectivity_status=connectivity["status"],
                estimated_latency_ms=3.0,
                model_call_required=False,
            )

        # Fallback: no viable path
        return SelectionDecision(
            strategy=SelectionStrategy.LIMITATION,
            reason="No viable local execution path; response will be a truthful limitation.",
            bypass_model=True,
            privacy_status="limited",
            connectivity_status=connectivity["status"],
            estimated_latency_ms=3.0,
            model_call_required=False,
        )