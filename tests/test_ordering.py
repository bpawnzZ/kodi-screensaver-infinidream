import unittest

from resources.lib.ordering import order_dreams

U = ["%08d-1111-4111-8111-111111111111" % i for i in range(10)]


def entry(uid, start=None, end=None):
    return {"uuid": uid, "start_keyframe": start, "end_keyframe": end}


class OrderingTests(unittest.TestCase):
    def test_chain_then_other_chain(self):
        entries = [entry(U[0], end="k1"), entry(U[1], start="k1", end="k2"),
                   entry(U[2], start="k2"), entry(U[3], start="k9")]
        out = order_dreams(entries, set(U))
        self.assertEqual(out, [U[0], U[1], U[2], U[3]])

    def test_branch_picks_first_unvisited(self):
        entries = [entry(U[0], end="k1"), entry(U[1], start="k1"), entry(U[2], start="k1")]
        self.assertEqual(order_dreams(entries, set(U)), [U[0], U[1], U[2]])

    def test_cycle_terminates_each_once(self):
        entries = [entry(U[0], start="k3", end="k1"), entry(U[1], start="k1", end="k2"),
                   entry(U[2], start="k2", end="k3")]
        out = order_dreams(entries, set(U))
        self.assertEqual(sorted(out), sorted(U[:3]))
        self.assertEqual(len(out), 3)
        self.assertEqual(out[1:], [U[1], U[2]])

    def test_self_loop_once(self):
        entries = [entry(U[0], start="k1", end="k1")]
        self.assertEqual(order_dreams(entries, set(U)), [U[0]])

    def test_partial_keyframes_and_availability(self):
        entries = [entry(U[0], end="k1"), entry(U[1], start="k1"), entry(U[2], start="k2", end="k2"),
                   entry(U[3], start="k3")]
        out = order_dreams(entries, {U[0], U[1], U[3]})
        self.assertEqual(out, [U[0], U[1], U[3]])

    def test_duplicates_and_empty(self):
        entries = [entry(U[0]), entry(U[0]), entry(U[1], start="")]
        self.assertEqual(order_dreams(entries, set(U)), [U[0], U[1]])
        self.assertEqual(order_dreams([], set(U)), [])
        self.assertEqual(order_dreams([entry(U[0])], set()), [])

    def test_shuffle_is_reproducible_and_complete(self):
        entries = [entry(U[i]) for i in range(8)]
        a = order_dreams(entries, set(U), shuffle=True, rng=42)
        b = order_dreams(entries, set(U), shuffle=True, rng=42)
        self.assertEqual(a, b)
        self.assertEqual(sorted(a), sorted(U[:8]))

    def test_scale(self):
        entries = [entry("%08d-1111-4111-8111-111111111111" % i,
                         end="k%d" % i) for i in range(2000)]
        out = order_dreams(entries, set(U) | {e["uuid"] for e in entries})
        self.assertEqual(len(out), 2000)


if __name__ == "__main__":
    unittest.main()
