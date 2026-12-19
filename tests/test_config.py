import unittest

from file_transfer_mcp.config import load_settings


class ConfigTests(unittest.TestCase):

    def test_request_timeout_is_configurable(self):
        settings = load_settings({
            "REQUEST_TIMEOUT_SECONDS": "35"
        })

        self.assertEqual(
            settings.request_timeout_seconds,
            35,
        )

    def test_request_timeout_must_be_positive(self):
        with self.assertRaises(ValueError):
            load_settings({
                "REQUEST_TIMEOUT_SECONDS": "0"
            })


if __name__ == "__main__":
    unittest.main()