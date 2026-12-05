# -*- coding: utf-8 -*-
import json
import unittest

from gas_cs.discovery import DEVICE, discovery_messages, discovery_topic, sensor_definitions


class DiscoveryTest(unittest.TestCase):
    def test_message_count_matches_sensors(self):
        messages = discovery_messages()
        self.assertEqual(len(messages), len(sensor_definitions()))
        self.assertEqual(len(messages), 4)

    def test_topics_are_unique(self):
        topics = [topic for topic, _, _ in discovery_messages()]
        self.assertEqual(len(topics), len(set(topics)))
        self.assertIn(discovery_topic("gas_cs_balance"), topics)

    def test_payloads_are_json_with_device(self):
        for topic, payload, retain in discovery_messages():
            data = json.loads(payload)
            self.assertEqual(data["device"]["identifiers"], DEVICE["identifiers"])
            self.assertEqual(data["availability_topic"], "gas_cs/status")
            self.assertEqual(data["state_topic"], "gas_cs/%s/state" % data["unique_id"].split("gas_cs_", 1)[1])
            self.assertTrue(retain)
            self.assertTrue(topic.startswith("homeassistant/sensor/"))
            self.assertTrue(topic.endswith("/config"))

    def test_total_sensor_is_total_increasing(self):
        payloads = {json.loads(p)["name"]: json.loads(p) for _, p, _ in discovery_messages()}
        self.assertEqual(payloads["累计用气"]["state_class"], "total_increasing")
        self.assertEqual(payloads["累计用气"]["device_class"], "gas")
        self.assertEqual(payloads["燃气余额"]["device_class"], "monetary")

    def test_yesterday_has_attribute_topic(self):
        payloads = {json.loads(p)["name"]: json.loads(p) for _, p, _ in discovery_messages()}
        self.assertEqual(payloads["昨日用气"]["json_attributes_topic"], "gas_cs/yesterday/attrs")

    def test_custom_prefix(self):
        messages = discovery_messages("mygas")
        payload = json.loads(messages[0][1])
        self.assertEqual(payload["state_topic"], "mygas/balance/state")


if __name__ == "__main__":
    unittest.main()
