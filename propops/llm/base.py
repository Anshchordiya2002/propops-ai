"""The seam.

Everything that can produce a triage implements this one method. The rest of the
system cannot tell a language model from a regex, which is the point: the model is a
replaceable component, not the architecture.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from propops.schemas import EnquiryIn, ProviderResult


class Provider(ABC):
    name: str = "provider"

    @abstractmethod
    def triage(self, enquiry: EnquiryIn) -> ProviderResult:
        """Return a structured verdict, or raise. Never return a half-filled Triage."""
