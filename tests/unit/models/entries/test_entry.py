"""Tests for the shared base of the library entries that are identified by a slug of their name."""

import pytest

from pydantic import Field

from itbench.models.entries.entry import ITBenchLibraryNamedEntry


class _Entry(ITBenchLibraryNamedEntry):
    name: str = Field(description="Name of the entry.")


@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("Crash Pods", "crash-pods"),
        ("  Mixed_Case  name ", "mixed-case-name"),
        ("OpenTelemetry Demo Application", "opentelemetry-demo-application"),
        ("Odd: (chars)!", "odd-chars"),
        ("-edge-", "edge"),
    ],
)
def test_slugify(text: str, slug: str) -> None:
    assert ITBenchLibraryNamedEntry.slugify(text) == slug


def test_id_is_the_slug_of_the_name_and_is_serialized() -> None:
    entry = _Entry(name="Crash Pods")

    assert entry.id == "crash-pods"
    assert entry.model_dump() == {"name": "Crash Pods", "id": "crash-pods"}


def test_name_is_not_a_field_of_the_base() -> None:
    assert "name" not in ITBenchLibraryNamedEntry.model_fields
