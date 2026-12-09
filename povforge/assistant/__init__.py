"""Asking questions inside PovForge: a chat with a model of the user's choice that can use
the same tools as the MCP server (povforge.agent), run in this process.

keys.py keeps the API keys (Windows DPAPI, never in app.json), providers.py lists the
companies and their addresses, engine.py runs a conversation and its tool calls (asking
the user before recording starts, stops or loses an item), openai_compat.py talks to the
OpenAI-compatible services and claude.py to Anthropic's own API."""
