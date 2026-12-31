"""Ansible filter that moves a port number by a few, for fault injections."""

import random

from ansible.errors import AnsibleFilterError

HIGHEST_PORT = 65535
LARGEST_SHIFT = 10


def shift_port(value: object, seed: object) -> int:
    """Move a port number up by 1 to 10, or down by 1 to 10 when going up would pass the highest port.

    The amount is chosen with a random generator seeded from the seed and the port, so the same seed and port always
    give the same result. The result is always between 1 and 65535 and differs from the original.
    Raises ``AnsibleFilterError`` when the value is not a port number.
    """
    try:
        port = int(str(value))
    except ValueError:
        port = 0
    if not 1 <= port <= HIGHEST_PORT:
        message = f"Cannot shift {value!r}: it is not a port number between 1 and {HIGHEST_PORT}"
        raise AnsibleFilterError(message)

    shift = random.Random(f"{seed}\0{port}").randint(1, LARGEST_SHIFT)
    return port + shift if port + shift <= HIGHEST_PORT else port - shift


class FilterModule:
    """Register the port filters of the faults role."""

    def filters(self) -> dict[str, object]:
        return {"shift_port": shift_port}
