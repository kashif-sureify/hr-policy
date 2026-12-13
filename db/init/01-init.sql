-- Runs once on first startup. LangGraph's PostgresSaver creates its own tables via checkpointer.setup().
CREATE EXTENSION IF NOT EXISTS pgcrypto;
