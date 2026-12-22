"""رجیستری درون‌حافظه‌ای منابع؛ persistence در فازهای بعدی."""

from __future__ import annotations

from .models import SourceDefinition


class SourceRegistry:
    def __init__(self, sources: list[SourceDefinition] | None = None) -> None:
        self._sources: dict[str, SourceDefinition] = {}
        for source in sources or []:
            self.register(source)

    def register(self, source: SourceDefinition) -> None:
        if source.source_id in self._sources:
            raise ValueError(f"منبع تکراری: {source.source_id}")
        self._sources[source.source_id] = source

    def get(self, source_id: str) -> SourceDefinition:
        try:
            return self._sources[source_id]
        except KeyError as exc:
            raise KeyError(f"منبع ثبت نشده است: {source_id}") from exc

    def is_usable(self, source_id: str) -> bool:
        source = self.get(source_id)
        return source.enabled and source.reviewed_at is not None

    def all(self) -> tuple[SourceDefinition, ...]:
        return tuple(self._sources[key] for key in sorted(self._sources))
