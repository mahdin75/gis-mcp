# HTTP Transport Configuration

The GIS MCP server now supports both STDIO and HTTP transport modes, making it flexible for different deployment scenarios.

## Transport Modes

### STDIO Transport (Default)

- **Use case**: Local development, Claude Desktop integration, command-line tools
- **Behavior**: Server communicates through standard input/output streams
- **Client connection**: One client per server process

### HTTP Transport

- **Use case**: Network deployment, multiple clients, web service integration
- **Behavior**: Server runs as HTTP web service
- **Client connection**: Multiple concurrent clients supported
- **Endpoints**:
  - MCP endpoint: `http://host:port/mcp`
  - Storage endpoints: `http://host:port/storage/*` (upload, download, list)

See [Server Endpoints](endpoints.md) for detailed endpoint documentation.

## Configuration

The transport mode is controlled by environment variables:

| Variable            | Default   | Description                               |
| ------------------- | --------- | ----------------------------------------- |
| `GIS_MCP_TRANSPORT` | `stdio`   | Transport mode: `stdio` or `http`         |
| `GIS_MCP_HOST`      | `127.0.0.1` | HTTP server host (only used in HTTP mode) |
| `GIS_MCP_PORT`      | `8080`    | HTTP server port (only used in HTTP mode) |
| `GIS_MCP_AUTH_TOKEN` | unset    | Bearer token required on every HTTP request. Required when `GIS_MCP_HOST` is not a loopback address |
| `GIS_MCP_ALLOW_UNAUTHENTICATED` | unset | Set to `1` to allow a non-loopback host without a token |

## Authentication

When `GIS_MCP_AUTH_TOKEN` is set, every MCP and storage request must include this header:

```
Authorization: Bearer <your-token>
```

Requests without a valid token receive `401 Unauthorized`.

If `GIS_MCP_HOST` is anything other than a loopback address (`127.0.0.1`, `localhost`, or `::1`) and no token is set, the server refuses to start. This includes Docker, which listens on `0.0.0.0` inside the container. Only set `GIS_MCP_ALLOW_UNAUTHENTICATED=1` when another layer, such as an authenticating reverse proxy, already controls access.

## Usage Examples

### Default STDIO Mode

```bash
# No environment variables needed
gis-mcp

# Or explicitly set
export GIS_MCP_TRANSPORT=stdio
gis-mcp
```

### HTTP Mode

```bash
# Basic HTTP mode (uses defaults: 127.0.0.1:8080)
export GIS_MCP_TRANSPORT=http
gis-mcp

# Custom port
export GIS_MCP_TRANSPORT=http
export GIS_MCP_PORT=9000
gis-mcp

# Accept connections from other machines
export GIS_MCP_TRANSPORT=http
export GIS_MCP_HOST=0.0.0.0
export GIS_MCP_AUTH_TOKEN=change-me
gis-mcp

# One-liner
GIS_MCP_TRANSPORT=http GIS_MCP_HOST=localhost GIS_MCP_PORT=8000 gis-mcp
```

## Docker Usage

**Note:** Both `Dockerfile` and `Dockerfile.local` have **HTTP transport mode enabled by default** with port `9010`.

### HTTP Mode (Default in Docker)

```bash
# HTTP mode is the default - set a token and expose the port
docker run -e GIS_MCP_AUTH_TOKEN=change-me -p 9010:9010 your-gis-mcp-image

# Custom port
docker run -e GIS_MCP_AUTH_TOKEN=change-me -e GIS_MCP_PORT=9000 -p 9000:9000 your-gis-mcp-image
```

The server will be available at:

- **MCP endpoint**: `http://localhost:9010/mcp` (or your custom port)
- **Storage endpoints**: `http://localhost:9010/storage/*`

See [Server Endpoints](endpoints.md) for complete endpoint documentation.

### STDIO Mode

```bash
# Override to use STDIO transport instead
docker run -e GIS_MCP_TRANSPORT=stdio your-gis-mcp-image
```

## Client Connection

### STDIO Mode

Clients spawn the server process directly:

```json
{
  "command": "gis-mcp",
  "args": []
}
```

### HTTP Mode

Clients connect to the HTTP endpoints:

- **MCP endpoint**: `http://your-server:8080/mcp`
- **Storage endpoints**: `http://your-server:8080/storage/*`

When `GIS_MCP_AUTH_TOKEN` is set, configure the client to send the `Authorization: Bearer <token>` header. For example, with a client that accepts custom headers:

```json
{
  "mcpServers": {
    "gis-mcp": {
      "url": "http://your-server:8080/mcp",
      "headers": {
        "Authorization": "Bearer change-me"
      }
    }
  }
}
```

For detailed endpoint documentation, see [Server Endpoints](endpoints.md).

## Backward Compatibility

- Default behavior remains STDIO transport
- HTTP mode now listens on `127.0.0.1` by default
- Deployments that listen on a non-loopback address, including Docker, need `GIS_MCP_AUTH_TOKEN`

## Troubleshooting

### Common Issues

1. **Port already in use**

   ```
   Error: [Errno 48] Address already in use
   ```

   Solution: Change the port using `GIS_MCP_PORT` environment variable

2. **Permission denied on port < 1024**

   ```
   Error: [Errno 13] Permission denied
   ```

   Solution: Use a port number >= 1024 or run with appropriate privileges

3. **Cannot connect to HTTP endpoint**
   - Verify the server is running in HTTP mode
   - Check firewall settings
   - Ensure the correct host/port configuration
   - The default host `127.0.0.1` only accepts local connections. Set `GIS_MCP_HOST=0.0.0.0` and `GIS_MCP_AUTH_TOKEN` for remote access

4. **401 Unauthorized**
   - Send `Authorization: Bearer <token>` with the same value as `GIS_MCP_AUTH_TOKEN`

### Debug Mode

Enable debug logging for troubleshooting:

```bash
gis-mcp --debug
```

## Security Considerations

When using HTTP transport:

- Keep the default `GIS_MCP_HOST=127.0.0.1` for localhost-only access
- Use `GIS_MCP_HOST=0.0.0.0` only when you need external network access, and set a long, random `GIS_MCP_AUTH_TOKEN`
- Authenticated clients can use GIS tools that read and write files on the server, so only share the token with trusted users
- Use HTTPS through a reverse proxy when the server is reachable over a network, so the token is not sent in clear text
- Implement proper network security (firewalls, VPNs) for production deployments
