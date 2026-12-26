FROM python:3.12-slim

LABEL io.modelcontextprotocol.server.name="io.github.R7lab/substack-radar" \
      org.opencontainers.image.title="Substack-Radar MCP Server" \
      org.opencontainers.image.description="Zero-key Substack newsletter archives, cleaned Markdown, 35 category leaderboards & global post/Note search MCP server" \
      org.opencontainers.image.url="https://r7ai.xyz/substack" \
      org.opencontainers.image.source="https://github.com/R7lab/substack-radar" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY LICENSE substack_engine.py substack_radar.py /app/

RUN useradd --system --no-create-home --uid 10001 appuser && \
    chown -R 10001:10001 /app

USER 10001:10001

ENTRYPOINT ["python3", "substack_radar.py", "--stdio"]
CMD []
