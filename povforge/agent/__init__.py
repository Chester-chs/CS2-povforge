"""AI assistants driving PovForge: the app's side (service, bridge) and the MCP server
with its command-line twin (client, tools, mcp_server).

The app answers /agent/v1/<name> only while "Allow AI assistants" is on, and only to a
caller holding the token it writes to agent.json beside instance.json. Everything an
assistant starts goes through the app's own queue, checks and settings guard."""
