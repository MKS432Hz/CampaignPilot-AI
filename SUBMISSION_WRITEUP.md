# CampaignPilot AI — Submission Write-Up

## Problem Statement
Educational institutions often struggle to manage multi-platform marketing and admission campaigns. Creating content, adapting text styles, resizing banner designs, and ensuring brand consistency across platforms like Instagram, LinkedIn, Facebook, and WhatsApp requires significant manual effort and coordination. Moreover, marketing teams need guardrails to prevent unsafe topics or prompt injections from affecting automated systems, alongside human approval checkpoints before posts go live.

## Solution Architecture
CampaignPilot AI solves this through a secure, structured multi-agent graph workflow.

```mermaid
graph TD
    START[START] --> SC[Security Checkpoint]
    SC -- "SECURITY_EVENT" --> SF[Security Failure]
    SC -- "clean" --> ORCH[Marketing Orchestrator]
    
    subgraph Multi-Agent Delegation
        ORCH -->|AgentTool| RA[Research Agent]
        ORCH -->|AgentTool| WA[Content Writer Agent]
        ORCH -->|AgentTool| DA[Graphic Designer Agent]
    end
    
    subgraph Model Context Protocol
        WA -->|MCP| MS[MCP Server]
        DA -->|MCP| MS[MCP Server]
    end
    
    ORCH --> PARSE[Campaign Parser Node]
    PARSE --> HR{Human Review}
    
    HR -- "needs_revision" --> ORCH
    HR -- "approved" --> PUB[Publish Campaign]
    
    PUB --> FO[Final Output]
    SF --> FO
    FO --> END[END]
```

## Concepts Used & File References

1. **ADK 2.0 Workflows**: Graph-based topology built using `FunctionNode` and explicit `Edge` connectors in [app/agent.py](file:///d:/adk-workspace/campaignpilot-ai/app/agent.py).
2. **LlmAgents**:
   - `research_agent` in [app/agent.py](file:///d:/adk-workspace/campaignpilot-ai/app/agent.py#L48-L58)
   - `content_writer_agent` in [app/agent.py](file:///d:/adk-workspace/campaignpilot-ai/app/agent.py#L60-L75)
   - `graphic_designer_agent` in [app/agent.py](file:///d:/adk-workspace/campaignpilot-ai/app/agent.py#L77-L86)
   - `campaign_parser` in [app/agent.py](file:///d:/adk-workspace/campaignpilot-ai/app/agent.py#L115-L129)
3. **AgentTool**: Used to wrap the sub-agents for delegation by the `marketing_orchestrator` in [app/agent.py](file:///d:/adk-workspace/campaignpilot-ai/app/agent.py#L107-L113).
4. **MCP Server**: Implemented standard stdio Model Context Protocol in [app/mcp_server.py](file:///d:/adk-workspace/campaignpilot-ai/app/mcp_server.py). Connected using `McpToolset` in [app/agent.py](file:///d:/adk-workspace/campaignpilot-ai/app/agent.py#L38-L44).
5. **Security Checkpoint**: Implemented in [app/agent.py](file:///d:/adk-workspace/campaignpilot-ai/app/agent.py#L147-L197).
6. **Agents CLI**: Project bootstrapped and run using `agents-cli` cli tooling.

## Security Design
- **PII Scrubbing**: Cleans phone numbers and email credentials out of campaign briefs to protect personal identifiers.
- **Prompt Injection Detection**: Blocks standard injection instructions (e.g., `ignore previous instructions`) and halts execution immediately.
- **Ad Compliance Content Filter**: Prevents the generation of out-of-policy campaigns (gambling, adult content, quick wealth scams) which violate ad network guidelines and university standards.
- **Structured JSON Audit Logs**: Emits unified severity warning alerts directly to standard error for infrastructure monitoring.

## MCP Server Design
The MCP server exposes three tools to assist the writer and designer:
- `render_poster_dimensions`: Fetches aspect ratios (e.g., 1:1, 16:9), safe-zones, and recommended resolutions for each platform.
- `simulate_social_publish`: Simulates publishing draft posts and image prompts.
- `get_social_analytics`: Simulates fetching views, CTR, likes, and click tracking metrics for live post IDs.

## HITL (Human-in-the-Loop) Flow
Marketing campaigns require compliance reviews. The workflow implements a `human_review` node using the `RequestInput` Primitive:
- The graph drafts the complete platform campaign.
- It pauses execution and waits for human input.
- The human reviewer inspects the copies and design briefs.
- Typing `approve` publishes the campaign; typing any other feedback triggers a loop routing back to the orchestrator to automatically refine drafts according to instructions.

## Demo Walkthrough
1. **Happy Path**: Submit the Shobhit University Computer Science Admission campaign brief. It passes security, researches marketing angles, drafts copies/designs, awaits and receives human approval, then outputs live simulated URLs.
2. **Security Violation**: Submit injection prompts. The checkpoint halts execution immediately at `security_failure`.
3. **Compliance Violation**: Submit a gambling/lottery campaign request. The content filter catches it and blocks the execution.

## Impact & Value Statement
CampaignPilot AI enables educational marketing teams to create compliant, brand-consistent multi-platform campaigns in seconds rather than hours. The combination of automated AI agent research, content writing, visual layout specs, and structured security checks significantly lowers administrative overhead while maintaining absolute compliance and user control.
