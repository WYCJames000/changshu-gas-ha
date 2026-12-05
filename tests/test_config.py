# -*- coding: utf-8 -*-
import json
import os
import tempfile
import unittest

from gas_cs.config import Config, ConfigError, MqttConfig, resolve_path


BASE = {
    "token": "0123456789abcdef0123456789abcdef",
    "user_no": "U0001",
    "meter_no": "M0001",
    "mqtt": {"host": "127.0.0.1", "port": 1883},
}


class ConfigTest(unittest.TestCase):
    def test_from_dict_minimal(self):
        config = Config.from_dict(BASE)
        self.assertEqual(config.user_no, "U0001")
        self.assertEqual(config.base_url, "https://cloudselfhelp-mobile.eslink.cc")
        self.assertEqual(config.meter_type, 17)
        self.assertEqual(config.mqtt.port, 1883)

    def test_missing_credentials(self):
        data = dict(BASE)
        data.pop("token")
        with self.assertRaises(ConfigError):
            Config.from_dict(data)

    def test_missing_meter_no(self):
        data = dict(BASE)
        data.pop("meter_no")
        with self.assertRaises(ConfigError):
            Config.from_dict(data)

    def test_session_only_is_allowed(self):
        data = dict(BASE)
        data.pop("token")
        data["session"] = "abc"
        config = Config.from_dict(data)
        self.assertEqual(config.session, "abc")

    def test_non_https_base_url_rejected(self):
        data = dict(BASE, base_url="http://example.com")
        with self.assertRaises(ConfigError):
            Config.from_dict(data)

    def test_bad_mqtt_port(self):
        data = dict(BASE, mqtt={"host": "127.0.0.1", "port": 70000})
        with self.assertRaises(ConfigError):
            Config.from_dict(data)

    def test_redacted_hides_secrets(self):
        config = Config.from_dict(dict(BASE, mqtt={"host": "h", "username": "u", "password": "p"}))
        redacted = config.redacted()
        self.assertNotIn("0123456789abcdef", redacted["token"])
        self.assertEqual(redacted["mqtt"]["password"], "***")

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            config = Config.from_dict(BASE)
            config.save(path)
            loaded = Config.load(path)
            self.assertEqual(loaded.to_dict(), config.to_dict())
            mode = oct(os.stat(path).st_mode & 0o777)
            self.assertEqual(mode, oct(0o600))

    def test_load_missing_file(self):
        with self.assertRaises(ConfigError):
            Config.load("/nonexistent/config.json")

    def test_resolve_path_env(self):
        os.environ["GAS_CS_CONFIG"] = "/tmp/from-env.json"
        try:
            self.assertEqual(resolve_path(None), "/tmp/from-env.json")
            self.assertEqual(resolve_path("/tmp/explicit.json"), "/tmp/explicit.json")
        finally:
            os.environ.pop("GAS_CS_CONFIG", None)

    def test_mqtt_defaults(self):
        mqtt = MqttConfig()
        self.assertEqual(mqtt.client_id_prefix, "gas-cs")


if __name__ == "__main__":
    unittest.main()
