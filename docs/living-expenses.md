# Living-cost mechanics

## Product scope

1. Player -> gas station -> refuel -> native ATS pays for fuel.
2. Confirm that payment from a save delta: fuel rises + money falls + fuel/truck-stop proximity.
3. At that confirmed boundary, roll one cabin-dependent commodity purchase.
4. Player -> sleep: sleeper = free; daycab + hotel/motel = hotel charge after sleep; daycab + no hotel = deny when policy is enabled.

Fine detection is not part of this feature. The old fine trigger remains diagnostic infrastructure only.

## Default commodity policy

| Cabin | Chance | Price |
|---|---:|---:|
| Day Cab | 70% | $8-$20 |
| Small Sleeper | 40% | $15-$35 |
| Big Sleeper | 20% | $25-$60 |

These are companion defaults, not ATS-native prices. They are configurable.

## Money boundary

Fuel is never charged twice. Native ATS remains responsible for fuel. The companion uses the observed save money delta to confirm that payment happened, then creates a separate commodity expense.

## Daycab without hotel

The domain engine supports deny_daycab_without_hotel. Enforcing the denial in actual ATS sleep interaction remains lower priority because it may require an SCS definition/mod or proven semantic input path.
