import pytest

from app.services.share_math import (
    ShareItem,
    ShareValidationError,
    add_offer,
    bring_back_offer,
    compute_is_dirty,
    equalize_offers,
    remove_offer,
    set_offer_share,
    sort_key,
    toggle_pin,
)


def test_add_offers_redistributes_evenly() -> None:
    items = [ShareItem(offer_id=1, share=100, state="active", position=0)]

    add_offer(items, 2)
    assert sorted((x.offer_id, x.share) for x in items) == [(1, 50), (2, 50)]

    add_offer(items, 3)
    assert sum(x.share for x in items) == 100
    assert sorted(x.share for x in items) == [33, 33, 34]

    add_offer(items, 4)
    assert [x.share for x in items] == [25, 25, 25, 25]

    add_offer(items, 5)
    assert [x.share for x in items] == [20, 20, 20, 20, 20]


def test_remove_and_bring_back_without_pins() -> None:
    items = [
        ShareItem(offer_id=10, share=25, state="active", position=0),
        ShareItem(offer_id=20, share=25, state="active", position=1),
        ShareItem(offer_id=30, share=25, state="active", position=2),
        ShareItem(offer_id=40, share=25, state="active", position=3),
    ]

    remove_offer(items, 20)
    removed = next(x for x in items if x.offer_id == 20)
    assert removed.state == "removed"
    assert removed.share == 0
    assert removed.is_pinned is False
    active_shares = [x.share for x in items if x.state == "active"]
    assert sum(active_shares) == 100
    assert sorted(active_shares) == [33, 33, 34]

    bring_back_offer(items, 20)
    assert all(x.state == "active" and x.share == 25 for x in items)


def test_pin_and_bring_back_reproduces_video_behavior() -> None:
    """Reproduces the video scenario: [25, 25] + removed offer -> pin one 25% -> BRING BACK -> 38/37/25."""
    items = [
        ShareItem(offer_id=3717, share=25, state="active", synced_share=25, synced_state="active", position=0),
        ShareItem(offer_id=11112, share=25, state="active", synced_share=25, synced_state="active", position=1),
        ShareItem(offer_id=3749, share=0, state="removed", synced_share=0, synced_state="removed", position=2),
    ]

    # Pinning by itself does not change shares or dirty status
    toggle_pin(items, 3717)
    assert next(x for x in items if x.offer_id == 3717).is_pinned is True
    assert compute_is_dirty(items) is False

    # Bring back 3749 -> 3717 stays at 25%, remaining 75% splits 38% and 37%
    bring_back_offer(items, 3749)
    by_id = {x.offer_id: x for x in items}
    assert by_id[3717].share == 25
    assert sorted([by_id[11112].share, by_id[3749].share]) == [37, 38]
    assert sum(x.share for x in items if x.state == "active") == 100
    assert compute_is_dirty(items) is True

    # Verify descending display ordering
    ordered = sorted(items, key=sort_key)
    assert [x.share for x in ordered] == [38, 37, 25]


def test_manual_share_edit_pins_and_rebalances_unpinned() -> None:
    items = [
        ShareItem(offer_id=1, share=34, state="active", position=0),
        ShareItem(offer_id=2, share=33, state="active", position=1),
        ShareItem(offer_id=3, share=33, state="active", position=2),
    ]

    set_offer_share(items, 1, 60, pin=True)
    by_id = {x.offer_id: x for x in items}
    assert by_id[1].share == 60
    assert by_id[1].is_pinned is True
    assert by_id[2].share == 20
    assert by_id[3].share == 20


def test_pin_and_share_validation_guards() -> None:
    items = [
        ShareItem(offer_id=1, share=70, state="active", is_pinned=True, position=0),
        ShareItem(offer_id=2, share=30, state="active", is_pinned=False, position=1),
    ]

    with pytest.raises(ShareValidationError):
        set_offer_share(items, 2, 40, pin=True)

    with pytest.raises(ShareValidationError):
        add_offer(items, 1)

    equalize_offers(items, include_pinned=True)
    assert [(x.share, x.is_pinned) for x in items] == [(50, False), (50, False)]
