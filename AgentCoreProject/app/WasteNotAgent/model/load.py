"""Shared Bedrock model configuration for the MealMatch runtime."""

import os

from strands.models.bedrock import BedrockModel


def load_model() -> BedrockModel:
    """Use the runtime IAM identity and an overridable model in us-west-2."""
    return BedrockModel(
        model_id=os.environ.get("BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-4-6"),
        region_name="us-west-2",
    )
