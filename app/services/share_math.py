from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

StateType = Literal["active", "removed"]


class ShareValidationError(ValueError):
    """Raised when requested share or pin operation violates invariants."""


@dataclass
class ShareItem:
    """In-memory representation of a stream offer row for pure share calculations."""

    offer_id: int
    share: int
    state: StateType
    is_pinned: bool = False
    synced_share: int | None = None
    synced_state: StateType | None = None
    position: int = 0


def sort_key(item: ShareItem) -> tuple[int, int, int, int]:
    """Active offers first (sorted by share desc), then removed offers."""
    state_rank = 0 if item.state == "active" else 1
    return (state_rank, -item.share, item.position, item.offer_id)


def rebalance_active_offers(items: list[ShareItem]) -> list[ShareItem]:
    """Rebalance remaining (100 - sum(pinned)) equally across all unpinned active offers.

    Pinned active offers keep their exact integer share.
    Removed offers always have share=0 and is_pinned=False.
    """
    for item in items:
        if item.state == "removed":
            item.share = 0
            item.is_pinned = False

    active = [x for x in items if x.state == "active"]
    if not active:
        return items

    pinned = [x for x in active if x.is_pinned]
    unpinned = [x for x in active if not x.is_pinned]

    pinned_sum = sum(x.share for x in pinned)
    if pinned_sum > 100:
        raise ShareValidationError(
            f"Pinned offers total ({pinned_sum}%) exceeds 100%."
        )

    if not unpinned:
        return items

    budget = 100 - pinned_sum
    count = len(unpinned)
    base, remainder = divmod(budget, count)

    # Stable deterministic order: existing unpinned order by (position, offer_id)
    ordered_unpinned = sorted(unpinned, key=lambda x: (x.position, x.offer_id))
    for idx, item in enumerate(ordered_unpinned):
        item.share = base + (1 if idx < remainder else 0)

    return items


def add_offer(items: list[ShareItem], offer_id: int) -> list[ShareItem]:
    """Add a new offer or restore a previously removed offer, then rebalance unpinned shares."""
    for existing in items:
        if existing.offer_id == offer_id:
            if existing.state == "active":
                raise ShareValidationError(f"Offer {offer_id} is already active in this stream.")
            return bring_back_offer(items, offer_id)

    next_pos = max((x.position for x in items), default=-1) + 1
    items.append(
        ShareItem(
            offer_id=offer_id,
            share=0,
            state="active",
            is_pinned=False,
            synced_share=None,
            synced_state=None,
            position=next_pos,
        )
    )
    return rebalance_active_offers(items)


def remove_offer(items: list[ShareItem], offer_id: int) -> list[ShareItem]:
    """Mark an active offer as removed (0%, unpinned) and rebalance remaining unpinned active offers."""
    target = next((x for x in items if x.offer_id == offer_id), None)
    if target is None:
        raise ShareValidationError(f"Offer {offer_id} was not found in this stream.")
    if target.state == "removed":
        raise ShareValidationError(f"Offer {offer_id} is already removed.")

    target.state = "removed"
    target.share = 0
    target.is_pinned = False
    return rebalance_active_offers(items)


def bring_back_offer(items: list[ShareItem], offer_id: int) -> list[ShareItem]:
    """Restore a removed offer back to active (unpinned) and rebalance unpinned active offers."""
    target = next((x for x in items if x.offer_id == offer_id), None)
    if target is None:
        raise ShareValidationError(f"Offer {offer_id} was not found in this stream.")
    if target.state == "active":
        raise ShareValidationError(f"Offer {offer_id} is already active.")

    target.state = "active"
    target.is_pinned = False
    return rebalance_active_offers(items)


def toggle_pin(items: list[ShareItem], offer_id: int) -> list[ShareItem]:
    """Pin or unpin an active offer without changing shares immediately."""
    target = next((x for x in items if x.offer_id == offer_id), None)
    if target is None or target.state != "active":
        raise ShareValidationError(f"Only active offers can be pinned (offer {offer_id}).")

    if not target.is_pinned:
        other_pinned_sum = sum(
            x.share for x in items if x.state == "active" and x.is_pinned and x.offer_id != offer_id
        )
        if other_pinned_sum + target.share > 100:
            raise ShareValidationError(
                f"Cannot pin {offer_id} at {target.share}%: other pinned offers already use {other_pinned_sum}%."
            )
        target.is_pinned = True
    else:
        target.is_pinned = False
    return items


def set_offer_share(items: list[ShareItem], offer_id: int, new_share: int, pin: bool = True) -> list[ShareItem]:
    """Manually set an active offer's share, pin it, and distribute remaining budget to unpinned offers."""
    if not (0 <= new_share <= 100):
        raise ShareValidationError("Share must be an integer between 0 and 100.")

    target = next((x for x in items if x.offer_id == offer_id), None)
    if target is None or target.state != "active":
        raise ShareValidationError(f"Offer {offer_id} is not active in this stream.")

    other_pinned_sum = sum(
        x.share for x in items if x.state == "active" and x.is_pinned and x.offer_id != offer_id
    )
    if other_pinned_sum + new_share > 100:
        max_allowed = 100 - other_pinned_sum
        raise ShareValidationError(
            f"Cannot set share to {new_share}%. Other pinned offers total {other_pinned_sum}% (max allowed: {max_allowed}%)."
        )

    target.share = new_share
    target.is_pinned = pin

    unpinned_others = [x for x in items if x.state == "active" and not x.is_pinned and x.offer_id != offer_id]
    if unpinned_others or not pin:
        rebalance_active_offers(items)
    return items


def equalize_offers(items: list[ShareItem], include_pinned: bool = True) -> list[ShareItem]:
    """Evenly distribute 100% across active offers (unpinning all first if requested or if none unpinned)."""
    active = [x for x in items if x.state == "active"]
    if not active:
        return items
    has_unpinned = any(not x.is_pinned for x in active)
    if include_pinned or not has_unpinned:
        for x in active:
            x.is_pinned = False
    return rebalance_active_offers(items)


def compute_is_dirty(items: list[ShareItem]) -> bool:
    """Return True if local active offers/shares differ from the last synced Keitaro snapshot."""
    local_active = {x.offer_id: x.share for x in items if x.state == "active"}
    synced_active = {
        x.offer_id: x.synced_share
        for x in items
        if x.synced_state == "active" and x.synced_share is not None
    }
    return local_active != synced_active
