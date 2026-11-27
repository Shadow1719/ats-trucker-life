from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from math import hypot
from typing import Protocol, Sequence


class SleepCapability(str, Enum):
    SLEEPER = "sleeper"
    DAYCAB = "daycab"
    UNKNOWN = "unknown"


class RestStatus(str, Enum):
    IDLE = "idle"
    REQUESTED = "requested"
    COMMAND_SENT = "command_sent"
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"


class POIType(str, Enum):
    HOTEL = "hotel"
    MOTEL = "motel"
    FUEL = "fuel"
    FOOD = "food"
    SHOWER = "shower"
    TRUCK_STOP = "truck_stop"


class ExpenseCategory(str, Enum):
    FUEL = "fuel"
    FOOD = "food"
    HOTEL = "hotel"
    MOTEL = "motel"
    SHOWER = "shower"
    FINES = "fines"
    MISC = "misc"
    COMMODITIES = "commodities"


_POI_TYPE_TO_CATEGORY: dict[POIType, ExpenseCategory] = {
    POIType.HOTEL: ExpenseCategory.HOTEL,
    POIType.MOTEL: ExpenseCategory.MOTEL,
    POIType.FUEL: ExpenseCategory.FUEL,
    POIType.FOOD: ExpenseCategory.FOOD,
    POIType.SHOWER: ExpenseCategory.SHOWER,
}


@dataclass(frozen=True)
class Point:
    x: float
    z: float


@dataclass(frozen=True)
class POI:
    poi_id: str
    poi_type: POIType
    position: Point
    price_cents: int | None = None
    tags: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.price_cents is not None:
            if not isinstance(self.price_cents, int) or isinstance(self.price_cents, bool):
                raise TypeError("POI price_cents must be an int (integer cents) or None")
            if self.price_cents < 0:
                raise ValueError("POI price_cents cannot be negative")


@dataclass(frozen=True)
class GameSnapshot:
    game_time: int
    position: Point
    sleep_capability: SleepCapability
    rest_status: RestStatus = RestStatus.IDLE
    paused: bool = False


def dollars_to_cents(amount: float) -> int:
    """Convert a float dollar amount to integer cents.

    This is the only place float currency should ever appear (config/UI
    input at the edge). Everything downstream -- pricing, the ledger,
    exports -- is integer-cent so totals cannot drift from float rounding.
    """
    return int(round(amount * 100))


def make_transaction_id(
    category: ExpenseCategory,
    game_time: int,
    poi_id: str | None,
    discriminator: str = "",
) -> str:
    """Build a deterministic transaction id for a logical expense event.

    The id is a pure function of (category, game_time, poi_id,
    discriminator). Re-delivering the same logical event (a duplicated
    telemetry frame, a retried command) always produces the same id, so it
    naturally collapses into a single ledger entry via `ExpenseLedger.commit`
    instead of relying on caller-side dedupe discipline.
    """
    poi_part = poi_id if poi_id else "-"
    disc_part = discriminator if discriminator else "-"
    return f"{category.value}:{game_time}:{poi_part}:{disc_part}"


@dataclass(frozen=True)
class ExpenseTransaction:
    transaction_id: str
    category: ExpenseCategory
    amount_cents: int
    game_time: int
    reason: str
    poi_id: str | None = None

    def __post_init__(self) -> None:
        if not self.transaction_id:
            raise ValueError("transaction_id cannot be empty")
        if not isinstance(self.amount_cents, int) or isinstance(self.amount_cents, bool):
            raise TypeError("amount_cents must be an int (integer cents)")
        if self.amount_cents < 0:
            raise ValueError("expense amount cannot be negative")


@dataclass
class ExpenseLedger:
    """Deterministic, idempotent, append-only expense ledger.

    Amounts are always integer cents. Transactions are keyed by
    transaction_id: committing an id that already exists is a no-op
    (returns False) rather than an error, so callers can safely retry or
    replay telemetry-driven events without double-booking an expense.
    """

    _transactions: dict[str, ExpenseTransaction] = field(default_factory=dict)

    def commit(self, transaction: ExpenseTransaction) -> bool:
        if transaction.transaction_id in self._transactions:
            return False
        self._transactions[transaction.transaction_id] = transaction
        return True

    def contains(self, transaction_id: str) -> bool:
        return transaction_id in self._transactions

    @property
    def transactions(self) -> tuple[ExpenseTransaction, ...]:
        return tuple(self._transactions.values())

    @property
    def total_cents(self) -> int:
        return sum(t.amount_cents for t in self._transactions.values())

    def total_cents_by_category(self) -> dict[ExpenseCategory, int]:
        totals: dict[ExpenseCategory, int] = {}
        for t in self._transactions.values():
            totals[t.category] = totals.get(t.category, 0) + t.amount_cents
        return totals

    def export(self) -> tuple[dict, ...]:
        """Serialize committed transactions in a stable, deterministic order.

        Sorted by (game_time, transaction_id) rather than insertion/dict
        order, so two ledgers holding the same committed transactions always
        export byte-for-byte identically regardless of the order events were
        confirmed in (e.g. out-of-sequence telemetry replay).
        """
        ordered = sorted(
            self._transactions.values(),
            key=lambda t: (t.game_time, t.transaction_id),
        )
        return tuple(
            {
                "transaction_id": t.transaction_id,
                "category": t.category.value,
                "amount_cents": t.amount_cents,
                "game_time": t.game_time,
                "reason": t.reason,
                "poi_id": t.poi_id,
            }
            for t in ordered
        )


class GameController(Protocol):
    def request_rest(self) -> bool:
        """Queue a rest/sleep request and return whether it was accepted."""


class POIIndex:
    """Linear lookup for the first iteration; replaceable by a spatial index."""

    def __init__(self, pois: Sequence[POI] = ()) -> None:
        self._pois = tuple(pois)

    def nearest(
        self,
        position: Point,
        poi_types: set[POIType],
        max_distance: float,
    ) -> POI | None:
        if max_distance < 0:
            raise ValueError("max_distance cannot be negative")
        best: tuple[float, POI] | None = None
        for poi in self._pois:
            if poi.poi_type not in poi_types:
                continue
            distance = hypot(position.x - poi.position.x, position.z - poi.position.z)
            if distance > max_distance:
                continue
            if best is None or distance < best[0]:
                best = (distance, poi)
        return best[1] if best else None


@dataclass(frozen=True)
class ExpensePolicy:
    hotel_search_radius: float
    unknown_sleep_capability_allows_sleep: bool = False
    # ATS's native economy (vanilla or the user's existing economy mod)
    # already deducts money for fuel at the pump. Leave this False so the
    # companion never books its own fuel expense on top of that -- flip it
    # on only for a setup where the companion is the sole source of fuel
    # cost (e.g. a native economy that has fuel purchases disabled).
    fuel_charged_by_companion: bool = False


class RestDecision(str, Enum):
    ALLOW_NO_CHARGE = "allow_no_charge"
    ALLOW_HOTEL = "allow_hotel"
    DENY_NO_ACCOMMODATION = "deny_no_accommodation"
    DENY_UNKNOWN_TRUCK = "deny_unknown_truck"
    COMMAND_REJECTED = "command_rejected"
    WAITING_FOR_COMPLETION = "waiting_for_completion"


@dataclass(frozen=True)
class RestResult:
    decision: RestDecision
    message: str
    accommodation: POI | None = None


class FuelPurchaseDetector:
    """
    Confirms genuine refuel events from a stream of fuel-level telemetry.

    Detection is deliberately separate from pricing/ledger concerns: this
    class only ever decides "did a refuel happen", never how much it costs
    or whether it should be charged. It guards against the two common
    false-positive sources for fuel-delta detection:

    - small upward jitter in the reported fuel ratio (sensor/telemetry
      noise) that isn't a real purchase
    - fuel appearing to rise while the truck is moving, which cannot
      happen in ATS and indicates a bad/interpolated telemetry sample
      rather than a purchase
    """

    def __init__(self, noise_threshold: float = 0.01, max_moving_speed: float = 0.5) -> None:
        if not 0 <= noise_threshold < 1:
            raise ValueError("noise_threshold must be within [0, 1)")
        if max_moving_speed < 0:
            raise ValueError("max_moving_speed cannot be negative")
        self.noise_threshold = noise_threshold
        self.max_moving_speed = max_moving_speed
        self._last_fuel_ratio: float | None = None

    def observe(self, fuel_ratio: float, speed: float) -> float | None:
        """Feed one telemetry sample; returns the confirmed delta or None."""
        if not 0 <= fuel_ratio <= 1:
            raise ValueError("fuel_ratio must be within [0, 1]")
        if speed < 0:
            raise ValueError("speed cannot be negative")

        previous = self._last_fuel_ratio
        if previous is None:
            self._last_fuel_ratio = fuel_ratio
            return None

        delta = fuel_ratio - previous
        if delta <= self.noise_threshold:
            # Either consumption (delta <= 0) or jitter too small to be a
            # real purchase -- update the baseline either way.
            self._last_fuel_ratio = fuel_ratio
            return None

        if speed > self.max_moving_speed:
            # A rising reading while moving cannot be a real refuel. Do not
            # move the baseline so a genuine refuel once stopped is still
            # measured against the last trustworthy reading.
            return None

        self._last_fuel_ratio = fuel_ratio
        return delta


class ExpenseEngine:
    """
    Domain engine only. It does not know how ATS telemetry is transported
    or how money is changed in-game, and it never lets detection code touch
    the ledger directly -- every expense flows through an explicit method
    on this class that owns pricing/idempotency/confirmation rules.
    """

    def __init__(
        self,
        poi_index: POIIndex,
        ledger: ExpenseLedger,
        controller: GameController,
        policy: ExpensePolicy,
    ) -> None:
        self.poi_index = poi_index
        self.ledger = ledger
        self.controller = controller
        self.policy = policy
        self._pending_charges: dict[str, ExpenseTransaction] = {}
        self._pending_hotel_transaction_id: str | None = None

    def _stage_charge(self, transaction: ExpenseTransaction) -> None:
        self._pending_charges[transaction.transaction_id] = transaction

    def _confirm_charge(self, transaction_id: str) -> bool:
        pending = self._pending_charges.pop(transaction_id, None)
        if pending is None:
            return False
        return self.ledger.commit(pending)

    def _cancel_charge(self, transaction_id: str) -> None:
        self._pending_charges.pop(transaction_id, None)

    def request_sleep(self, snapshot: GameSnapshot) -> RestResult:
        if snapshot.rest_status not in {
            RestStatus.IDLE,
            RestStatus.FAILED,
            RestStatus.COMPLETED,
        }:
            return RestResult(
                RestDecision.WAITING_FOR_COMPLETION,
                "rest transition already in progress",
            )

        if snapshot.sleep_capability == SleepCapability.SLEEPER:
            if not self.controller.request_rest():
                return RestResult(
                    RestDecision.COMMAND_REJECTED,
                    "ATS rejected rest request",
                )
            return RestResult(
                RestDecision.ALLOW_NO_CHARGE,
                "sleeper: rest requested; no accommodation charge",
            )

        if snapshot.sleep_capability == SleepCapability.UNKNOWN:
            if not self.policy.unknown_sleep_capability_allows_sleep:
                return RestResult(
                    RestDecision.DENY_UNKNOWN_TRUCK,
                    "sleeping capability is unknown; fail closed",
                )

        accommodation = self.poi_index.nearest(
            snapshot.position,
            {POIType.HOTEL, POIType.MOTEL},
            self.policy.hotel_search_radius,
        )
        if accommodation is None:
            return RestResult(
                RestDecision.DENY_NO_ACCOMMODATION,
                "daycab: no hotel/motel within configured radius",
            )
        if accommodation.price_cents is None:
            return RestResult(
                RestDecision.DENY_NO_ACCOMMODATION,
                "hotel/motel has no configured price",
                accommodation=accommodation,
            )
        if not self.controller.request_rest():
            return RestResult(
                RestDecision.COMMAND_REJECTED,
                "ATS rejected rest request",
                accommodation=accommodation,
            )

        category = _POI_TYPE_TO_CATEGORY[accommodation.poi_type]
        transaction_id = make_transaction_id(category, snapshot.game_time, accommodation.poi_id)
        self._stage_charge(
            ExpenseTransaction(
                transaction_id=transaction_id,
                category=category,
                amount_cents=accommodation.price_cents,
                game_time=snapshot.game_time,
                reason="daycab overnight accommodation",
                poi_id=accommodation.poi_id,
            )
        )
        self._pending_hotel_transaction_id = transaction_id
        return RestResult(
            RestDecision.ALLOW_HOTEL,
            "daycab: accommodation found; charge pending until rest completes",
            accommodation=accommodation,
        )

    def on_rest_completed(self, snapshot: GameSnapshot) -> bool:
        if self._pending_hotel_transaction_id is None:
            return False
        transaction_id = self._pending_hotel_transaction_id
        self._pending_hotel_transaction_id = None
        return self._confirm_charge(transaction_id)

    def on_rest_failed(self) -> None:
        """Discard an uncommitted hotel transaction after a failed rest."""
        if self._pending_hotel_transaction_id is not None:
            self._cancel_charge(self._pending_hotel_transaction_id)
            self._pending_hotel_transaction_id = None

    def evaluate_fuel_purchase(
        self,
        snapshot: GameSnapshot,
        poi: POI,
        fuel_delta_ratio: float,
        tank_capacity_liters: float,
        price_per_liter_cents: int,
    ) -> ExpenseTransaction | None:
        """
        Turn a detector-confirmed refuel event into a ledger transaction --
        unless the native ATS economy already owns fuel pricing, in which
        case this deliberately does nothing (see
        `ExpensePolicy.fuel_charged_by_companion`) so fuel is never charged
        twice.
        """
        if fuel_delta_ratio <= 0:
            raise ValueError("fuel_delta_ratio must be positive for a purchase")
        if tank_capacity_liters <= 0:
            raise ValueError("tank_capacity_liters must be positive")
        if not self.policy.fuel_charged_by_companion:
            return None

        amount_cents = round(fuel_delta_ratio * tank_capacity_liters * price_per_liter_cents)
        transaction_id = make_transaction_id(ExpenseCategory.FUEL, snapshot.game_time, poi.poi_id)
        transaction = ExpenseTransaction(
            transaction_id=transaction_id,
            category=ExpenseCategory.FUEL,
            amount_cents=amount_cents,
            game_time=snapshot.game_time,
            reason="fuel purchase",
            poi_id=poi.poi_id,
        )
        return transaction if self.ledger.commit(transaction) else None

    def charge_confirmed_expense(
        self,
        category: ExpenseCategory,
        snapshot: GameSnapshot,
        amount_cents: int,
        reason: str,
        poi_id: str | None = None,
        discriminator: str = "",
    ) -> ExpenseTransaction | None:
        """
        Record an expense (food, shower, a fine, or misc) that the caller
        has already confirmed actually happened.

        This is the single boundary detection code is allowed to cross:
        detectors never write to the ledger directly, they call this with
        category/amount/context and it is the one place that turns that
        into a deterministic, idempotent transaction.
        """
        transaction_id = make_transaction_id(category, snapshot.game_time, poi_id, discriminator)
        transaction = ExpenseTransaction(
            transaction_id=transaction_id,
            category=category,
            amount_cents=amount_cents,
            game_time=snapshot.game_time,
            reason=reason,
            poi_id=poi_id,
        )
        return transaction if self.ledger.commit(transaction) else None
