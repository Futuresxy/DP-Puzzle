"""Hardware area, power-wall dark-silicon throttling, and effective throughput model."""
from .chip import Chip, MODES, number, positive_integer, resolve_dp_per_core, service_times

__all__ = [
    'Chip', 'MODES', 'number', 'positive_integer',
    'resolve_dp_per_core', 'service_times',
]
