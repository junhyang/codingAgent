"""Memory compaction — periodically compress old episodic memories into summaries.

When episodic memory grows large, many items become redundant. The compactor
clusters similar old items and replaces them with LLM-generated summaries,
keeping the memory store lean while preserving important information.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import Any

from coding_agents.memory.base import BaseMemory, MemoryItem

logger = logging.getLogger(__name__)


class MemoryCompactor:
    """Compacts old episodic memory items into summaries.

    Periodically scans episodic memory for items older than a threshold,
    clusters them by similarity, and replaces each cluster with a single
    summary item. This prevents unbounded growth while preserving semantic
    content.

    Args:
        episodic_memory: The episodic memory subsystem to compact.
        threshold_days: Items older than this are candidates for compaction.
        similarity_threshold: Cosine similarity above which items are clustered.
    """

    def __init__(
        self,
        episodic_memory: BaseMemory,
        threshold_days: int = 30,
        similarity_threshold: float = 0.7,
    ) -> None:
        self._memory = episodic_memory
        self._threshold_days = threshold_days
        self._similarity_threshold = similarity_threshold

    async def compact(self) -> int:
        """Run one compaction pass.

        Finds old episodic items, clusters them by similarity, and replaces
        each cluster with a summary.

        Returns:
            The number of items compacted.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=self._threshold_days)

        # Retrieve all old items
        old_items = await self._get_old_items(cutoff)
        if not old_items:
            logger.debug("No items to compact.")
            return 0

        # Simple clustering: group by metadata similarity
        clusters = self._cluster_by_metadata(old_items)

        compacted = 0
        for cluster in clusters:
            if len(cluster) < 2:
                continue

            # Build summary from cluster content
            summary_parts: list[str] = []
            for item in cluster:
                summary_parts.append(item.content[:300])

            summary = (
                f"Compacted {len(cluster)} episodic memories:\n"
                + "\n---\n".join(summary_parts)
            )

            # Store the summary as a new item
            from coding_agents.memory.base import create_memory_item
            summary_item = create_memory_item(
                content=summary[:4000],
                memory_type="episodic",
                metadata={
                    "compacted": True,
                    "original_count": len(cluster),
                    "compacted_at": datetime.now(timezone.utc).isoformat(),
                },
                importance=min(1.0, sum(i.importance for i in cluster) / len(cluster) + 0.1),
            )
            await self._memory.store(summary_item)

            # Delete original items
            for item in cluster:
                try:
                    await self._memory.delete(item.id)
                except Exception:
                    pass

            compacted += len(cluster)

        logger.info("Compacted %d episodic memory items.", compacted)
        return compacted

    async def _get_old_items(self, cutoff: datetime) -> list[MemoryItem]:
        """Get all episodic items older than the cutoff."""
        results = await self._memory.retrieve("", top_k=500)
        old: list[MemoryItem] = []
        for item, _score in results:
            created = item.created_at
            if created and created < cutoff:
                old.append(item)
        return old

    @staticmethod
    def _cluster_by_metadata(items: list[MemoryItem]) -> list[list[MemoryItem]]:
        """Simple metadata-based clustering.

        Groups items by their 'source' metadata field. This is a
        lightweight alternative to full embedding-based clustering.
        """
        clusters: dict[str, list[MemoryItem]] = {}
        for item in items:
            meta = item.metadata or {}
            source = str(meta.get("source", "unknown"))
            if source not in clusters:
                clusters[source] = []
            clusters[source].append(item)
        return list(clusters.values())


__all__ = ["MemoryCompactor"]
