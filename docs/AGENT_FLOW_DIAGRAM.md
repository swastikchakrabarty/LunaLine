# Luna Line — Multi-Agent LangGraph & Decision Flow

See rendered diagram: [AGENT_FLOW_DIAGRAM.svg](file:///home/jiniii/Desktop/LunaLine/docs/AGENT_FLOW_DIAGRAM.svg)

```mermaid
flowchart TD
    Start(["POST /api/v1/calls/start or /respond"]) --> Guard{"Customer do_not_call=true?"}
    Guard -->|"Yes"| Block409["409 Conflict (Automated Call Blocked)"]
    Guard -->|"No"| Entry["Entry Router (CallGraphState)"]

    Entry -->|"awaiting_dtmf"| Calling["Calling Agent (EN / HI / Hinglish)"]
    Entry -->|"detail_collection"| Detail["Detail Agent (Asia/Kolkata -> UTC)"]

    Calling -->|"Press 1 / 3"| Detail
    Calling -->|"Press 2"| Decision["Decision Agent (Deterministic Rule Engine)"]
    Calling -->|"No Answer / Retries > 2 / Opt-Out"| Decision
    Calling -->|"Invalid Key (e.g. 7) <= 2"| Clarify["Prompt Retry (Max 2)"]
    Calling -->|"FAQ Question"| Rag["RAG FAQ Node (SyntheticFaqRetriever)"]

    Detail -->|"All 3 Details Clear"| Decision
    Detail -->|"Burning Smell / Urgent Hazard"| Decision
    Detail -->|"Changed Mind (Not Home)"| Decision
    Detail -->|"Model Error / Timeout / Clarify Limit"| Decision
    Detail -->|"Vague Time ('after lunch, maybe')"| ClarifyDetail["Focused Follow-up (Max 3)"]
    Detail -->|"FAQ / Pricing Inquiry"| Rag

    Rag -->|"Cited FAQ Answer"| ReturnStage["Restore prior_stage & prior_intent"]
    Rag -->|"Repair Cost Abstain / Prompt Injection / Fail"| Decision

    Decision --> PG[("PostgreSQL Transaction + GiST / Handoffs / Decisions")]
    Decision --> Mongo[("MongoDB Idempotent Upsert + Retry Fallback")]
```

