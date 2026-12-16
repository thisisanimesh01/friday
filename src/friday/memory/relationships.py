"""Phase 3.4 — Lightweight relationship & context-continuity layer.

Adds *explicit-only* entity and relationship tracking on top of the existing
structured records (``friday.memory.records``) and the same SQLite database
(``friday.memory.local``). It does **not** invent facts or relationships: an
entity/link is created only from an explicit user statement (name, project,
preference, goal, ongoing activity) or an explicit alias. Weak signals never
create sensitive attributes or cross-entity associations.

Design constraints honoured: local & offline, no new models / downloads / paid
services / graph database / dependencies, no LLM call. Entities and links carry a
stable ``eid`` / ``link_id``, ``provenance`` and ``confidence`` and link back to
the originating record ``uid`` so correction/supersession/deletion cascade and
permanent forget removes associated links (no indirect retrieval).

Cross-session continuity: an entity id is derived deterministically from its
(type, canonical name), so the same person/project/preference stated in a later
session resolves to the same entity. Multilingual aliases are normalized via
``friday.memory.normalize`` (English / Hindi / Hinglish label tokens).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Optional

from friday.logger import get_logger
from friday.memory import local, records
from friday.memory.normalize import canonical_fact_key

logger = get_logger("MemoryRelationships")


class EntityType:
    PERSON = "person"
    PROJECT = "project"
    PREFERENCE = "preference"
    GOAL = "goal"
    ACTIVITY = "activity"


class Relation:
    HAS = "has"            # person -> preference/goal/activity
    WORKS_ON = "works_on"  # person -> project
    RELATED = "related"    # project <-> project (explicit only)
    ALIAS = "alias"        # entity -> alias entity


# ── Conservative, explicit-only extraction patterns ───────────────────────────
_NAME_EN = re.compile(
    r"(?i)^(?:my\s+name\s+is(?:\s+now)?|my\s+new\s+name\s+is|call\s+me)\s+(?P<v>.+?)[.?!]*$"
)
_NAME_HI = re.compile(r"^\s*(?:मेरा\s+नाम\s+है|मुझे\s+\S+\s+कहो)\s*(?P<v>.+?)[.?!]*$")
_NAME_ROMAN = re.compile(
    r"(?i)^(?:mera\s+naam|mujhe\s+\S+\s+kaho)\s+(?P<v>.+?)\s+hai[.?!]*$"
)
_PROJECT_EN = re.compile(
    r"(?i)^(?:my\s+project\s+is(?:\s+now)?(?:\s+called|\s+named)?|i\s+am\s+building|"
    r"i'm\s+building|working\s+on\s+my\s+project)\s+(?P<v>.+?)[.?!]*$"
)
_PROJECT_EN2 = re.compile(r"(?i)^(?:project|the\s+project)\s+(?P<v>.+?)[.?!]*$")
_PREF_EN = re.compile(
    r"(?i)^my\s+favorite\s+(?P<label>[a-zA-Z0-9_\- ]{1,40}?)\s+is\s+(?P<v>.+?)[.?!]*$"
)
_PREF_HI = re.compile(
    r"^\s*मेरा\s+पसंदीदा\s+(?P<label>[\u0900-\u097F]+)\s+(?P<v>.+?)\s+है[.?!]*$"
)
_PREF_ROMAN = re.compile(
    r"(?i)^mera\s+pasandida\s+(?P<label>[a-zA-Z0-9_\- ]{1,40}?)\s+(?P<v>.+?)\s+hai[.?!]*$"
)
_GOAL_EN = re.compile(
    r"(?i)^(?:my\s+goal\s+is|i\s+want\s+to|i\s+plan\s+to|i\s+hope\s+to)\s+(?P<v>.+?)[.?!]*$"
)
_ACTIVITY_EN = re.compile(
    r"(?i)^i\s+(?:work\s+at|work\s+for|study\s+at)\s+(?P<v>.+?)[.?!]*$"
)
_ALIAS_RE = re.compile(
    r"(?i)^(?P<name>.+?)\s*(?:\(|,)?\s*(?:also\s+known\s+as|aka|a\.k\.a\.|called)\s+(?P<alias>.+?)\)?[.?!]*$"
)
# Explicit "X is my <relation> Y" (friend/colleague/partner/brother/sister/...).
_REL_EN = re.compile(
    r"(?i)^(?P<subj>[A-Z][\w'-]+)\s+is\s+my\s+(?P<rel>friend|colleague|partner|"
    r"brother|sister|mother|father|parent|mentor|manager|teammate|classmate)\s+"
    r"(?P<obj>[A-Z][\w'-]+)[.?!]*$"
)

_PRONOUN_RE = re.compile(
    r"(?i)\b(it|that|this|they|them|he|she|his|her|their|there)\b|"
    r"(वह|यह|वे|उनका|उसका)"
)


@dataclass
class Entity:
    eid: str
    entity_type: str
    canonical_name: str
    aliases: list[str]
    record_uid: Optional[str]
    confidence: float
    provenance: str
    status: str


@dataclass
class Resolution:
    eid: Optional[str]
    kind: str            # "explicit" | "pronoun" | "ambiguous" | "none"
    candidates: list[str]

    @property
    def ok(self) -> bool:
        return self.eid is not None


def _eid(entity_type: str, canonical: str) -> str:
    # Preserve legacy database identifiers used for lookups, not authentication.
    h = hashlib.sha1(f"{entity_type}|{canonical}".encode("utf-8"), usedforsecurity=False).hexdigest()
    return "ent_" + h[:16]


def _norm_name(value: str) -> str:
    return " ".join((value or "").casefold().split())


def _clean_value(value: str) -> str:
    return (value or "").strip().strip("\"'").strip()


def _to_entity(row: dict) -> Entity:
    try:
        aliases = json.loads(row.get("aliases") or "[]")
    except Exception:
        aliases = []
    return Entity(
        eid=row["eid"],
        entity_type=row["entity_type"],
        canonical_name=row["canonical_name"],
        aliases=aliases or [],
        record_uid=row.get("record_uid"),
        confidence=float(row.get("confidence") or 0.0),
        provenance=row.get("provenance") or records.Provenance.INFERRED,
        status=row.get("status") or records.Status.ACTIVE,
    )


# ── Extraction ────────────────────────────────────────────────────────────────
def extract_entities(text: str) -> list[tuple[str, str, list[str]]]:
    """Return ``(entity_type, canonical_name, aliases)`` explicitly stated in *text*.

    Conservative: only explicit assertions/aliases. Never infers sensitive
    attributes. Values are preserved by the caller (only labels/names are used).
    """
    out: list[tuple[str, str, list[str]]] = []
    raw = (text or "").strip()
    if not raw:
        return out

    m = _NAME_EN.match(raw) or _NAME_HI.match(raw) or _NAME_ROMAN.match(raw)
    if m:
        name = _clean_value(m.group("v"))
        if name and len(name) <= 60:
            out.append((EntityType.PERSON, _norm_name(name), []))

    m = _PROJECT_EN.match(raw) or _PROJECT_EN2.match(raw)
    if m:
        name = _clean_value(m.group("v"))
        if name and len(name) <= 80:
            out.append((EntityType.PROJECT, _norm_name(name), []))

    m = _PREF_EN.match(raw) or _PREF_HI.match(raw) or _PREF_ROMAN.match(raw)
    if m:
        label = canonical_fact_key(m.group("label"))
        if label:
            out.append((EntityType.PREFERENCE, label, []))

    m = _GOAL_EN.match(raw)
    if m:
        goal = _clean_value(m.group("v"))
        if goal and len(goal) <= 120:
            out.append((EntityType.GOAL, _norm_name(goal), []))

    m = _ACTIVITY_EN.match(raw)
    if m:
        act = _clean_value(m.group("v"))
        if act and len(act) <= 80:
            out.append((EntityType.ACTIVITY, _norm_name(act), []))

    return out


def extract_alias(text: str) -> Optional[tuple[str, str]]:
    """Return ``(canonical_name, alias)`` for an explicit alias statement."""
    m = _ALIAS_RE.match((text or "").strip())
    if not m:
        return None
    name = _norm_name(_clean_value(m.group("name")))
    alias = _norm_name(_clean_value(m.group("alias")))
    if name and alias and name != alias and len(name) <= 60 and len(alias) <= 60:
        return name, alias
    return None


def extract_relation(text: str) -> Optional[tuple[str, str, str]]:
    """Return ``(subject, relation, object)`` for an explicit "X is my <rel> Y"."""
    m = _REL_EN.match((text or "").strip())
    if not m:
        return None
    return (
        _norm_name(_clean_value(m.group("subj"))),
        _norm_name(_clean_value(m.group("rel"))),
        _norm_name(_clean_value(m.group("obj"))),
    )


# ── Persistence ───────────────────────────────────────────────────────────────
def _enabled() -> bool:
    try:
        from friday.memory.memory_manager import is_memory_enabled

        if not is_memory_enabled():
            return False
    except Exception:
        return False
    try:
        if not records.healthy():
            return False
    except Exception:
        return False
    return True


def record_from_text(text: str, record_uid: Optional[str]) -> list[str]:
    """Extract and persist entities/links for one stored turn (explicit only).

    Returns the list of affected entity ids. Best-effort and model-free; never
    raises. Bumps the records epoch so retrieval caches are invalidated.
    """
    if not _enabled() or not record_uid:
        return []
    try:
        from friday.memory.intelligence import contains_sensitive_info

        if contains_sensitive_info(text or ""):
            return []
    except Exception:
        return []

    affected: list[str] = []
    created: dict[str, str] = {}
    try:
        for etype, canonical, aliases in extract_entities(text):
            if not canonical:
                continue
            eid = _eid(etype, canonical)
            local.create_entity(
                eid, etype, canonical, json.dumps(aliases), record_uid,
                records._CONFIDENCE[records.Kind.EXPLICIT],
                records.Provenance.USER_STATEMENT,
            )
            created[eid] = etype
            affected.append(eid)

        # Alias statement: attach alias to an existing/created person entity.
        al = extract_alias(text)
        if al:
            name, alias = al
            eid = _eid(EntityType.PERSON, name)
            local.create_entity(
                eid, EntityType.PERSON, name, json.dumps([alias]), record_uid,
                records._CONFIDENCE[records.Kind.EXPLICIT],
                records.Provenance.USER_STATEMENT,
            )
            created.setdefault(eid, EntityType.PERSON)
            affected.append(eid)

        # Explicit relation: link two person entities (no new facts invented).
        rel = extract_relation(text)
        if rel:
            subj, rtype, obj = rel
            seid = _eid(EntityType.PERSON, subj)
            oeid = _eid(EntityType.PERSON, obj)
            local.create_entity(seid, EntityType.PERSON, subj, "[]", record_uid,
                                records._CONFIDENCE[records.Kind.EXPLICIT], records.Provenance.USER_STATEMENT)
            local.create_entity(oeid, EntityType.PERSON, obj, "[]", record_uid,
                                records._CONFIDENCE[records.Kind.EXPLICIT], records.Provenance.USER_STATEMENT)
            local.create_link("lnk_" + hashlib.sha1(f"{seid}|{rtype}|{oeid}".encode(), usedforsecurity=False).hexdigest()[:16],
                              seid, oeid, rtype, records._CONFIDENCE[records.Kind.EXPLICIT],
                              records.Provenance.USER_STATEMENT, record_uid)
            affected.extend([seid, oeid])

        # Link the self person to preferences/goals/activities/projects. The self
        # person is one stated in this turn, or the unique existing person entity
        # (never guessed when multiple people exist).
        self_eids = [e for e, t in created.items() if t == EntityType.PERSON]
        if not self_eids:
            existing_persons = [e.eid for e in _active_entities() if e.entity_type == EntityType.PERSON]
            if len(existing_persons) == 1:
                self_eids = existing_persons
        for eid, etype in created.items():
            if etype == EntityType.PERSON:
                continue
            relation = Relation.WORKS_ON if etype == EntityType.PROJECT else Relation.HAS
            for seid in self_eids:
                local.create_link(
                    "lnk_" + hashlib.sha1(f"{seid}|{relation}|{eid}".encode(), usedforsecurity=False).hexdigest()[:16],
                    seid, eid, relation, records._CONFIDENCE[records.Kind.EXPLICIT],
                    records.Provenance.USER_STATEMENT, record_uid,
                )
    except Exception as e:  # pragma: no cover - defensive
        logger.debug(f"Relationship extraction skipped: {e}")
        return affected

    if affected:
        records.bump()
    return affected


# ── Resolution (conservative; abstain on ambiguity) ───────────────────────────
def _active_entities() -> list[Entity]:
    return [_to_entity(r) for r in local.list_entities(status=records.Status.ACTIVE)]


def resolve_query_entity(query: str, recent_context: str = "") -> Resolution:
    """Resolve the entity a query refers to, or abstain.

    Explicit name/alias match -> that entity. A pronoun with exactly one entity
    mentioned in ``recent_context`` -> that entity. Multiple candidates -> abstain
    (``kind="ambiguous"``). No candidate -> ``kind="none"``.
    """
    q = (query or "").casefold()
    if not _enabled():
        return Resolution(None, "none", [])
    entities = _active_entities()
    if not entities:
        return Resolution(None, "none", [])

    explicit: list[str] = []
    for ent in entities:
        names = [ent.canonical_name, *ent.aliases]
        for name in names:
            if name and len(name) >= 3 and re.search(rf"\b{re.escape(name)}\b", q):
                explicit.append(ent.eid)
                break
    explicit = list(dict.fromkeys(explicit))
    if len(explicit) == 1:
        return Resolution(explicit[0], "explicit", explicit)
    if len(explicit) > 1:
        return Resolution(None, "ambiguous", explicit)

    # Conservative type-keyword resolution: a unique entity of the referenced type
    # (goal / activity). Never guesses when more than one candidate exists.
    type_matches: list[str] = []
    if re.search(r"\bgoal\b", q):
        type_matches = [e.eid for e in entities if e.entity_type == EntityType.GOAL]
    elif re.search(r"\bwork\b", q):
        type_matches = [e.eid for e in entities if e.entity_type == EntityType.ACTIVITY]
    type_matches = list(dict.fromkeys(type_matches))
    if len(type_matches) == 1:
        return Resolution(type_matches[0], "explicit", type_matches)
    if len(type_matches) > 1:
        return Resolution(None, "ambiguous", type_matches)

    # Pronoun / contextual reference: use recent context, require a unique match.
    if _PRONOUN_RE.search(query or "") and recent_context:
        rc = recent_context.casefold()
        ctx_hits = []
        for ent in entities:
            for name in [ent.canonical_name, *ent.aliases]:
                if name and len(name) >= 3 and re.search(rf"\b{re.escape(name)}\b", rc):
                    ctx_hits.append(ent.eid)
                    break
        ctx_hits = list(dict.fromkeys(ctx_hits))
        if len(ctx_hits) == 1:
            return Resolution(ctx_hits[0], "pronoun", ctx_hits)
        if len(ctx_hits) > 1:
            return Resolution(None, "ambiguous", ctx_hits)
    return Resolution(None, "none", [])


def related_record_uids(eid: str, max_hops: int = 1) -> set[str]:
    """Return record uids of entities reachable from *eid* within ``max_hops``.

    Only active entities/links are traversed. Used to associate related memories
    without ever merging distinct entities.
    """
    if not eid:
        return set()
    if not _enabled():
        return set()
    entities = {e.eid: e for e in _active_entities()}
    links = local.list_links(status=records.Status.ACTIVE)
    frontier = {eid}
    seen: set[str] = set()
    uids: set[str] = set()
    for _ in range(max(1, max_hops)):
        nxt: set[str] = set()
        for link in links:
            s, o = link.get("subject_eid"), link.get("object_eid")
            if s in frontier and o:
                nxt.add(o)
            if o in frontier and s:
                nxt.add(s)
        nxt -= seen
        seen |= frontier
        frontier = nxt
        if not frontier:
            break
    for e in {eid, *seen}:
        ent = entities.get(e)
        if ent and ent.record_uid:
            uids.add(ent.record_uid)
    return uids


def entity_for_record(record_uid: str) -> Optional[Entity]:
    for ent in _active_entities():
        if ent.record_uid == record_uid:
            return ent
    return None


def stats() -> dict:
    return {
        "entities": len(local.list_entities(status=records.Status.ACTIVE)),
        "links": len(local.list_links(status=records.Status.ACTIVE)),
        "epoch": records.epoch(),
    }
