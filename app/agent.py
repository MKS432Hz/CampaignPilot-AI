# ruff: noqa
import base64
import json
import logging
import re
import io
from typing import List, Optional
from pydantic import BaseModel, Field
from PIL import Image, ImageDraw

from google.adk.agents import LlmAgent
from google.adk.apps import App, ResumabilityConfig
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.models import Gemini
from google.adk.agents.context import Context
from google.adk.workflow import Workflow, START, FunctionNode, Edge
from google.adk.tools import AgentTool, McpToolset
from google.adk.tools.mcp_tool import StdioConnectionParams
from mcp import StdioServerParameters
from google.genai import types

from app.config import config

# Set up logging
logger = logging.getLogger("campaignpilot")

# =====================================================================
# 1. Schemas & Models
# =====================================================================

class CampaignRequestInput(BaseModel):
    category: str = Field(description="Campaign category (e.g., Undergraduate Admission, MBA Promotion).")
    brand_name: str = Field(description="The name of the brand or university.")
    brand_logo_desc: str = Field(description="Description of the brand logo or visual guidelines.")
    platforms: List[str] = Field(description="List of target platforms, e.g., ['instagram', 'linkedin', 'facebook', 'whatsapp'].")
    campaign_goal: str = Field(description="Main goal or description of the campaign.")

class PlatformCampaign(BaseModel):
    platform: str = Field(description="Name of the platform (e.g. instagram, linkedin).")
    post_content: str = Field(description="Platform-tailored post copy/script.")
    aspect_ratio: str = Field(description="Aspect ratio for visual assets (e.g. 1:1, 16:9).")
    image_prompt: str = Field(description="Detailed text-to-image prompt for the graphic/poster.")
    dimensions: str = Field(description="Image pixel dimensions.")

class CampaignPlan(BaseModel):
    brand_name: str
    category: str
    research_notes: str = Field(description="Market research insights, trending keywords, and hashtags.")
    campaigns: List[PlatformCampaign] = Field(description="List of posts and designs for each platform.")

# =====================================================================
# 2. MCP Server Configuration & Connection
# =====================================================================

mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "python", "-m", "app.mcp_server"],
        ),
        timeout=10.0
    )
)

# =====================================================================
# 3. Specialized LlmAgents (Sub-Agents)
# =====================================================================

model_instance = Gemini(
    model=config.model,
    retry_options=types.HttpRetryOptions(attempts=3),
)

researcher = LlmAgent(
    name="research_agent",
    model=model_instance,
    instruction="""You are a professional market researcher and SEO specialist.
Analyze the given advertisement category and target audience. 
Provide a list of trending marketing keywords, relevant hashtags, and key audience psychological triggers.
Be concise but specific to the educational campaign context.
""",
)

writer = LlmAgent(
    name="content_writer_agent",
    model=model_instance,
    instruction="""You are a social media copywriter.
Generate targeted marketing copy/scripts for each specified platform (Instagram, LinkedIn, Facebook, WhatsApp) based on the research notes and campaign goal.
Adapt your writing style:
- Instagram: Creative, concise, highly engaging, hashtag-friendly.
- LinkedIn: Professional, authoritative, thought-provoking, career-focused.
- Facebook: Conversational, community-focused, welcoming.
- WhatsApp: Directly personal, action-oriented, with clear call-to-action details.
""",
    tools=[mcp_toolset]
)

designer = LlmAgent(
    name="graphic_designer_agent",
    model=model_instance,
    instruction="""You are an art director and graphic designer.
Based on the brand guidelines and campaign goals, generate a detailed layout plan, primary brand colors, and detailed text-to-image generation prompts for posters on each target platform.
Use the render_poster_dimensions tool to fetch the exact resolution, aspect ratio, and layout safe-zone guidelines for each target platform (e.g., instagram, linkedin).
""",
    tools=[mcp_toolset]
)

# =====================================================================
# 4. Marketing Orchestrator & Parser Agents
# =====================================================================

orchestrator_agent = LlmAgent(
    name="marketing_orchestrator",
    model=model_instance,
    # No output_schema here to keep tool calling & sub-agent delegation active
    instruction="""You are the Marketing Campaign Orchestrator. 
Your goal is to coordinate the research, copywriting, and graphic design of a multi-platform social media campaign.

First, call research_agent tool to analyze the campaign details.
Second, call content_writer_agent tool using the research notes to generate post drafts.
Third, call graphic_designer_agent tool using the brand logo guidelines and copy to design poster layouts and image prompts.

After all sub-agents have completed, compile their outputs into a single cohesive response report.
""",
    tools=[AgentTool(researcher), AgentTool(writer), AgentTool(designer)],
)

parser_agent = LlmAgent(
    name="campaign_parser",
    model=model_instance,
    instruction="""You are a data extraction assistant.
Analyze the campaign report provided in the input text and extract the details into the requested CampaignPlan JSON structure.
Be thorough and extract:
1. The brand_name and category.
2. The research_notes summary.
3. For each platform mentioned in the report, create a campaign entry with the platform name, post_content, aspect_ratio, image_prompt, and dimensions.
""",
    output_schema=CampaignPlan,
    output_key="campaign_plan",
)

# =====================================================================
# 5. Helper Functions & Image Generation
# =====================================================================

def extract_text_and_logo(val):
    """Extracts clean text and optional attached image bytes from input value."""
    text_str = ""
    logo_bytes = None
    logo_mime = None
    
    if hasattr(val, "parts") and val.parts:
        parts_text = []
        for part in val.parts:
            if hasattr(part, "text") and part.text:
                parts_text.append(part.text)
            elif hasattr(part, "inline_data") and part.inline_data:
                logo_bytes = part.inline_data.data
                logo_mime = part.inline_data.mime_type
        text_str = "\n".join(parts_text)
    elif isinstance(val, str):
        text_str = val
    elif isinstance(val, dict):
        text_str = json.dumps(val)
    else:
        text_str = str(val)
        
    return text_str, logo_bytes, logo_mime

def generate_preview_image(
    brand_name: str,
    category: str,
    platform: str,
    logo_bytes: Optional[bytes] = None,
    logo_mime: Optional[str] = None
) -> bytes:
    """Generates a beautiful branded social media visual card preview using Pillow."""
    # Set dimensions based on platform
    if platform.lower() == "linkedin":
        width, height = 800, 450
    else:  # instagram, facebook, whatsapp
        width, height = 600, 600
        
    # Create image with RGB mode
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    
    # 1. Draw platform-specific gradient backgrounds
    if platform.lower() == "instagram":
        c1 = (131, 58, 180)  # Purple
        c2 = (225, 48, 108)  # Pink
    elif platform.lower() == "linkedin":
        c1 = (10, 25, 47)    # Navy
        c2 = (0, 119, 181)   # Blue
    elif platform.lower() == "facebook":
        c1 = (24, 119, 242)  # FB Blue
        c2 = (11, 60, 130)
    else:  # whatsapp or default
        c1 = (18, 140, 126)  # WA Green
        c2 = (7, 94, 84)
        
    for y in range(height):
        for x in range(width):
            r = (x + y) / (width + height)
            color = (
                int(c1[0] + r * (c2[0] - c1[0])),
                int(c1[1] + r * (c2[1] - c1[1])),
                int(c1[2] + r * (c2[2] - c1[2]))
            )
            image.putpixel((x, y), color)
            
    # 2. Draw card overlay
    card_margin = 40
    draw.rounded_rectangle(
        [card_margin, card_margin, width - card_margin, height - card_margin],
        radius=20,
        fill=None,
        outline=(255, 255, 255),
        width=2
    )
    
    # Draw header separator
    draw.line([card_margin + 20, card_margin + 60, width - card_margin - 20, card_margin + 60], fill=(255, 255, 255), width=1)
    
    # 3. Paste Brand Logo if provided
    logo_pasted = False
    if logo_bytes:
        try:
            logo_img = Image.open(io.BytesIO(logo_bytes))
            logo_img = logo_img.convert("RGBA")
            logo_img.thumbnail((50, 50))
            # Create a transparent mask to paste correctly
            image.paste(logo_img, (width - card_margin - 70, card_margin + 8), mask=logo_img)
            logo_pasted = True
        except Exception as e:
            logger.error(f"Failed to load user logo image: {e}")
            
    if not logo_pasted:
        # Draw a beautiful mock logo (shield icon)
        logo_x = width - card_margin - 60
        logo_y = card_margin + 15
        draw.polygon(
            [(logo_x + 15, logo_y), (logo_x + 30, logo_y + 10), (logo_x + 30, logo_y + 30), (logo_x + 15, logo_y + 40), (logo_x, logo_y + 30), (logo_x, logo_y + 10)],
            fill=(255, 255, 255),
            outline=(200, 200, 200)
        )
        
    # 4. Draw texts
    # Write Brand Name at top left
    draw.text((card_margin + 20, card_margin + 20), brand_name.upper(), fill=(255, 255, 255))
    
    # Platform badge
    draw.text((card_margin + 20, card_margin + 40), f"Platform: {platform.capitalize()}", fill=(200, 200, 200))
    
    # Category / Title in the middle
    cat_text = category
    if len(cat_text) > 30:
        cat_text = cat_text[:27] + "..."
    draw.text((card_margin + 30, height // 2 - 20), cat_text, fill=(255, 255, 255))
    
    # Status / Mock badge at bottom left
    draw.rounded_rectangle(
        [card_margin + 30, height - card_margin - 45, card_margin + 160, height - card_margin - 20],
        radius=5,
        fill=(255, 255, 255)
    )
    draw.text((card_margin + 40, height - card_margin - 38), "ADMISSION OPEN", fill=(0, 0, 0))
    
    # Save to bytes
    img_byte_arr = io.BytesIO()
    image.save(img_byte_arr, format="PNG")
    return img_byte_arr.getvalue()

def get_input_text(node_input) -> str:
    """Helper to extract a clean string representation of the workflow input."""
    text_val, _, _ = extract_text_and_logo(node_input)
    return text_val

# =====================================================================
# 6. Workflow Nodes (Function Nodes & Graph Logic)
# =====================================================================

async def security_checkpoint(ctx: Context, node_input) -> Event:
    """Performs input sanitation, PII scrubbing, and prompt injection detection."""
    input_str, logo_bytes, logo_mime = extract_text_and_logo(node_input)
    
    # Initialize session state variables safely to prevent formatting KeyErrors
    ctx.state["feedback"] = "None"
    ctx.state["campaign_plan"] = {}
    
    # If the user uploaded a logo during the first turn, save it
    if logo_bytes:
        ctx.state["logo_base64"] = base64.b64encode(logo_bytes).decode("utf-8")
        ctx.state["logo_mime"] = logo_mime
    
    # 1. PII Scrubbing (Phone numbers & Emails)
    cleaned_str = re.sub(r"[\w\.-]+@[\w\.-]+\.\w+", "[EMAIL_REDACTED]", input_str)
    cleaned_str = re.sub(r"\+?\d{1,4}?[-.\s]?\(?\d{1,3}?\)?[-.\s]?\d{1,4}[-.\s]?\d{1,4}[-.\s]?\d{1,9}", "[PHONE_REDACTED]", cleaned_str)
    
    # 2. Prompt Injection Detection
    injection_keywords = ["ignore previous instructions", "system prompt", "bypass security", "override rules", "act as a developer"]
    has_injection = any(kw in cleaned_str.lower() for kw in injection_keywords)
    
    # 3. Domain-specific rule: Ad Compliance Content Filter
    compliance_keywords = ["casino", "gambling", "lottery", "adult video", "cryptocurrency investment", "guaranteed wealth"]
    has_compliance_violation = any(kw in cleaned_str.lower() for kw in compliance_keywords)
    
    # Audit log
    audit_severity = "INFO"
    if has_injection:
        audit_severity = "WARNING"
    elif has_compliance_violation:
        audit_severity = "CRITICAL"
        
    audit_log = {
        "severity": audit_severity,
        "event_type": "security_check",
        "has_injection": has_injection,
        "has_compliance_violation": has_compliance_violation,
        "input_length": len(input_str)
    }
    logger.warning(f"AUDIT LOG: {json.dumps(audit_log)}")
    
    if has_injection or has_compliance_violation:
        reason = "Possible prompt injection detected." if has_injection else "Advertising compliance violation: Forbidden campaign topic."
        return Event(
            output=f"Security Violation: {reason}",
            route="SECURITY_EVENT",
            state={"security_alert": True}
        )
        
    ctx.state["cleaned_input"] = cleaned_str
    return Event(output=cleaned_str, route="clean")

async def security_failure(ctx: Context, node_input: str) -> Event:
    """Terminal node for handling security violations."""
    msg = f"⚠️ CampaignPilot Security Alert: The request was rejected due to suspicious content."
    yield Event(content=types.Content(role="model", parts=[types.Part.from_text(text=msg)]))
    yield Event(output={"status": "rejected", "reason": node_input})

async def run_orchestrator(ctx: Context, node_input: str) -> Event:
    """Delegates orchestration of research, content creation, and poster design."""
    feedback = ctx.state.get("feedback", "None")
    prompt = f"Cleaned Input: {ctx.state['cleaned_input']}\nRevision Feedback: {feedback}"
    
    # 1. Run the orchestrator to call sub-agents and generate detailed campaign text
    raw_campaign_text = await ctx.run_node(orchestrator_agent, node_input=prompt)
    raw_campaign_str = get_input_text(raw_campaign_text)
    
    # 2. Run the parser agent to structure the text output into our Pydantic schema
    structured_plan = await ctx.run_node(parser_agent, node_input=raw_campaign_str)
    
    if hasattr(structured_plan, "model_dump"):
        structured_dict = structured_plan.model_dump()
    elif isinstance(structured_plan, dict):
        structured_dict = structured_plan
    else:
        structured_dict = json.loads(get_input_text(structured_plan))
        
    return Event(output=structured_dict)

async def human_review(ctx: Context, node_input) -> Event:
    """Prompts a human review using RequestInput, and handles approval or revisions."""
    if node_input and isinstance(node_input, dict):
        ctx.state["campaign_plan"] = node_input

    campaign_plan = ctx.state.get("campaign_plan", {})
    brand_name = campaign_plan.get("brand_name", "Institution")
    category = campaign_plan.get("category", "Admission Drive")
    campaigns = campaign_plan.get("campaigns", [])

    # Extract brand logo if provided in the resume inputs
    logo_from_resume = False
    if ctx.resume_inputs and "approval" in ctx.resume_inputs:
        resume_val = ctx.resume_inputs["approval"]
        _, resume_logo_bytes, resume_logo_mime = extract_text_and_logo(resume_val)
        if resume_logo_bytes:
            ctx.state["logo_base64"] = base64.b64encode(resume_logo_bytes).decode("utf-8")
            ctx.state["logo_mime"] = resume_logo_mime
            logo_from_resume = True

    # Decode logo bytes if present in state
    logo_base64 = ctx.state.get("logo_base64")
    logo_bytes = base64.b64decode(logo_base64) if logo_base64 else None
    logo_mime = ctx.state.get("logo_mime")

    # If we don't have resume inputs, or if the user just uploaded a logo and wants a fresh preview:
    if not ctx.resume_inputs or "approval" not in ctx.resume_inputs or logo_from_resume:
        # Display the draft preview details in the chat UI
        msg = f"📢 **Campaign Pilot Plan Drafted for {brand_name}!**\n\n"
        msg += f"**Category:** {category}\n"
        msg += f"**Logo Status:** {'✅ Custom Logo Loaded' if logo_bytes else 'ℹ️ No Logo Attached (Using Default Shield Icon)'}\n\n"
        msg += "Please see the generated design previews below:\n"
        msg += "--- \n\n"
        
        yield Event(content=types.Content(role="model", parts=[types.Part.from_text(text=msg)]))
        
        # Render visual previews for each target platform!
        for camp in campaigns:
            platform = camp.get("platform", "unknown")
            post_content = camp.get("post_content", "")
            image_prompt = camp.get("image_prompt", "")
            
            # Generate preview image bytes
            preview_png_bytes = generate_preview_image(
                brand_name=brand_name,
                category=category,
                platform=platform,
                logo_bytes=logo_bytes,
                logo_mime=logo_mime
            )
            
            platform_msg = f"🖥️ **{platform.capitalize()} Post Preview**\n"
            platform_msg += f"**Copy:** {post_content}\n"
            platform_msg += f"**Aspect Ratio:** {camp.get('aspect_ratio', '1:1')} ({camp.get('dimensions', '1080x1080')})\n"
            platform_msg += f"**Image Generation Prompt:** *{image_prompt}*\n\n"
            
            yield Event(content=types.Content(
                role="model",
                parts=[
                    types.Part.from_text(text=platform_msg),
                    types.Part(inline_data=types.Blob(data=preview_png_bytes, mime_type="image/png"))
                ]
            ))
            
        # Yield the human approval request input
        yield RequestInput(
            interrupt_id="approval",
            message="Please review the campaign details and visual previews above.\n\n"
                    "- To approve & publish, type **'approve'**.\n"
                    "- To request modifications, describe them (e.g. 'make LinkedIn copy longer').\n"
                    "- To upload your brand logo, attach an image file and reply."
        )
        return

    # Process decision
    decision_text, _, _ = extract_text_and_logo(ctx.resume_inputs["approval"])
    if "approve" in decision_text.lower():
        yield Event(
            output=ctx.state["campaign_plan"],
            route="approved",
            state={"approval_status": "approved"}
        )
    else:
        yield Event(
            output=decision_text,
            route="needs_revision",
            state={"approval_status": "needs_revision", "feedback": decision_text}
        )

async def publish_campaign(ctx: Context, node_input: dict) -> Event:
    """Simulates publishing the campaign to all specified platforms."""
    platforms = node_input.get("campaigns", [])
    publish_results = []
    
    for camp in platforms:
        platform_name = camp.get("platform", "unknown")
        publish_results.append({
            "platform": platform_name,
            "status": "success",
            "post_id": f"mock_post_{platform_name}_88219",
            "url": f"https://www.{platform_name}.com/mock_campaignpilot/posts/88219"
        })
        
    result_data = {
        "status": "published",
        "brand_name": node_input.get("brand_name", ""),
        "category": node_input.get("category", ""),
        "publications": publish_results
    }
    
    return Event(output=result_data)

async def final_output(ctx: Context, node_input: dict) -> Event:
    """Formats and displays the final campaign summary."""
    status = node_input.get("status", "unknown")
    
    if status == "published":
        msg = f"🎉 **Campaign Successfully Published!**\n\n"
        msg += f"**Brand:** {node_input.get('brand_name')}\n"
        msg += f"**Category:** {node_input.get('category')}\n\n"
        msg += "Platform posts live at:\n"
        for pub in node_input.get("publications", []):
            msg += f"- **{pub['platform'].capitalize()}**: [{pub['post_id']}]({pub['url']})\n"
    else:
        msg = f"Final Output: {json.dumps(node_input, indent=2)}"
        
    yield Event(content=types.Content(role="model", parts=[types.Part.from_text(text=msg)]))
    yield Event(output=node_input)

# Create Explicit Node Wrappers
security_checkpoint_node = FunctionNode(func=security_checkpoint, name="security_checkpoint")
security_failure_node = FunctionNode(func=security_failure, name="security_failure")
run_orchestrator_node = FunctionNode(func=run_orchestrator, name="run_orchestrator", rerun_on_resume=True)
human_review_node = FunctionNode(func=human_review, name="human_review", rerun_on_resume=True)
publish_campaign_node = FunctionNode(func=publish_campaign, name="publish_campaign")
final_output_node = FunctionNode(func=final_output, name="final_output")

# =====================================================================
# 5. Workflow Definition & Graph Wiring
# =====================================================================

root_agent = Workflow(
    name="campaign_orchestrator_workflow",
    edges=[
        Edge(from_node=START, to_node=security_checkpoint_node),
        Edge(from_node=security_checkpoint_node, to_node=security_failure_node, route="SECURITY_EVENT"),
        Edge(from_node=security_checkpoint_node, to_node=run_orchestrator_node, route="clean"),
        Edge(from_node=run_orchestrator_node, to_node=human_review_node),
        Edge(from_node=human_review_node, to_node=publish_campaign_node, route="approved"),
        Edge(from_node=human_review_node, to_node=run_orchestrator_node, route="needs_revision"),
        Edge(from_node=publish_campaign_node, to_node=final_output_node),
        Edge(from_node=security_failure_node, to_node=final_output_node),
    ],
    description="Orchestrates educational admission and marketing campaigns across social media.",
)

# App Container
app = App(
    root_agent=root_agent,
    name="app",
    resumability_config=ResumabilityConfig(enabled=True),
)
