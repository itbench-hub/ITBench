"""Ansible filter that changes a string without changing its length, for fault injections."""

import random

from ansible.errors import AnsibleFilterError


def swap_adjacent_characters(value: object, seed: object) -> str:
    """Swap two neighbouring, different characters of a string.

    The position is chosen with a random generator seeded from the seed and the original string, so the same seed and
    string always give the same result and a different seed can give a different one. A leading ``/`` is never swapped,
    and a ``-`` or ``.`` is never moved to the start or the end, where a Kubernetes name would be rejected.
    Raises ``AnsibleFilterError`` when no swap can change the string, so a fault never keeps the original value.
    """
    text = str(value)
    first = 1 if text.startswith("/") else 0
    last = len(text) - 1
    positions = [
        index
        for index in range(first, last)
        if text[index] != text[index + 1]
        and not (index == 0 and text[1] in "-.")
        and not (index + 1 == last and text[index] in "-.")
    ]
    if not positions:
        message = f"Cannot change {text!r} by swapping two neighbouring characters: no two of them differ"
        raise AnsibleFilterError(message)

    index = random.Random(f"{seed}\0{text}").choice(positions)
    return f"{text[:index]}{text[index + 1]}{text[index]}{text[index + 2 :]}"


class FilterModule:
    """Register the filters of the faults role."""

    def filters(self) -> dict[str, object]:
        return {"swap_adjacent_characters": swap_adjacent_characters}
