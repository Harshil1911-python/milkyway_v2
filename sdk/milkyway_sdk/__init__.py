"""
Milkyway Python SDK — client for the Milkyway memory layer API.

Usage:
    from milkyway_sdk import MilkywayClient

    client = MilkywayClient(base_url="https://your-app.onrender.com")
    client.add_memory(name="Prefer dark mode", content="User likes dark UI", memory_id="pref_dark")
    memories = client.list_memories()
"""

from .client import MilkywayClient, Memory, MilkywayError

__version__ = "0.1.0"
__all__ = ["MilkywayClient", "Memory", "MilkywayError", "__version__"]
