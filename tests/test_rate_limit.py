import pytest

from app.rate_limit import AskLimits, RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_limiter_allows_up_to_limit_then_refuses():
    limiter = RateLimiter(limit=2, window_seconds=60, clock=FakeClock())

    assert [limiter.allow("a") for _ in range(3)] == [True, True, False]


def test_limiter_allows_again_after_the_window():
    clock = FakeClock()
    limiter = RateLimiter(limit=1, window_seconds=60, clock=clock)
    limiter.allow("a")

    clock.now += 59
    assert limiter.allow("a") is False
    clock.now += 1
    assert limiter.allow("a") is True


def test_limiter_counts_each_key_separately():
    limiter = RateLimiter(limit=1, window_seconds=60, clock=FakeClock())

    assert limiter.allow("a") is True
    assert limiter.allow("b") is True
    assert limiter.allow("a") is False


@pytest.mark.parametrize(("limit", "window"), [(0, 60), (1, 0)])
def test_limiter_rejects_invalid_configuration(limit, window):
    with pytest.raises(ValueError):
        RateLimiter(limit=limit, window_seconds=window)


def test_global_cap_applies_across_clients():
    clock = FakeClock()
    limits = AskLimits(
        per_client=RateLimiter(limit=5, window_seconds=60, clock=clock),
        global_=RateLimiter(limit=2, window_seconds=60, clock=clock),
    )

    assert [limits.allow(ip) for ip in ("1.1.1.1", "2.2.2.2", "3.3.3.3")] == [True, True, False]
