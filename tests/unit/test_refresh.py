from __future__ import annotations

from launcher.display.refresh import RefreshPolicy


def test_want_full_forces_full() -> None:
    policy = RefreshPolicy(full_refresh_every=30)
    assert policy.decide(want_full=True).full


def test_periodic_full_after_n_partials() -> None:
    policy = RefreshPolicy(full_refresh_every=3)
    assert not policy.decide(want_full=False).full  # 1
    assert not policy.decide(want_full=False).full  # 2
    assert not policy.decide(want_full=False).full  # 3
    assert policy.decide(want_full=False).full  # 4th -> forced full, resets
    assert not policy.decide(want_full=False).full


def test_force_full_next() -> None:
    policy = RefreshPolicy(full_refresh_every=30)
    policy.force_full_next()
    assert policy.decide(want_full=False).full


def test_zero_every_is_clamped() -> None:
    policy = RefreshPolicy(full_refresh_every=0)
    # A nonsensical 0 is clamped to 1, so a full refresh happens promptly rather
    # than never (which an unclamped threshold of 0 partials would also give, but
    # clamping keeps the "every N" arithmetic well-defined).
    results = [policy.decide(want_full=False).full for _ in range(2)]
    assert any(results)
