"""Pluggable PAN registry adapters for demo and future authorized services."""

from typing import Protocol

from app.mock_registry import find_gst_record, find_pan_record


class PanVerificationAdapter(Protocol):
    """Contract shared by local fixtures and future registry integrations."""

    source: str

    def lookup_pan(self, pan_number: str) -> dict[str, str] | None:
        """Return a verified record for this PAN, or None when not found."""


class SyntheticSQLitePanAdapter:
    """Demo-only adapter backed by fictional local SQLite records."""

    source = "local_synthetic_sqlite"

    def lookup_pan(self, pan_number: str) -> dict[str, str] | None:
        return find_pan_record(pan_number)


class GstVerificationAdapter(Protocol):
    """Contract for synthetic GST fixtures or a future authorized provider."""

    source: str

    def lookup_gstin(self, gstin: str) -> dict[str, str] | None:
        """Return the GST registration record, or None when not found."""


class SyntheticSQLiteGstAdapter:
    """Demo-only GST adapter backed by fictional local SQLite records."""

    source = "local_synthetic_sqlite"

    def lookup_gstin(self, gstin: str) -> dict[str, str] | None:
        return find_gst_record(gstin)


# Replace this adapter only after an external verification service is approved
# and its authentication, privacy, and response handling are implemented.
pan_verification_adapter: PanVerificationAdapter = SyntheticSQLitePanAdapter()
gst_verification_adapter: GstVerificationAdapter = SyntheticSQLiteGstAdapter()
