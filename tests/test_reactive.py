import unittest

from mystic.effects.reactive import ReactiveEffect
from mystic.layout import key_pos


class ReactiveTests(unittest.TestCase):
    def test_shockwave_moves_and_expires(self):
        effect = ReactiveEffect({"type": "reactive", "style": "shockwave", "colors": [[255, 0, 0]], "base": [0, 0, 0], "speed": 1.0, "width": 0.2, "life": 1.0})
        q = key_pos("q")
        self.assertIsNotNone(q)
        effect.add_hit(*q, now=0.0)
        at_start = effect.frame(now=0.05)
        later = effect.frame(now=0.45)
        self.assertNotEqual(at_start, later)
        self.assertEqual(effect.frame(now=1.2), [(0, 0, 0)] * 24)

    def test_different_key_positions_produce_different_frames(self):
        q = key_pos("q")
        w = key_pos("w")
        first = ReactiveEffect({"type": "reactive", "style": "glow", "colors": [[255, 0, 0]], "base": [0, 0, 0]})
        second = ReactiveEffect({"type": "reactive", "style": "glow", "colors": [[255, 0, 0]], "base": [0, 0, 0]})
        first.add_hit(*q, now=0.0)
        second.add_hit(*w, now=0.0)
        self.assertNotEqual(first.frame(now=0.05), second.frame(now=0.05))


if __name__ == "__main__":
    unittest.main()
