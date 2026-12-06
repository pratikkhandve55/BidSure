"""Contract for operator-supplied adapters to documented, authorized registry APIs."""

import importlib
import os
from dataclasses import dataclass
from typing import Literal, Protocol
from urllib.parse import urlparse
import httpx


@dataclass(frozen=True)
class RegistryReply:
    disposition: Literal["confirmed", "mismatch", "unavailable"]
    source: str
    reference: str
    explanation: str


class Provider(Protocol):
    categories: set[str]

    def verify(self, category: str, identifier: str) -> RegistryReply: ...


def authorized_get(url, *, headers=None, params=None, transport=None):
    """Read a provider's documented endpoint, with bounded retry for transient failures."""
    if urlparse(url).scheme != "https":
        raise ValueError("Registry transports require HTTPS")
    with httpx.Client(
        timeout=httpx.Timeout(4, connect=2), follow_redirects=False, transport=transport
    ) as client:
        for attempt in range(2):
            try:
                response = client.get(url, headers=headers, params=params)
                if response.status_code in (502, 503, 504) and attempt == 0:
                    continue
                response.raise_for_status()
                return response.json()
            except (httpx.ConnectError, httpx.TimeoutException):
                if attempt:
                    raise


def load_provider(mode):
    name = os.getenv("BIDSURE_REGISTRY_ADAPTER")
    if not name or mode != "live":
        return None
    module, cls = name.split(":", 1)
    provider = getattr(importlib.import_module(module), cls)()
    if not callable(getattr(provider, "verify", None)) or not isinstance(
        provider.categories, (set, frozenset)
    ):
        raise RuntimeError(
            "Registry adapter must declare categories and implement verify"
        )
    return provider
