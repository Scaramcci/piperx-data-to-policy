"""Protocol checks use synthetic arrays without SSH, checkpoints or hardware."""
import io
import time
import unittest

from scripts.check_c_rpc import PIN, LIMIT, digest, encode, receive, verify_response


class ReplayChecks(unittest.TestCase):
    def setUp(self):
        self.req = dict(run="local", seq=1, observations=[dict(episode=1)])
        self.reply = dict(id=digest(encode(self.req)), pin=PIN, server_ms=400.,
                          action_space="physical_absolute", state_normalized=[[0.] * 7],
                          normalized=[[[0.] * 7] * 50], actions=[[[1.] * 7] * 50])

    def test_valid(self):
        data = receive(io.BytesIO(encode(self.reply)))
        self.assertEqual(verify_response(self.req, data, time.monotonic()+1).shape, (1, 50, 7))

    def test_reject_invalid_transport(self):
        for data in (b'{"x":0,"x":1}\n', b'{}', b'{"x":1e400}\n', b'{"x":NaN}\n',
                     b' ' * LIMIT + b'{}\n'):
            with self.subTest(data=data[:20]), self.assertRaises(ValueError):
                receive(io.BytesIO(data))

    def test_reject_old_request(self):
        for change in (dict(seq=0), dict(seq=2), dict(run="other"), dict(observations=[dict(episode=0)])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_response(self.req | change, self.reply, time.monotonic()+1)
        with self.assertRaises(ValueError):
            verify_response(self.req, self.reply, time.monotonic()-1)

    def test_reject_corrupt_response(self):
        for change in (dict(pin=PIN | dict(expert="other")), dict(action_space="normalized"),
                       dict(actions=[[[1.] * 7] * 49]), dict(actions=[[[float("nan")] * 7] * 50]),
                       dict(state_normalized=[[0.] * 6]), dict(normalized=[[[0.] * 8] * 50])):
            with self.assertRaises(ValueError):
                verify_response(self.req, self.reply | change, time.monotonic()+1)
