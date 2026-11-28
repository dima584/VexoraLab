"""Unit tests for vexora.data.errors — typed data-layer exception hierarchy."""

from __future__ import annotations

import unittest

from vexora.data.errors import (
    CatalogError,
    ManifestError,
    StorageError,
    SymbolError,
    TimestampError,
    ValidationError,
    VexoraDataError,
)


class TestErrorHierarchy(unittest.TestCase):
    """Verify all data-layer exceptions inherit from VexoraDataError."""

    def test_all_errors_inherit_from_base(self) -> None:
        for exc_cls in (
            ValidationError,
            StorageError,
            ManifestError,
            CatalogError,
            SymbolError,
            TimestampError,
        ):
            self.assertTrue(issubclass(exc_cls, VexoraDataError))

    def test_base_is_exception(self) -> None:
        self.assertTrue(issubclass(VexoraDataError, Exception))

    def test_error_can_be_raised_and_caught(self) -> None:
        with self.assertRaises(VexoraDataError):
            raise ValidationError("boom")

    def test_validation_error_is_catchable_as_base(self) -> None:
        with self.assertRaises(VexoraDataError):
            raise StorageError("storage failed")

    def test_each_error_has_distinct_type(self) -> None:
        types = {
            ValidationError,
            StorageError,
            ManifestError,
            CatalogError,
            SymbolError,
            TimestampError,
        }
        self.assertEqual(len(types), 6, "All error types must be distinct")


if __name__ == "__main__":
    unittest.main()
