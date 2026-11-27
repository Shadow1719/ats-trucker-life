from companion.expense_engine import (
    ExpenseEngine,
    ExpenseLedger,
    ExpensePolicy,
    GameSnapshot,
    Point,
    POI,
    POIIndex,
    POIType,
    RestStatus,
    SleepCapability,
)


class MockATS:
    def request_rest(self) -> bool:
        print("ATS <- REQUEST_REST")
        return True


def main() -> None:
    index = POIIndex(
        [POI("motel-001", POIType.MOTEL, Point(750, 0), price_cents=11000)]
    )
    ledger = ExpenseLedger()
    engine = ExpenseEngine(
        index,
        ledger,
        MockATS(),
        ExpensePolicy(hotel_search_radius=1500),
    )

    sleeper = GameSnapshot(
        game_time=840,
        position=Point(0, 0),
        sleep_capability=SleepCapability.SLEEPER,
        rest_status=RestStatus.IDLE,
    )
    print("SLEEPER:", engine.request_sleep(sleeper))

    daycab = GameSnapshot(
        game_time=840,
        position=Point(0, 0),
        sleep_capability=SleepCapability.DAYCAB,
        rest_status=RestStatus.IDLE,
    )
    print("DAYCAB:", engine.request_sleep(daycab))
    print("Before rest completion:", ledger.total_cents)
    print("REST COMPLETED -> charge:", engine.on_rest_completed(daycab))
    print("After rest completion:", ledger.total_cents)
    print("Transactions:", ledger.export())


if __name__ == "__main__":
    main()
