from src.types import Agent
from src.waitlist import Waitlist


def _a(n):
    return Agent(agent_id=f"a{n}", agent_type="consumer")


def test_fifo_order():
    w = Waitlist()
    for i in range(5):
        w.add(_a(i), 0.0)
    order = [_dequeue(w).agent_id for _ in range(5)]
    assert order == ["a0", "a1", "a2", "a3", "a4"]


def test_reentry_goes_to_back():
    w = Waitlist()
    a0 = _a(0); a1 = _a(1)
    w.add(a0, 0.0)
    w.add(a1, 0.0)
    first = _dequeue(w)
    assert first.agent_id == "a0"
    w.add(first, 10.0)   # re-enter at back
    nxt = _dequeue(w)
    assert nxt.agent_id == "a1"
    third = _dequeue(w)
    assert third.agent_id == "a0"


def test_empty_queue_zero_wait():
    w = Waitlist()
    assert w.is_empty()
    assert _dequeue(w) is None

def _dequeue(w):
    agent = w.first_ready(10.0)
    if agent is not None:
        w.remove(agent)
    return agent
