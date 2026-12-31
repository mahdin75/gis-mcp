# Remote GIS-MCP

Run the GIS-MCP engine in the cloud. No local GIS install is required.

**Website:** [https://remote.gis-mcp.com](https://remote.gis-mcp.com)  
**Docs:** [https://remote.gis-mcp.com/docs](https://remote.gis-mcp.com/docs)  
**MCP endpoint:** `https://api.remote.gis-mcp.com/mcp`

1. Create an account on [remote.gis-mcp.com](https://remote.gis-mcp.com).
2. Connect ChatGPT with OAuth, or create an API key for Claude, Gemini, Cursor, or your own app.
3. Ask for a GIS operation in plain language. Files and results stay in account storage.

Cursor example (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "gis-mcp": {
      "url": "https://api.remote.gis-mcp.com/mcp",
      "headers": {
        "Authorization": "Bearer ${env:GIS_MCP_API_KEY}"
      }
    }
  }
}
```

Full client setup lives on the Remote GIS-MCP site. Check it there rather than copying a long local guide.
