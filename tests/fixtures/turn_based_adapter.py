"""Keep the A1 fixture registration using the same stateless implementation."""

from apps.api.turn_based_adapter import TurnBasedAdapter


class TurnBasedTestAdapter(TurnBasedAdapter):
    adapter_id = "turn-based-test"
