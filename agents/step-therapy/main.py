"""Step Therapy Hosted Agent — GLP-1 prior-treatment verification."""

import os
from pathlib import Path

from agent_framework import Agent, SkillsProvider
from agent_framework.foundry import FoundryChatClient
from agent_framework_foundry_hosting import ResponsesHostServer
from azure.identity import (
    AzureDeveloperCliCredential,
    ChainedTokenCredential,
    DefaultAzureCredential,
    ManagedIdentityCredential,
)
from dotenv import load_dotenv

from schemas import StepTherapyResult

load_dotenv(override=True)


def main() -> None:
    _explicit_conn = os.environ.get("OTEL_CONNECTION_STRING") or os.environ.get(
        "APPLICATION_INSIGHTS_CONNECTION_STRING"
    )
    _platform_conn = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "")
    if "InstrumentationKey=" not in _platform_conn:
        if _explicit_conn:
            os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] = _explicit_conn
        else:
            os.environ.pop("APPLICATIONINSIGHTS_CONNECTION_STRING", None)
    if os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        from agent_framework.observability import enable_instrumentation
        enable_instrumentation(
            enable_sensitive_data=os.environ.get(
                "ENABLE_OTEL_SENSITIVE_DATA", "false"
            ).lower()
            == "true",
        )

    skills_provider = SkillsProvider.from_paths(
        str(Path(__file__).parent / "skills")
    )

    project_endpoint = os.environ.get(
        "FOUNDRY_PROJECT_ENDPOINT"
    ) or os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    model = os.environ.get(
        "MODEL_DEPLOYMENT_NAME"
    ) or os.environ["AZURE_OPENAI_DEPLOYMENT_NAME"]

    _client_id = os.environ.get("AZURE_CLIENT_ID")
    if _client_id:
        credential = ChainedTokenCredential(
            ManagedIdentityCredential(client_id=_client_id),
            AzureDeveloperCliCredential(
                tenant_id=os.environ.get("AZURE_TENANT_ID"),
                process_timeout=60,
            ),
        )
    else:
        credential = DefaultAzureCredential()

    chat_client = FoundryChatClient(
        project_endpoint=project_endpoint,
        model=model,
        credential=credential,
        allow_preview=True,
    )

    agent = Agent(
        client=chat_client,
        name="step-therapy-agent",
        id="step-therapy-agent",
        instructions=(
            "You are a Step Therapy Agent for GLP-1 prior authorization. "
            "Use your step-therapy-review skill to score Policy Graph step "
            "requirements against documented prior trials. Cite criterion_id. "
            "Do not make final approve/deny/submit decisions."
        ),
        tools=[],
        context_providers=[skills_provider],
        default_options={"response_format": StepTherapyResult, "store": False},
    )

    ResponsesHostServer(agent).run()


if __name__ == "__main__":
    main()
