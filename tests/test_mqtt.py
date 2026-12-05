# -*- coding: utf-8 -*-
import unittest

from gas_cs.mqtt import (
    build_connect,
    build_publish,
    encode_remaining_length,
    encode_string,
    make_client_id,
    publish,
)


class FakeSocket:
    def __init__(self, ack=b"\x20\x02\x00\x00"):
        self.sent = []
        self.ack = ack
        self.closed = False

    def sendall(self, data):
        self.sent.append(data)

    def recv(self, size):
        return self.ack

    def close(self):
        self.closed = True


class EncodingTest(unittest.TestCase):
    def test_remaining_length_boundaries(self):
        self.assertEqual(encode_remaining_length(0), b"\x00")
        self.assertEqual(encode_remaining_length(127), b"\x7f")
        self.assertEqual(encode_remaining_length(128), b"\x80\x01")
        self.assertEqual(encode_remaining_length(16383), b"\xff\x7f")
        self.assertEqual(encode_remaining_length(16384), b"\x80\x80\x01")

    def test_negative_length_rejected(self):
        with self.assertRaises(ValueError):
            encode_remaining_length(-1)

    def test_encode_string_length_prefix(self):
        self.assertEqual(encode_string("ab"), b"\x00\x02ab")

    def test_connect_carries_credentials(self):
        packet = build_connect("cid-1", "user", "pass")
        self.assertEqual(packet[0], 0x10)
        self.assertIn(b"MQTT", packet)
        # 变长长度字段之后依次是协议名、版本、标志位；标志位应同时置位用户名与密码
        self.assertIn(b"\x04\xc2\x00\x3c", packet)
        self.assertTrue(packet.endswith(b"pass"))

    def test_connect_without_credentials_has_no_credential_flag(self):
        packet = build_connect("cid-1")
        self.assertNotIn(b"user", packet)
        self.assertEqual(packet[0], 0x10)

    def test_publish_sets_retain_bit(self):
        retained = build_publish("gas_cs/status", "online", True)
        self.assertEqual(retained[0] & 0x01, 0x01)
        not_retained = build_publish("gas_cs/status", "online", False)
        self.assertEqual(not_retained[0] & 0x01, 0x00)
        self.assertEqual(retained[0] & 0xF0, 0x30)

    def test_publish_encodes_topic_and_payload(self):
        packet = build_publish("a/b", "hi", True)
        self.assertTrue(packet.endswith(b"a/bhi"))

    def test_client_id_prefix(self):
        self.assertTrue(make_client_id("gas-cs").startswith("gas-cs-"))


class PublishTest(unittest.TestCase):
    def test_publish_sends_connect_publish_disconnect(self):
        sock = FakeSocket()
        publish("127.0.0.1", 1883, [("t/1", "v", True)], connect=lambda addr, timeout: sock)
        self.assertEqual(len(sock.sent), 3)
        self.assertEqual(sock.sent[0][0], 0x10)
        self.assertEqual(sock.sent[1][0] & 0xF0, 0x30)
        self.assertEqual(sock.sent[2], b"\xe0\x00")
        self.assertTrue(sock.closed)

    def test_refused_connection_raises(self):
        sock = FakeSocket(ack=b"\x20\x02\x00\x05")
        with self.assertRaises(RuntimeError) as ctx:
            publish("h", 1, [("t", "v", True)], connect=lambda addr, timeout: sock)
        self.assertIn("返回码 5", str(ctx.exception))

    def test_garbage_ack_raises(self):
        sock = FakeSocket(ack=b"\x00\x00")
        with self.assertRaises(RuntimeError):
            publish("h", 1, [("t", "v", True)], connect=lambda addr, timeout: sock)


if __name__ == "__main__":
    unittest.main()
