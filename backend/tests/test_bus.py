"""Publish/subscribe behaviour."""

from backend.app.bus import QUEUE_SIZE, Bus


def drain(queue):
    return [queue.get_nowait() for _ in range(queue.qsize())]


def test_every_subscriber_gets_every_item_until_it_leaves():
    bus = Bus()
    with bus.subscribe() as a:
        with bus.subscribe() as b:
            bus.publish(1)
        bus.publish(2)
        assert drain(a) == [1, 2]
        assert drain(b) == [1]


def test_slow_subscriber_loses_the_oldest_items():
    bus = Bus()
    with bus.subscribe() as queue:
        for i in range(QUEUE_SIZE + 5):
            bus.publish(i)
        items = drain(queue)
    assert len(items) == QUEUE_SIZE
    assert items[-1] == QUEUE_SIZE + 4
