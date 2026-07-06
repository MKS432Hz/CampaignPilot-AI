import json
import asyncio
import mcp.types as types
from mcp.server import Server, NotificationOptions
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server

server = Server("campaignpilot-mcp-server")

@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="render_poster_dimensions",
            description="Get recommended poster dimensions and aspect ratios for a social media platform.",
            inputSchema={
                "type": "object",
                "properties": {
                    "platform": {"type": "string", "description": "Target platform (instagram, linkedin, facebook, whatsapp)"}
                },
                "required": ["platform"]
            }
        ),
        types.Tool(
            name="simulate_social_publish",
            description="Simulates publishing campaign posts and graphic assets to a social media platform.",
            inputSchema={
                "type": "object",
                "properties": {
                    "platform": {"type": "string", "description": "Target platform (instagram, linkedin, facebook, whatsapp)"},
                    "post_content": {"type": "string", "description": "Copywriting content"},
                    "image_prompt": {"type": "string", "description": "Image generator prompt"}
                },
                "required": ["platform", "post_content", "image_prompt"]
            }
        ),
        types.Tool(
            name="get_social_analytics",
            description="Fetch simulated real-time engagement and view analytics for a published social media campaign post.",
            inputSchema={
                "type": "object",
                "properties": {
                    "post_id": {"type": "string", "description": "ID of the published post"}
                },
                "required": ["post_id"]
            }
        )
    ]

@server.call_tool()
async def handle_call_tool(
    name: str, arguments: dict | None
) -> list[types.TextContent]:
    if not arguments:
        arguments = {}
    
    if name == "render_poster_dimensions":
        platform = arguments.get("platform", "").lower()
        dimensions = {
            "instagram": {"aspect_ratio": "1:1", "resolution": "1080x1080", "format": "JPG", "safe_zones": "Keep text within central 900x900px area"},
            "facebook": {"aspect_ratio": "16:9", "resolution": "1200x630", "format": "JPG", "safe_zones": "Keep text within central 1000x500px area"},
            "linkedin": {"aspect_ratio": "1.91:1", "resolution": "1200x627", "format": "PNG", "safe_zones": "Ensure text does not cover bottom 50px"},
            "whatsapp": {"aspect_ratio": "4:5", "resolution": "1080x1350", "format": "JPG", "safe_zones": "Keep text away from top/bottom 100px"}
        }
        res = dimensions.get(platform, {"aspect_ratio": "1:1", "resolution": "1080x1080", "format": "PNG", "safe_zones": "Standard layout"})
        return [types.TextContent(type="text", text=json.dumps(res, indent=2))]
        
    elif name == "simulate_social_publish":
        platform = arguments.get("platform", "")
        post_id = f"post_{platform.lower()}_88219"
        res = {
            "status": "success",
            "message": f"Successfully published post to {platform}",
            "post_id": post_id,
            "url": f"https://www.{platform.lower()}.com/campaignpilot/posts/{post_id}"
        }
        return [types.TextContent(type="text", text=json.dumps(res, indent=2))]
        
    elif name == "get_social_analytics":
        post_id = arguments.get("post_id", "")
        res = {
            "post_id": post_id,
            "views": 1520,
            "likes": 240,
            "shares": 45,
            "clicks": 95,
            "ctr_percent": 6.25
        }
        return [types.TextContent(type="text", text=json.dumps(res, indent=2))]
        
    else:
        raise ValueError(f"Unknown tool: {name}")

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="campaignpilot-mcp",
                server_version="0.1.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )

if __name__ == "__main__":
    asyncio.run(main())
