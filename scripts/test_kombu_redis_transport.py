"""Exercise the actual Redis transport against a disposable internal fixture."""
import unittest
from kombu import Connection


class RedisTransportTests(unittest.TestCase):
    def test_publish_and_consume_with_real_redis(self):
        with Connection('redis://redis-fixture:6379/0', connect_timeout=3) as connection:
            with connection.SimpleQueue('engos-reconciliation-fixture') as queue:
                queue.put({'check': 'redis-transport'})
                message = queue.get(block=True, timeout=3)
                self.assertEqual({'check': 'redis-transport'}, message.payload)
                message.ack()


if __name__ == '__main__':
    unittest.main()
