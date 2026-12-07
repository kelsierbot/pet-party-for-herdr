"""Pixel contracts for the pane and legend artwork."""
import unittest
from unittest.mock import patch

from pet_party.minis import mini
from pet_party.pets import (
    NFRAMES,
    ORDER,
    PAL,
    SPECIES,
    STATES,
    creature,
    frame,
    state_mark,
)


def pixels(image):
    return {(x, y): colour for y, row in enumerate(image) for x, colour in enumerate(row)
            if colour is not None}


def neighbours(x, y):
    return ((x-1, y), (x+1, y), (x, y-1), (x, y+1))


class SpriteTests(unittest.TestCase):
    def assert_outline(self, body, ink):
        for pos, colour in body.items():
            if any(point not in body for point in neighbours(*pos)):
                self.assertEqual(colour, ink, pos)

    def test_separate_marks_and_closed_contours(self):
        for key in ORDER:
            for state in STATES:
                for i in range(NFRAMES[state]):
                    with self.subTest(key=key, state=state, frame=i):
                        body = pixels(creature(key, state, i))
                        mark = pixels(state_mark(key, state, i))
                        self.assertTrue(mark)
                        self.assert_outline(body, "ink")
                        for x, y in mark:
                            self.assertTrue(all((x+dx, y+dy) not in body
                                                for dx in (-1, 0, 1) for dy in (-1, 0, 1)))
                        self.assertEqual(pixels(frame(key, state, i)), {**body, **mark})

    def test_connected_paint_and_flat_shades(self):
        for key in ORDER:
            spec = SPECIES[key]
            with patch.dict(spec, eyes=()):
                for state in STATES:
                    for i in range(NFRAMES[state]):
                        with self.subTest(key=key, state=state, frame=i):
                            art = pixels(creature(key, state, i))
                            paint = {p for p, colour in art.items() if colour != "ink"}
                            todo = [paint.pop()]
                            while todo:
                                for point in neighbours(*todo.pop()):
                                    if point in paint:
                                        paint.remove(point)
                                        todo.append(point)
                            self.assertFalse(paint, "detached paint inside the contour")
                            for (x, y), a in art.items():
                                b = art.get((x+1, y))
                                if a in spec["ramp"] and b in spec["ramp"] and a != b:
                                    self.assertNotEqual((art.get((x, y+1)), art.get((x+1, y+1))),
                                                        (b, a), "alternating body shades")

    def test_fault_changes_only_the_face(self):
        for key in ORDER:
            normal = pixels(creature(key, "idle", 0))
            fault = pixels(creature(key, "error", 0))
            with self.subTest(key=key):
                self.assertEqual(normal.keys(), fault.keys())
                changed = {p for p in normal if normal[p] != fault[p]}
                self.assertTrue(changed)
                for x, y in changed:
                    self.assertTrue(any(abs(x-1-ex) <= 3 and -2 <= y-1-ey <= 3
                                        for ex, ey in SPECIES[key]["eyes"]), (x, y))
                for i in range(1, NFRAMES["error"]):
                    self.assertEqual(fault, pixels(creature(key, "error", i)))

    def test_mini_contours(self):
        clear = (0, 0, 0, 0)
        for key in ORDER:
            with self.subTest(key=key):
                rows = mini(key, bg=clear)
                self.assertEqual([len(row) for row in rows], [8, 8, 8])
                body = {(x, 2*y+half): c for y, row in enumerate(rows)
                        for x, (_, top, bottom, _) in enumerate(row)
                        for half, c in enumerate((top, bottom)) if c != clear}
                self.assert_outline(body, PAL["ink"])
