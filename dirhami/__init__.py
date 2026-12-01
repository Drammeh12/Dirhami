"""Dirhami: an AI financial operations and audit agent.

The package is split so that money is only ever computed by deterministic code:
money, ingest, recon, vat, findings and analysis never call a language model.
The agent module orchestrates those tools and explains their results.
"""

VERSION = "0.1.0"
