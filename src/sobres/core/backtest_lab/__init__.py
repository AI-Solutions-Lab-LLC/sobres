"""Deterministic backtesting harness for named strategies (0030).

Pure: no network, no disk, no clock, no logging. Callers load the inputs, this package
replays them, and the storage and CLI layers persist and print the results.
"""
