# Architecture — HeliosHR AI Onboarding Automation

> Deliverable 1. Mermaid source renders on GitHub; rendered **PNG images** are embedded
> below each diagram (and live in [`diagrams/`](diagrams/)) so they're visible in any viewer.

## 1. System overview

```mermaid
flowchart TB
    subgraph Source["HR System of Record"]
        WD["Workday<br/>new hire goes active"]
    end

    subgraph Helios["HeliosHR Onboarding Service (containerized)"]
        TRIG["Trigger<br/>FastAPI webhook<br/>HMAC-verified"]
        WF["Workflow Engine<br/>idempotent · resumable<br/>retries + backoff"]
        AGENT["Claude Agent<br/>(orchestrator)<br/>plan · content · exceptions"]
        GOV["Governance Layer<br/>guardrails · approval gates<br/>PII redaction"]
        REG["Connector Registry<br/>(pluggable adapters)"]
        STATE[("State Store<br/>resumable")]
        AUDIT[("Audit Log<br/>append-only")]
        MCP["MCP Server<br/>governed tools for<br/>external AI clients"]
    end

    subgraph Targets["Target Systems (provisioned)"]
        OKTA["Okta<br/>identity"]
        GWS["Google Workspace<br/>mailbox"]
        SLACK["Slack<br/>messaging"]
        JIRA["Jira<br/>projects"]
        FS["FreshService<br/>ticketing + HITL"]
    end

    EXT["External AI tooling<br/>(Claude Desktop, chatops bot)"]

    WD -->|"new-hire event (JSON)"| TRIG
    TRIG --> WF
    WF -->|"build plan"| AGENT
    AGENT -->|"proposed plan + content"| GOV
    GOV -->|"screened plan"| WF
    WF -->|"execute steps"| REG
    REG --> OKTA & GWS & SLACK & JIRA & FS
    WF -.->|"persist after each step"| STATE
    WF -.->|"record every action"| AUDIT
    WF -->|"on failure / approval"| FS
    AGENT -.->|"exception decision"| WF

    EXT <-->|"MCP (bearer auth)"| MCP
    MCP --> WF
    MCP --> AUDIT

    classDef llm fill:#f9d,stroke:#c39
    classDef gov fill:#fd9,stroke:#c93
    class AGENT llm
    class GOV gov
```

![System overview](diagrams/01-system-overview.png)

**Where the LLM sits:** Claude is the **orchestrator inside the workflow**, not a
user-facing chatbot. It receives the (PII-redacted) new-hire record + role templates,
produces a *structured provisioning plan*, writes onboarding content, and decides
remediation when steps fail. It only proposes — the Governance layer screens every plan
and the Connector Registry executes. Claude never holds credentials.

**Where the MCP server lives:** alongside the service, exposing a small set of governed
tools (`plan_provisioning`, `provision_user`, `get_onboarding_status`,
`list_audit_events`, `get_role_template`). External AI clients drive onboarding through
this typed, audited surface instead of raw system credentials. MCP calls flow through the
*same* workflow + governance, so they cannot bypass guardrails or approvals.

## 2. Provisioning sequence (happy path + exceptions)

```mermaid
sequenceDiagram
    participant WD as Workday
    participant API as Trigger (FastAPI)
    participant WF as Workflow Engine
    participant AG as Claude Agent
    participant GV as Governance
    participant Cx as Connectors
    participant FS as FreshService

    WD->>API: POST /webhooks/workday/new-hire (HMAC)
    API->>WF: run(event)  [correlation_id = wf-<event_id>]
    WF->>AG: build_plan(worker)
    AG-->>WF: plan (steps, content, confidence)
    WF->>GV: screen_plan(plan)
    GV-->>WF: plan + approval flags (or BLOCK if forbidden)
    loop each step
        WF->>GV: authorize_step(step)
        alt allowed
            WF->>Cx: execute(action, params)
            Cx-->>WF: result (idempotent)
        else needs approval
            WF->>FS: open approval ticket (HITL)
        else retryable error
            WF->>AG: handle_exception()
            AG-->>WF: retry / escalate / skip
        end
    end
    WF-->>API: status + technical trace + plain-language summary
```

![Provisioning sequence](diagrams/02-provisioning-sequence.png)

## 3. Pluggability (future-proofing)

```mermaid
flowchart LR
    RT["role_templates.yaml<br/>targets a CAPABILITY"] --> REG
    REG["Connector Registry"] --> M1["Slack<br/>(messaging)"]
    REG -. "drop-in, no core change" .-> M2["WhatsApp<br/>(messaging)"]
    REG --> I1["Okta (identity)"]
    REG --> P1["Google Workspace<br/>(productivity)"]
```

![Pluggability](diagrams/03-pluggability.png)

Every connector implements one `BaseConnector` interface and registers itself with
`@register_connector`. Adding a system = one adapter class + one YAML entry. Role
templates target a **capability type** (e.g. `messaging`), so swapping Slack for WhatsApp
is configuration, not code.

## 4. Key integration points & data flow

| Edge | Direction | Protocol / Auth | Payload |
|------|-----------|-----------------|---------|
| Workday → Trigger | inbound | HTTPS webhook, HMAC-SHA256 | new-hire event JSON |
| Engine → Claude | outbound | Anthropic API, key by env | redacted record + templates → JSON plan |
| Engine → Targets | outbound | per-vendor REST, scoped tokens | create user / add groups / send DM |
| Engine ↔ State/Audit | internal | file now → redis/postgres | workflow state, audit entries |
| AI client ↔ MCP | bidirectional | MCP stdio/HTTP, bearer | tool calls |
| Engine → FreshService | outbound | REST | approval / failure tickets (HITL) |
