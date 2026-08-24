"""Constants for the K2 agent."""

from pydantic import BaseModel

from alpha_agents.api.schemas import ArtifactType, DataExplorationPayload

ARTIFACT_SCHEMAS: dict[ArtifactType, type[BaseModel]] = {
    ArtifactType.DATA_EXPLORATION: DataExplorationPayload,
}

MAX_TOOL_ITERATIONS = 15
MAX_ARTIFACT_INDEX_ENTRIES = 30
SUMMARIZE_THRESHOLD = 7
RECENT_MESSAGES_KEEP = 6

# Note: K2 RPM is 30, 1 minute reset window
K2_RPM_WAIT_SECONDS = 10
K2_RPM_MAX_RETRIES = 3
