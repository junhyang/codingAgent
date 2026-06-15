"""Personal memory — stores user preferences and code style profiles.

Unlike episodic memory (which stores events), personal memory stores durable
user preferences: naming conventions, comment style, test preferences, IDE
habits, and explicit "remember" / "don't do X" directives.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from coding_agents.memory.base import BaseMemory, MemoryItem


@dataclass
class UserPreference:
    """A single user preference record.

    Attributes:
        key: Preference category (e.g. "naming_style", "comment_style").
        value: The preference value.
        source: How this preference was established ("explicit" or "inferred").
        confidence: 0.0-1.0 confidence in this inference (1.0 for explicit).
        created_at: When this preference was recorded.
        updated_at: When it was last modified.
    """

    key: str
    value: str
    source: str = "explicit"
    confidence: float = 1.0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class UserProfile:
    """Aggregated profile of a user's preferences and habits.

    Attributes:
        user_id: The user's identifier.
        preferences: List of user preferences.
        common_tasks: Frequently requested task types.
        preferred_brands_or_tools: Tools/frameworks the user prefers.
        pain_points: Things the user has complained about.
    """

    user_id: str
    preferences: list[UserPreference] = field(default_factory=list)
    common_tasks: list[str] = field(default_factory=list)
    preferred_brands_or_tools: list[str] = field(default_factory=list)
    pain_points: list[str] = field(default_factory=list)


class PersonalMemory(BaseMemory):
    """Stores and retrieves user preferences and code style profiles.

    Data is persisted to a JSON file. Writes only happen on explicit
    "remember" or "don't do X" directives from the user.
    """

    def __init__(self, storage_path: str | None = None) -> None:
        self._storage_path = storage_path or ".cognitive_memory/personal.json"
        self._profile: UserProfile | None = None
        self._items: dict[str, MemoryItem] = {}

    async def initialize(self) -> None:
        """Load the user profile from disk if it exists."""
        path = Path(self._storage_path)
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                prefs = [
                    UserPreference(**p) for p in data.get("preferences", [])
                ]
                self._profile = UserProfile(
                    user_id=data.get("user_id", "default"),
                    preferences=prefs,
                    common_tasks=data.get("common_tasks", []),
                    preferred_brands_or_tools=data.get("preferred_brands_or_tools", []),
                    pain_points=data.get("pain_points", []),
                )
            except Exception:
                pass

        if self._profile is None:
            self._profile = UserProfile(user_id="default")

    async def shutdown(self) -> None:
        """Persist the user profile to disk."""
        if self._profile is None:
            return
        path = Path(self._storage_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "user_id": self._profile.user_id,
            "preferences": [
                {
                    "key": p.key,
                    "value": p.value,
                    "source": p.source,
                    "confidence": p.confidence,
                    "updated_at": p.updated_at.isoformat(),
                }
                for p in self._profile.preferences
            ],
            "common_tasks": self._profile.common_tasks,
            "preferred_brands_or_tools": self._profile.preferred_brands_or_tools,
            "pain_points": self._profile.pain_points,
        }
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    async def store(self, item: MemoryItem) -> bool:
        """Store a user preference extracted from a MemoryItem."""
        self._items[item.id] = item

        if self._profile is None:
            self._profile = UserProfile(user_id="default")

        meta = item.metadata or {}

        # Parse preference directives
        pref_key = meta.get("preference_key")
        pref_value = meta.get("preference_value")
        if pref_key and pref_value:
            self._set_preference(pref_key, pref_value, source="explicit")

        # Track pain points
        if meta.get("is_pain_point"):
            self._profile.pain_points.append(item.content[:200])

        return True

    async def retrieve(
        self, query: str, top_k: int = 10
    ) -> list[tuple[MemoryItem, float]]:
        """Retrieve relevant preferences by keyword matching."""
        results: list[tuple[MemoryItem, float]] = []
        query_lower = query.lower()

        for item in self._items.values():
            content_lower = item.content.lower()
            meta = item.metadata or {}
            pref_key = str(meta.get("preference_key", "")).lower()

            score = 0.0
            for qword in query_lower.split():
                if qword in content_lower:
                    score += 0.3
                if qword in pref_key:
                    score += 0.5

            if score > 0:
                results.append((item, min(score, 1.0)))

        results.sort(key=lambda x: -x[1])
        return results[:top_k]

    async def delete(self, item_id: str) -> bool:
        """Remove a preference item."""
        return self._items.pop(item_id, None) is not None

    def _set_preference(
        self, key: str, value: str, source: str = "explicit"
    ) -> None:
        """Set or update a user preference."""
        if self._profile is None:
            return
        now = datetime.now(timezone.utc)
        for pref in self._profile.preferences:
            if pref.key == key:
                pref.value = value
                pref.source = source
                pref.confidence = 1.0
                pref.updated_at = now
                return
        self._profile.preferences.append(
            UserPreference(key=key, value=value, source=source, confidence=1.0)
        )

    def format_for_prompt(self) -> str:
        """Format user preferences as a natural language summary for system prompts.

        Returns:
            A string suitable for injection into the system prompt.
        """
        if self._profile is None or not self._profile.preferences:
            return ""

        lines = ["## User Preferences"]
        for pref in self._profile.preferences:
            lines.append(f"- {pref.key}: {pref.value}")

        if self._profile.pain_points:
            lines.append("\n## Known Pain Points")
            for pp in self._profile.pain_points[-5:]:
                lines.append(f"- {pp[:100]}")

        if self._profile.common_tasks:
            lines.append("\n## Common Tasks")
            for task in self._profile.common_tasks[-5:]:
                lines.append(f"- {task}")

        return "\n".join(lines)


__all__ = ["PersonalMemory", "UserPreference", "UserProfile"]
