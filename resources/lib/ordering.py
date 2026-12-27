"""Keyframe-aware playlist ordering (stdlib only).

Rule (from e-dream-ai/client PlaylistManager): after a dream whose end keyframe is K,
prefer an unplayed dream whose start keyframe is K; otherwise start a new chain.
Every available dream is emitted exactly once; cycles and self-loops terminate.
"""

import random


def _keyframe(value):
    return value if isinstance(value, str) and value else None


def order_dreams(entries, available, shuffle=False, rng=None):
    available_set = set()
    for value in available or []:
        if isinstance(value, str):
            available_set.add(value.lower())
    ordered_entries = []
    seen = set()
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        uid = entry.get("uuid")
        if not isinstance(uid, str):
            continue
        uid = uid.lower()
        if uid in seen or uid not in available_set:
            continue
        seen.add(uid)
        ordered_entries.append({
            "uuid": uid,
            "start_keyframe": _keyframe(entry.get("start_keyframe")),
            "end_keyframe": _keyframe(entry.get("end_keyframe")),
        })
    if not ordered_entries:
        return []

    index = {}
    for position, entry in enumerate(ordered_entries):
        start = entry["start_keyframe"]
        if start is not None:
            index.setdefault(start, []).append(position)

    visited = set()
    result = []
    for position, entry in enumerate(ordered_entries):
        if position in visited:
            continue
        current = position
        while current is not None and current not in visited:
            visited.add(current)
            node = ordered_entries[current]
            result.append(node["uuid"])
            current = None
            end = node["end_keyframe"]
            if end is None:
                continue
            for candidate in index.get(end, ()):
                if candidate not in visited:
                    current = candidate
                    break
    if shuffle:
        random.Random(rng).shuffle(result)
    return result
