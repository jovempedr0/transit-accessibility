"""Load model for the public transport network.

Estimates per-segment load under a stress ramp of 0-100% public transport use,
as an adversarial envelope: instead of assuming a single demand behaviour, it
sweeps the space of plausible behaviours and returns, for each segment, the load
range between the minimum and maximum compatible with the observed quantities.
"""
__version__ = "0.1.0"
