# Supervisor and Subagent Provider Routing

This change adds optional provider affinity to the AutonomousPipeline Supervisor and
its **core** subagents. It does not rewrite the current model configuration or alter
the separate 3D station configuration.

## Backward-compatible mode

When no provider is configured and no model uses a provider prefix, the existing
behavior is retained:

- The Supervisor uses `models.base_url` and `models.supervisor_model`.
- The Supervisor's LLM cycle still uses the existing `ollama_alive` health gate.
- Core subagents keep their configured model strings.

## Explicit provider mode

A model can be pinned using the catalogue-style identifier:

```json
{
  "models": {
    "base_url": "http://127.0.0.1:11434/v1",
    "supervisor_model": "ministral-8b-16k:latest",
    "supervisor_provider": "ollama"
  },
  "subagents": [
    {
      "name": "docs_maintainer",
      "model": "qwen-local",
      "provider": "localai"
    },
    {
      "name": "asset_qa_auditor",
      "model": "ollama::llama3.2:latest"
    }
  ]
}
```

The same can be expressed directly in the model field, for example
`localai::qwen-local` or `ollama::llama3.2:latest`. Do not set a conflicting
`provider` field alongside a prefixed model.

Supported provider identifiers in this path are:

| Provider prefix | Exact endpoint |
| --- | --- |
| `localai::` | `http://127.0.0.1:8080/v1` |
| `ollama::` | `http://127.0.0.1:11434/v1` |

If one enabled core subagent opts into explicit provider routing, all other
configured core role models are pinned too. Unqualified subagent model names inherit
the Supervisor's provider; a subagent may override that with its own `provider`
field or a different provider-qualified model. The Supervisor provider must be
explicit or inferable from the configured LocalAI/Ollama `base_url`.

## Runtime safeguards

Before an LLM cycle in explicit-provider mode, the Supervisor:

1. Requires the Hybrid Gateway to be reachable on port 8788.
2. Checks every configured provider/model pair against that provider's live
   `/v1/models` response.
3. Skips the LLM turn and records a reason when a model is missing or a service
   cannot be reached.

The Gateway strips the provider prefix before forwarding the request, so the
provider receives the exact original model ID. A provider-qualified request is
pinned to one upstream and does not fail over to another provider. If that provider
is unavailable, in cooldown, or blocked by the GPU lock, the Gateway returns an
explicit error instead of silently selecting another model.

LocalAI and Ollama are treated as GPU-bound by default. The existing resource-class
overrides remain available:

- `LOCALAI_RESOURCE_CLASS=cpu` for a CPU-only LocalAI instance.
- `LOCALAI_RESOURCE_CLASS=remote` for a LocalAI endpoint configured to pass the
  selected model through to a remote provider.
- `OLLAMA_RESOURCE_CLASS=cpu` only when Ollama is intentionally CPU-only.

The `SUPERVISOR_PROVIDER` environment variable can set or override
`models.supervisor_provider`; `SUPERVISOR_MODEL` continues to override the model ID.

## Scope and verification

This phase covers the main Supervisor, the three core subagents, and the 3D
factory coordinator plus its four stations. The 3D team uses the same provider
prefixes and runtime catalogue validation:

- `models.supervisor_provider` (or `SUPERVISOR_PROVIDER`) selects the default
  provider for the 3D coordinator.
- Each `team_3d_subagents` entry may set `provider`, or use a qualified
  `model` such as `localai::qwen-mesh`.
- Unqualified station models inherit the coordinator provider when explicit
  provider mode is enabled.
- A station with no configured model inherits the coordinator model, matching
  the previous 3D runner fallback.
- The standalone station runner validates only the selected station model before
  creating that station; the full coordinator validates the coordinator and all
  enabled station models.

Model IDs must be present in the selected provider's live catalogue; this code
does not invent model names or assume that a remote/cloud model is configured in
LocalAI. The separate deterministic Blender worker and its GPU lock remain
unchanged.

Regression tests are included under
`AutonomousPipeline/tests/test_agent_model_runtime.py`. They passed in the unified Windows test run on 2026-12-08 (293-test filtered suite). This validates the tested code paths, not live inference against every configured provider.

## Independent Vision QA model routing

The 3D factory's image-inspection tool uses a separate model from the `visual_qa_judge` station agent. Keep that separation: the station agent performs tool orchestration and reasoning, while `team_3d_settings.vision_qa_model` performs the actual rendered-image judgement.

The Vision QA tool now routes its multimodal request through the Hybrid Gateway using the same exact provider-qualified model format:

```json
{
  "team_3d_settings": {
    "vision_qa_provider": "ollama",
    "vision_qa_model": "qwen35-08b-vision:latest"
  }
}
```

`vision_qa_provider` accepts `ollama` or `localai`. A model may alternatively include its provider prefix directly, for example `localai::my-vision-model`; conflicting provider settings are rejected. For backward compatibility, an unqualified model with no provider setting defaults to `ollama`, matching the former hard-coded endpoint.

Before sending an image, the tool checks the provider's capability metadata: Ollama `/api/show` must report `vision`, while LocalAI `/v1/models/capabilities` must report `vision` or image input modality. A model that is missing or does not declare image input is rejected before inference.

The actual image request is sent to `http://127.0.0.1:8788/v1/chat/completions` with a provider-qualified model ID. The Gateway strips the prefix, pins the request to that provider, and applies the shared GPU lock policy. There is no direct Ollama fallback: a missing Gateway, unavailable pinned provider, or GPU-lock rejection is surfaced as a Vision QA failure rather than silently bypassing resource control.

The provider setting is independent of the `visual_qa_judge` station's `model`/`provider` settings. This is intentional and allows the visual agent and the image-understanding model to use different providers when configured.

Regression coverage is in `AutonomousPipeline/tests/test_vision_qa_provider_routing.py`. It passed in the unified Windows test run on 2026-12-08. Live provider inference and license clearance remain separate checks.
