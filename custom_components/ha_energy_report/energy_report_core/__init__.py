"""Home Assistant-independent report core: data model, aggregation, rendering.

Kept free of `homeassistant` imports so the standalone CLI (cli.py) can use it
without Home Assistant installed. Use relative imports only inside this package.
"""
