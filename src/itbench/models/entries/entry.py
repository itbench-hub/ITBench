"""Shared base of the library entries that are identified by a slug of their name."""

import re

from typing import TYPE_CHECKING

from pydantic import BaseModel, computed_field


class ITBenchLibraryNamedEntry(BaseModel):
    """A library entry whose ``id`` is the slug of its ``name``."""

    if TYPE_CHECKING:
        name: str

    @staticmethod
    def slugify(text: str) -> str:
        """Lower-case *text* and turn it into a hyphen separated slug."""
        text = text.lower().strip()
        text = re.sub(r"[^\w\s-]", "", text)
        text = re.sub(r"[\s_]+", "-", text)
        return text.strip("-")

    @computed_field
    @property
    def id(self) -> str:
        """Unique slug identifier derived from the name."""
        return self.slugify(self.name)
