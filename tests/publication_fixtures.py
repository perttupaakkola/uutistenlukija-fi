"""Synthetic single-publisher evidence for dispatch, discovery and retry tests."""
from copy import deepcopy


def municipal_packet(fixture, draft=None):
    """Make one fictional municipal notice covering both Mallila test facts."""
    assert fixture["fixture"] is True
    packet = deepcopy(fixture)
    primary, feedback = packet["sources"]
    primary["text"] += " " + feedback["text"]
    packet.update(fixture=False, sources=[primary])
    if draft is not None:
        assert [p["source_ids"] for p in draft["paragraphs"]] == [["A"], ["A", "B"]]
        draft["paragraphs"][1]["source_ids"] = ["A"]
        packet["image"] = draft["image"]
    return packet
