"""0.73.49: the cab's storage grids (cab_storage.py)."""
import unittest

from companion.cab_storage import KINDS, SPACES, Storage


class StorageTests(unittest.TestCase):
    def test_spaces_follow_the_cab_bag_and_cool_box(self):
        day = Storage.for_cab("daycab", bag=False)
        self.assertNotIn("fridge", day.spaces)
        big = Storage.for_cab("big_sleeper", bag=True, coolbox=True)
        self.assertTrue({"fridge", "overhead_3", "bag", "coolbox"} <= set(big.spaces))

    def test_no_water_on_the_dash_no_snacks_on_the_floor_meals_only_cold(self):
        st = Storage.for_cab("big_sleeper")
        self.assertFalse(st.accepts("dash", "water_pack"))
        self.assertFalse(st.accepts("dash", "water_bottle"))
        self.assertFalse(st.accepts("floor", "snack_bar"))
        self.assertTrue(st.accepts("floor", "water_pack"))
        self.assertEqual({s for s in st.spaces if st.accepts(s, "meal")}, {"fridge"})

    def test_a_pack_does_not_fit_a_small_space_even_turned(self):
        st = Storage.for_cab("daycab")
        self.assertFalse(st.fits("water_pack", "door_l", 0, 0))          # 3 x 2 in a 2 x 4 pocket: no
        st.spaces.append("overhead_1")
        self.assertTrue(st.fits("water_pack", "overhead_1", 0, 0))

    def test_squares_are_taken_and_turning_helps(self):
        st = Storage.for_cab("daycab")
        a = st.add("water_bottle", prefer_reach=True)
        self.assertEqual((a.space, a.size), ("door_l", (1, 2)))
        for _ in range(3):
            st.add("water_bottle", prefer_reach=True)
        self.assertEqual(sum(1 for i in st.items if i.space == "door_l"), 4)   # 2 x 4 pocket = 4 standing bottles
        self.assertFalse(st.fits("snack_bar", "door_l", 0, 0))
        bar = st.add("snack_bar", prefer_reach=True)
        self.assertEqual(bar.space, "dash")

    def test_floor_takes_six_packs_then_no_room(self):
        st = Storage.for_cab("daycab", bag=False)
        n = st.buy("water", 60)
        self.assertEqual(sum(i.units for i in st.items if i.space == "floor"), 36)   # 6 x 6 floor = 6 packs of 6
        self.assertEqual(n, st.units("water"))                            # the rest as bottles in the pockets
        self.assertEqual(st.room_for("water"), 0)

    def test_take_uses_reach_first_and_an_opened_pack_before_a_new_one(self):
        st = Storage.for_cab("big_sleeper", bag=False)
        st.add("water_pack")
        st.add("water_pack")
        self.assertEqual(st.take("water", 1, reach_only=True), 0)         # packs are stored: not while driving
        self.assertEqual(st.take("water", 2), 2)
        packs = sorted(i.units for i in st.items if i.kind == "water_pack")
        self.assertEqual(packs, [4, 6])
        st.add("water_bottle", prefer_reach=True)
        st.take("water", 1)
        self.assertFalse(any(i.kind == "water_bottle" for i in st.items))  # the bottle in reach went first

    def test_move_rejects_overlap_and_wrong_space(self):
        st = Storage.for_cab("big_sleeper")
        a = st.add("biscuits", prefer_reach=False)
        b = st.add("biscuits", prefer_reach=False)
        self.assertFalse(st.move(b, a.space, a.x, a.y))
        self.assertFalse(st.move(b, "floor", 0, 0))
        self.assertTrue(st.move(b, "dash", 0, 0))

    def test_another_cab_drops_what_has_no_space_the_bag_stays(self):
        st = Storage.for_cab("big_sleeper")
        st.add("meal")
        st.add("snack_bar", prefer_reach=True)
        bag = st.add("coffee_cup")
        st.move(bag, "bag", 0, 0)
        out = st.set_spaces(Storage.for_cab("daycab").spaces)
        self.assertTrue(any(i.kind == "meal" for i in out))
        self.assertTrue(any(i.space == "bag" for i in st.items))

    def test_save_and_load(self):
        st = Storage.for_cab("small_sleeper", coolbox=True)
        st.buy("soda", 8)
        st.add("meal")
        back = Storage.from_dict(st.to_dict())
        self.assertEqual(back.units("soda"), st.units("soda"))
        self.assertEqual(back.units("meal"), 1)

    def test_every_kind_fits_somewhere_in_a_big_sleeper(self):
        st = Storage.for_cab("big_sleeper", bag=True, coolbox=True)
        for k in KINDS:
            self.assertIsNotNone(st.find_spot(k), k)
        self.assertTrue(all(s in SPACES for s in st.spaces))



class PackTests(unittest.TestCase):
    """0.73.50: refill at a stop, a pack falls apart below 3, the unpack button."""

    def test_a_pack_falls_apart_below_three_into_loose_bottles(self):
        st = Storage.for_cab("big_sleeper", bag=False)
        pk = st.add("water_pack")
        space = pk.space
        st.take_at("water", 4, reach=False)                                  # 2 left
        self.assertFalse(any(i.kind == "water_pack" for i in st.items))
        bottles = [i for i in st.items if i.kind == "water_bottle"]
        self.assertEqual(len(bottles), 2)
        self.assertNotIn(space, ("floor",)) if any(b.space == space for b in bottles) else None
        self.assertEqual(st.units("water"), 2)

    def test_the_floor_keeps_it_a_pack_when_bottles_do_not_belong_there(self):
        st = Storage(["floor"], [])                                          # only the floor: bottles have no place
        pk = st.add("water_pack")
        st.take_at("water", 4, reach=False)
        self.assertEqual((pk.kind, pk.units), ("water_pack", 2))             # stays a pack, nothing lost

    def test_refill_takes_bottles_out_of_the_opened_pack_first(self):
        st = Storage.for_cab("big_sleeper", bag=False)
        a = st.add("water_pack")
        b = st.add("water_pack")
        a.units = 5
        got = st.refill_reach("water", 3)
        self.assertEqual(got, {"from_pack": 3, "moved": 0})
        self.assertEqual(st.units("water", reach=True), 3)
        self.assertEqual((a.units if a in st.items else 0, b.units), (2, 6) if a in st.items else (0, 6))

    def test_refill_moves_loose_snacks_and_stops_when_there_is_no_room_at_hand(self):
        st = Storage.for_cab("daycab", bag=False)
        st.spaces.append("overhead_1")
        for _ in range(3):
            st.add("snack_bar", prefer_reach=False)
        got = st.refill_reach("snacks", 2)
        self.assertEqual(got["moved"], 2)
        self.assertEqual(st.units("snacks", reach=True), 2)
        st2 = Storage(["overhead_1"], [])
        st2.add("water_pack")
        self.assertEqual(st2.refill_reach("water", 4), {"from_pack": 0, "moved": 0})   # no space in reach at all

    def test_unpack_button_any_count(self):
        st = Storage.for_cab("big_sleeper", bag=False)
        pk = st.add("soda_pack")
        self.assertTrue(st.unpack(pk, force=True))
        self.assertEqual(sum(1 for i in st.items if i.kind == "soda_can"), 6)
        self.assertFalse(st.unpack(pk, force=False))


if __name__ == "__main__":
    unittest.main()


class NoHandsTests(unittest.TestCase):
    """0.74.25.39 (the maintainer: "a pack of water in your hand while driving"): the hands are gone; at the wheel only the
    dash, the cup holders and the driver's door."""

    def test_no_hands_and_the_wheel_reaches_only_its_zone(self):
        st = Storage.for_cab("big_sleeper", bag=True)
        self.assertFalse({"hand_l", "hand_r"} & set(st.spaces))
        self.assertEqual({s for s in st.spaces if SPACES[s].reach}, {"dash", "cup_l", "cup_r", "door_l"})

    def test_what_was_in_the_hands_is_put_away_on_load(self):
        old = {"spaces": ["dash", "door_l", "bag", "hand_l", "hand_r"],
               "items": [["water_pack", "hand_l", 0, 0, 0, 6], ["home_meal", "hand_r", 0, 0, 0, 1, 900, 930, 900, 0],
                         ["snack_bar", "dash", 0, 0, 0, 1]]}
        st = Storage.from_dict(old)
        self.assertEqual(sorted(i.kind for i in st.items), ["home_meal", "snack_bar"])   # no room for the pack
        meal = next(i for i in st.items if i.kind == "home_meal")
        self.assertEqual(meal.space, "bag")
        self.assertEqual((meal.made, meal.hot_until), (900.0, 930.0))
        self.assertNotIn("hand_l", st.spaces)
