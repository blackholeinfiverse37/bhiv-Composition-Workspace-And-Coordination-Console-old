"""In-process operational metrics and lifecycle telemetry ring buffer."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from threading import Lock
from typing import Any

from app.composer.security import redact_secrets


class ComposerMetrics:
    """Thread-safe metrics and bounded lifecycle event recorder (no secrets)."""

    def __init__(self, max_events: int = 100) -> None:
        self._lock = Lock()
        self.compositions_total = 0
        self.compositions_valid = 0
        self.compositions_invalid = 0
        self.revisions_saved = 0
        self.reproductions_total = 0
        self.reproductions_matched = 0
        self.handoffs_attempted = 0
        self.handoffs_blocked = 0
        self.handoffs_live_accepted = 0
        self.registry_syncs_total = 0
        self.registry_sync_errors = 0
        self._total_compose_ms = 0.0
        self.last_correlation_id: str | None = None
        self._events: deque[dict[str, Any]] = deque(maxlen=max_events)

    def _push_event(
        self,
        event_type: str,
        status: str,
        correlation_id: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.last_correlation_id = correlation_id
        self._events.appendleft(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type,
                "status": status,
                "correlation_id": correlation_id,
                "details": redact_secrets(details or {}),
            }
        )

    def record_composition(
        self,
        *,
        is_valid: bool,
        duration_ms: float,
        correlation_id: str,
        composition_id: str,
        saved: bool,
    ) -> None:
        with self._lock:
            self.compositions_total += 1
            if is_valid:
                self.compositions_valid += 1
            else:
                self.compositions_invalid += 1
            if saved:
                self.revisions_saved += 1
            self._total_compose_ms += duration_ms
            self._push_event(
                "composition.validated",
                "valid" if is_valid else "invalid",
                correlation_id,
                {
                    "composition_id": composition_id,
                    "duration_ms": round(duration_ms, 2),
                    "saved": saved,
                },
            )

    def record_reproduction(
        self, *, matched: bool, correlation_id: str, composition_id: str
    ) -> None:
        with self._lock:
            self.reproductions_total += 1
            if matched:
                self.reproductions_matched += 1
            self._push_event(
                "composition.reproduced",
                "matched" if matched else "mismatch",
                correlation_id,
                {"composition_id": composition_id},
            )

    def record_handoff(
        self, *, status: str, correlation_id: str, composition_id: str
    ) -> None:
        with self._lock:
            self.handoffs_attempted += 1
            if status == "live":
                self.handoffs_live_accepted += 1
            else:
                self.handoffs_blocked += 1
            self._push_event(
                "handoff.attempted",
                status,
                correlation_id,
                {"composition_id": composition_id},
            )

    def record_registry_sync(self, *, ok: bool, correlation_id: str) -> None:
        with self._lock:
            self.registry_syncs_total += 1
            if not ok:
                self.registry_sync_errors += 1
            self._push_event(
                "registry.sync",
                "ok" if ok else "error",
                correlation_id,
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            avg_ms = (
                round(self._total_compose_ms / self.compositions_total, 2)
                if self.compositions_total
                else 0.0
            )
            return {
                "compositions_total": self.compositions_total,
                "compositions_valid": self.compositions_valid,
                "compositions_invalid": self.compositions_invalid,
                "revisions_saved": self.revisions_saved,
                "reproductions_total": self.reproductions_total,
                "reproductions_matched": self.reproductions_matched,
                "handoffs_attempted": self.handoffs_attempted,
                "handoffs_blocked": self.handoffs_blocked,
                "handoffs_live_accepted": self.handoffs_live_accepted,
                "registry_syncs_total": self.registry_syncs_total,
                "registry_sync_errors": self.registry_sync_errors,
                "avg_compose_latency_ms": avg_ms,
                "last_correlation_id": self.last_correlation_id,
                "recent_events": list(self._events),
            }


metrics_store = ComposerMetrics()
