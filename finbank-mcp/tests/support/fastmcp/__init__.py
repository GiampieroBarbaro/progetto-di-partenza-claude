"""Solo per i test di questo repository, dove fastmcp non è installabile: mappa FastMCP
sull'SDK MCP ufficiale v2, dove si chiama MCPServer. In uso reale si installa fastmcp."""
from mcp.server.mcpserver import MCPServer as FastMCP  # noqa: F401
