# n8n connection values

For n8n running in Docker on the same Windows PC:
- Ollama base URL: `http://host.docker.internal:11434`
- Chat model: `fisheries-analyst`
- Embedding model: `nomic-embed-text`
- PostgreSQL host: `fisheries-postgres` (only if n8n shares the same Docker network)
- Database: `fisheries`
- Schema: `fisheries_data`
- PostgreSQL role: `fisheries_agent_ro`

Use the read-only role and grant access only to the curated agent views. Do not provide the model a general SQL execution credential. Use parameterized query templates / fixed query catalog; validate all filter values before SQL execution. If n8n is not on the same Docker network as PostgreSQL, attach it to that network; `host.docker.internal` is for reaching Windows-host Ollama, not a substitute for container-to-container PostgreSQL networking.
