import asyncio

from singsong.events import EventHub


async def test_publish_reaches_all_subscribers():
    hub = EventHub()
    a = hub.subscribe()
    b = hub.subscribe()
    await hub.publish("one")
    await hub.publish("two")
    assert [await a.get(), await a.get()] == ["one", "two"]
    assert [await b.get(), await b.get()] == ["one", "two"]


async def test_slow_subscriber_drops_oldest_and_keeps_latest():
    hub = EventHub(max_queue=4)
    q = hub.subscribe()
    for i in range(10):
        await hub.publish(str(i))
    drained = []
    while not q.empty():
        drained.append(q.get_nowait())
    assert drained == ["6", "7", "8", "9"]


async def test_unsubscribe_stops_delivery():
    hub = EventHub()
    q = hub.subscribe()
    hub.unsubscribe(q)
    await hub.publish("ignored")
    assert q.empty()
