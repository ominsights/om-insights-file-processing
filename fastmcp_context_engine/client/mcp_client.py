# Mcp_client.py
#
# 🧠This is the client that calls the MCP server.
#
# Responsibilities:
#   • Converts the incoming event into an MCPContext-like dictionary, preparing it for processing.
#   • Calls the FastMCP server via HTTP, specifically targeting the /mcp/execute endpoint.
#   • Handles various aspects of the request lifecycle, including:
#     • Timeout logic to ensure requests do not hang indefinitely.
#     • Optional retry logic to handle transient failures gracefully.
#     • Comprehensive error handling to manage and log exceptions effectively.
#   • Returns the processed results, which may include the answer, chunks, updated context, and more.
#
# Why it’s critical:
#   • Isolates all networking logic, such as authentication headers and server URL configuration, from the rest of the application.
#   • Future-proof design allows for easy adaptation to other communication protocols like gRPC, WebSockets, or streaming services like Claude.