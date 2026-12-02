from pathlib import Path
import unittest

from vexora.data.funding.manifest import (
    _manifest_path,
    _manifests_root,
    _repo_root,
)


class TestFundingManifestPaths(unittest.TestCase):
    def test_repo_root_points_to_repository_root(self) -> None:
        expected_root = Path(__file__).resolve().parents[4]

        self.assertEqual(_repo_root(), expected_root)

    def test_manifests_root_is_inside_repository_data(self) -> None:
        expected_root = Path(__file__).resolve().parents[4]

        self.assertEqual(
            _manifests_root(),
            expected_root / "data" / "manifests",
        )

    def test_funding_manifest_path_uses_repository_root(self) -> None:
        expected_path = (
            Path(__file__).resolve().parents[4]
            / "data"
            / "manifests"
            / "BTC_USDT_USDT"
            / "funding"
            / "v=test-version"
            / "manifest.json"
        )

        actual_path = _manifest_path(
            "BTC/USDT:USDT",
            "test-version",
        )

        self.assertEqual(actual_path, expected_path)


if __name__ == "__main__":
    unittest.main()