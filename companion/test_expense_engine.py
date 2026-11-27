import unittest

from companion.expense_engine import (
    ExpenseCategory,
    ExpenseEngine,
    ExpenseLedger,
    ExpensePolicy,
    ExpenseTransaction,
    FuelPurchaseDetector,
    GameSnapshot,
    Point,
    POI,
    POIIndex,
    POIType,
    RestDecision,
    RestStatus,
    SleepCapability,
    dollars_to_cents,
    make_transaction_id,
)


class FakeController:
    def __init__(self, accepts: bool = True) -> None:
        self.accepts = accepts
        self.calls = 0

    def request_rest(self) -> bool:
        self.calls += 1
        return self.accepts


def snapshot(
    capability: SleepCapability,
    x: float = 0,
    z: float = 0,
    game_time: int = 100,
) -> GameSnapshot:
    return GameSnapshot(
        game_time=game_time,
        position=Point(x, z),
        sleep_capability=capability,
        rest_status=RestStatus.IDLE,
    )


class ExpenseEngineTests(unittest.TestCase):
    def make_engine(self, controller: FakeController | None = None, policy: ExpensePolicy | None = None):
        controller = controller or FakeController()
        pois = POIIndex(
            [
                POI("motel-a", POIType.MOTEL, Point(100, 0), 12500),
                POI("fuel-a", POIType.FUEL, Point(10, 0)),
            ]
        )
        engine = ExpenseEngine(
            pois,
            ExpenseLedger(),
            controller,
            policy or ExpensePolicy(hotel_search_radius=250),
        )
        return engine, controller

    def test_sleeper_can_rest_without_charge(self) -> None:
        engine, controller = self.make_engine()
        result = engine.request_sleep(snapshot(SleepCapability.SLEEPER))
        self.assertEqual(result.decision, RestDecision.ALLOW_NO_CHARGE)
        self.assertEqual(controller.calls, 1)
        self.assertEqual(engine.ledger.total_cents, 0)

    def test_daycab_needs_accommodation(self) -> None:
        engine, controller = self.make_engine()
        result = engine.request_sleep(snapshot(SleepCapability.DAYCAB))
        self.assertEqual(result.decision, RestDecision.ALLOW_HOTEL)
        self.assertEqual(result.accommodation.poi_id, "motel-a")
        self.assertEqual(engine.ledger.total_cents, 0)
        self.assertEqual(controller.calls, 1)

    def test_hotel_is_charged_only_after_confirmed_rest(self) -> None:
        engine, _ = self.make_engine()
        result = engine.request_sleep(snapshot(SleepCapability.DAYCAB))
        self.assertEqual(result.decision, RestDecision.ALLOW_HOTEL)
        self.assertTrue(
            engine.on_rest_completed(snapshot(SleepCapability.DAYCAB, game_time=300))
        )
        self.assertEqual(engine.ledger.total_cents, 12500)
        self.assertEqual(engine.ledger.transactions[0].category, ExpenseCategory.MOTEL)

    def test_hotel_charge_is_idempotent(self) -> None:
        engine, _ = self.make_engine()
        engine.request_sleep(snapshot(SleepCapability.DAYCAB))
        self.assertTrue(
            engine.on_rest_completed(snapshot(SleepCapability.DAYCAB, game_time=300))
        )
        self.assertFalse(
            engine.on_rest_completed(snapshot(SleepCapability.DAYCAB, game_time=301))
        )
        self.assertEqual(len(engine.ledger.transactions), 1)

    def test_repeated_sleep_requests_before_confirmation_do_not_duplicate_charge(self) -> None:
        engine, _ = self.make_engine()
        engine.request_sleep(snapshot(SleepCapability.DAYCAB))
        engine.request_sleep(snapshot(SleepCapability.DAYCAB))
        self.assertTrue(
            engine.on_rest_completed(snapshot(SleepCapability.DAYCAB, game_time=300))
        )
        self.assertEqual(len(engine.ledger.transactions), 1)
        self.assertEqual(engine.ledger.total_cents, 12500)

    def test_daycab_without_nearby_hotel_is_denied(self) -> None:
        engine, controller = self.make_engine()
        result = engine.request_sleep(snapshot(SleepCapability.DAYCAB, x=1000))
        self.assertEqual(result.decision, RestDecision.DENY_NO_ACCOMMODATION)
        self.assertEqual(controller.calls, 0)
        self.assertEqual(engine.ledger.total_cents, 0)

    def test_unknown_fails_closed(self) -> None:
        engine, controller = self.make_engine()
        result = engine.request_sleep(snapshot(SleepCapability.UNKNOWN))
        self.assertEqual(result.decision, RestDecision.DENY_UNKNOWN_TRUCK)
        self.assertEqual(controller.calls, 0)

    def test_command_rejection_does_not_create_pending_charge(self) -> None:
        engine, _ = self.make_engine(FakeController(accepts=False))
        result = engine.request_sleep(snapshot(SleepCapability.DAYCAB))
        self.assertEqual(result.decision, RestDecision.COMMAND_REJECTED)
        self.assertEqual(engine.ledger.total_cents, 0)
        self.assertFalse(
            engine.on_rest_completed(snapshot(SleepCapability.DAYCAB, game_time=300))
        )

    def test_failed_rest_clears_pending_charge(self) -> None:
        engine, _ = self.make_engine()
        engine.request_sleep(snapshot(SleepCapability.DAYCAB))
        engine.on_rest_failed()
        self.assertFalse(
            engine.on_rest_completed(snapshot(SleepCapability.DAYCAB, game_time=300))
        )
        self.assertEqual(engine.ledger.total_cents, 0)


class ExpenseLedgerTests(unittest.TestCase):
    def make_transaction(self, transaction_id="t1", amount_cents=500, game_time=100, category=ExpenseCategory.FOOD):
        return ExpenseTransaction(
            transaction_id=transaction_id,
            category=category,
            amount_cents=amount_cents,
            game_time=game_time,
            reason="test",
            poi_id="poi-1",
        )

    def test_duplicate_transaction_id_is_rejected(self) -> None:
        ledger = ExpenseLedger()
        self.assertTrue(ledger.commit(self.make_transaction()))
        self.assertFalse(ledger.commit(self.make_transaction()))
        self.assertEqual(len(ledger.transactions), 1)
        self.assertEqual(ledger.total_cents, 500)

    def test_negative_amount_cents_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.make_transaction(amount_cents=-1)

    def test_non_int_amount_cents_raises(self) -> None:
        with self.assertRaises(TypeError):
            self.make_transaction(amount_cents=5.0)

    def test_bool_amount_cents_raises(self) -> None:
        with self.assertRaises(TypeError):
            self.make_transaction(amount_cents=True)

    def test_empty_transaction_id_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.make_transaction(transaction_id="")

    def test_zero_amount_is_allowed(self) -> None:
        ledger = ExpenseLedger()
        self.assertTrue(ledger.commit(self.make_transaction(amount_cents=0)))

    def test_total_cents_by_category(self) -> None:
        ledger = ExpenseLedger()
        ledger.commit(self.make_transaction("t1", 500, category=ExpenseCategory.FOOD))
        ledger.commit(self.make_transaction("t2", 300, category=ExpenseCategory.FOOD))
        ledger.commit(self.make_transaction("t3", 1000, category=ExpenseCategory.HOTEL))
        totals = ledger.total_cents_by_category()
        self.assertEqual(totals[ExpenseCategory.FOOD], 800)
        self.assertEqual(totals[ExpenseCategory.HOTEL], 1000)

    def test_export_is_deterministic_regardless_of_commit_order(self) -> None:
        ledger_a = ExpenseLedger()
        ledger_a.commit(self.make_transaction("t1", 500, game_time=200))
        ledger_a.commit(self.make_transaction("t2", 300, game_time=100))

        ledger_b = ExpenseLedger()
        ledger_b.commit(self.make_transaction("t2", 300, game_time=100))
        ledger_b.commit(self.make_transaction("t1", 500, game_time=200))

        self.assertEqual(ledger_a.export(), ledger_b.export())
        self.assertEqual(ledger_a.export()[0]["transaction_id"], "t2")
        self.assertEqual(ledger_a.export()[1]["transaction_id"], "t1")

    def test_export_is_plain_serializable_dicts(self) -> None:
        ledger = ExpenseLedger()
        ledger.commit(self.make_transaction())
        exported = ledger.export()
        self.assertEqual(
            exported[0],
            {
                "transaction_id": "t1",
                "category": "food",
                "amount_cents": 500,
                "game_time": 100,
                "reason": "test",
                "poi_id": "poi-1",
            },
        )


class MakeTransactionIdTests(unittest.TestCase):
    def test_same_inputs_produce_same_id(self) -> None:
        first = make_transaction_id(ExpenseCategory.FUEL, 100, "fuel-a")
        second = make_transaction_id(ExpenseCategory.FUEL, 100, "fuel-a")
        self.assertEqual(first, second)

    def test_different_discriminator_produces_different_id(self) -> None:
        first = make_transaction_id(ExpenseCategory.MISC, 100, None, "a")
        second = make_transaction_id(ExpenseCategory.MISC, 100, None, "b")
        self.assertNotEqual(first, second)


class DollarsToCentsTests(unittest.TestCase):
    def test_basic_conversion(self) -> None:
        self.assertEqual(dollars_to_cents(12.5), 1250)

    def test_rounding(self) -> None:
        self.assertEqual(dollars_to_cents(9.999), 1000)


class FuelPurchaseDetectorTests(unittest.TestCase):
    def test_first_reading_establishes_baseline_without_event(self) -> None:
        detector = FuelPurchaseDetector()
        self.assertIsNone(detector.observe(fuel_ratio=0.5, speed=0))

    def test_small_fluctuation_is_not_a_purchase(self) -> None:
        detector = FuelPurchaseDetector(noise_threshold=0.02)
        detector.observe(fuel_ratio=0.50, speed=0)
        self.assertIsNone(detector.observe(fuel_ratio=0.505, speed=0))

    def test_consumption_decrease_updates_baseline_without_event(self) -> None:
        detector = FuelPurchaseDetector()
        detector.observe(fuel_ratio=0.80, speed=20)
        self.assertIsNone(detector.observe(fuel_ratio=0.75, speed=20))
        # baseline now 0.75; a further drop is still just consumption
        self.assertIsNone(detector.observe(fuel_ratio=0.70, speed=20))

    def test_increase_while_moving_is_ignored_as_false_positive(self) -> None:
        detector = FuelPurchaseDetector()
        detector.observe(fuel_ratio=0.30, speed=0)
        self.assertIsNone(detector.observe(fuel_ratio=0.60, speed=25))

    def test_genuine_stationary_refuel_is_detected(self) -> None:
        detector = FuelPurchaseDetector()
        detector.observe(fuel_ratio=0.20, speed=0)
        delta = detector.observe(fuel_ratio=0.95, speed=0)
        self.assertAlmostEqual(delta, 0.75)

    def test_false_positive_while_moving_does_not_mask_real_refuel(self) -> None:
        detector = FuelPurchaseDetector()
        detector.observe(fuel_ratio=0.20, speed=0)
        # noisy/interpolated sample while still moving -> ignored
        self.assertIsNone(detector.observe(fuel_ratio=0.40, speed=15))
        # genuine refuel once stopped, measured from the last trustworthy
        # baseline (0.20), not the rejected noisy sample (0.40)
        delta = detector.observe(fuel_ratio=0.90, speed=0)
        self.assertAlmostEqual(delta, 0.70)

    def test_invalid_fuel_ratio_raises(self) -> None:
        detector = FuelPurchaseDetector()
        with self.assertRaises(ValueError):
            detector.observe(fuel_ratio=1.5, speed=0)

    def test_negative_speed_raises(self) -> None:
        detector = FuelPurchaseDetector()
        with self.assertRaises(ValueError):
            detector.observe(fuel_ratio=0.5, speed=-1)


class FuelExpenseNativeEconomyTests(unittest.TestCase):
    def make_engine(self, fuel_charged_by_companion: bool):
        pois = POIIndex([POI("fuel-a", POIType.FUEL, Point(0, 0))])
        engine = ExpenseEngine(
            pois,
            ExpenseLedger(),
            FakeController(),
            ExpensePolicy(
                hotel_search_radius=250,
                fuel_charged_by_companion=fuel_charged_by_companion,
            ),
        )
        return engine

    def test_native_economy_boundary_prevents_duplicate_fuel_charge(self) -> None:
        engine = self.make_engine(fuel_charged_by_companion=False)
        poi = POI("fuel-a", POIType.FUEL, Point(0, 0))
        result = engine.evaluate_fuel_purchase(
            snapshot(SleepCapability.SLEEPER),
            poi=poi,
            fuel_delta_ratio=0.5,
            tank_capacity_liters=600,
            price_per_liter_cents=150,
        )
        self.assertIsNone(result)
        self.assertEqual(engine.ledger.total_cents, 0)

    def test_companion_charges_fuel_when_policy_enabled(self) -> None:
        engine = self.make_engine(fuel_charged_by_companion=True)
        poi = POI("fuel-a", POIType.FUEL, Point(0, 0))
        result = engine.evaluate_fuel_purchase(
            snapshot(SleepCapability.SLEEPER),
            poi=poi,
            fuel_delta_ratio=0.5,
            tank_capacity_liters=600,
            price_per_liter_cents=150,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, ExpenseCategory.FUEL)
        self.assertEqual(engine.ledger.total_cents, 45000)

    def test_repeated_fuel_event_is_idempotent(self) -> None:
        engine = self.make_engine(fuel_charged_by_companion=True)
        poi = POI("fuel-a", POIType.FUEL, Point(0, 0))
        snap = snapshot(SleepCapability.SLEEPER, game_time=500)
        first = engine.evaluate_fuel_purchase(snap, poi, 0.5, 600, 150)
        second = engine.evaluate_fuel_purchase(snap, poi, 0.5, 600, 150)
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(len(engine.ledger.transactions), 1)

    def test_non_positive_fuel_delta_raises(self) -> None:
        engine = self.make_engine(fuel_charged_by_companion=True)
        poi = POI("fuel-a", POIType.FUEL, Point(0, 0))
        with self.assertRaises(ValueError):
            engine.evaluate_fuel_purchase(snapshot(SleepCapability.SLEEPER), poi, 0.0, 600, 150)
        with self.assertRaises(ValueError):
            engine.evaluate_fuel_purchase(snapshot(SleepCapability.SLEEPER), poi, -0.1, 600, 150)


class ConfirmedExpenseTests(unittest.TestCase):
    def make_engine(self):
        pois = POIIndex([])
        return ExpenseEngine(pois, ExpenseLedger(), FakeController(), ExpensePolicy(hotel_search_radius=250))

    def test_confirmed_food_purchase_is_recorded(self) -> None:
        engine = self.make_engine()
        result = engine.charge_confirmed_expense(
            ExpenseCategory.FOOD,
            snapshot(SleepCapability.SLEEPER, game_time=400),
            amount_cents=1250,
            reason="diner meal",
            poi_id="diner-1",
        )
        self.assertIsNotNone(result)
        self.assertEqual(engine.ledger.total_cents, 1250)

    def test_repeated_confirmed_event_is_idempotent(self) -> None:
        engine = self.make_engine()
        snap = snapshot(SleepCapability.SLEEPER, game_time=400)
        first = engine.charge_confirmed_expense(
            ExpenseCategory.FINES, snap, amount_cents=5000, reason="speeding fine", poi_id=None
        )
        second = engine.charge_confirmed_expense(
            ExpenseCategory.FINES, snap, amount_cents=5000, reason="speeding fine", poi_id=None
        )
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(len(engine.ledger.transactions), 1)

    def test_distinct_discriminator_allows_distinct_same_tick_charges(self) -> None:
        engine = self.make_engine()
        snap = snapshot(SleepCapability.SLEEPER, game_time=400)
        first = engine.charge_confirmed_expense(
            ExpenseCategory.MISC, snap, amount_cents=100, reason="wash", discriminator="a"
        )
        second = engine.charge_confirmed_expense(
            ExpenseCategory.MISC, snap, amount_cents=200, reason="parking", discriminator="b"
        )
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertEqual(engine.ledger.total_cents, 300)

    def test_negative_amount_is_rejected(self) -> None:
        engine = self.make_engine()
        with self.assertRaises(ValueError):
            engine.charge_confirmed_expense(
                ExpenseCategory.SHOWER,
                snapshot(SleepCapability.SLEEPER),
                amount_cents=-50,
                reason="shower",
            )


if __name__ == "__main__":
    unittest.main()
