"""Tool implementations backing the runtime agent.

Each module exposes a single function that returns a JSON-serializable dict and
never raises for expected failure modes (it returns ``{"error": ...}`` instead).
"""
