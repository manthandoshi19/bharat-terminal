from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def provenance_is_simulated(*record_groups: Iterable[Any]) -> bool:
    """Return whether any record used in a response is simulated.

    ``True`` means at least one record is simulated, or provenance cannot be
    classified (including empty/unknown datasets). ``False`` is returned only
    when at least one record was supplied and every supplied record is
    explicitly classified as non-simulated.
    """
    saw_record = False
    for group in record_groups:
        for item in group:
            saw_record = True
            if isinstance(item, bool):
                if item:
                    return True
                continue
            flag = getattr(item, "is_simulated", None)
            if not isinstance(flag, bool):
                # Missing/non-boolean provenance is unclassifiable: stay
                # conservative and treat it as simulated.
                return True
            if flag:
                return True
    return not saw_record
