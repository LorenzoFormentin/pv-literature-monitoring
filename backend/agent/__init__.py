"""Agent: the LangGraph graph and its nodes, LLM and embedding providers, versioned prompts."""

import os

# Set before any LangGraph import: both are read when the libraries load.
# Nothing about runs or articles may leave for an external tracing service.
for _namespace in ("LANGSMITH", "LANGCHAIN"):
    for _name in ("TRACING", "TRACING_V2"):
        os.environ[f"{_namespace}_{_name}"] = "false"
# Checkpoints may only be read back into plain, known types.
os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
