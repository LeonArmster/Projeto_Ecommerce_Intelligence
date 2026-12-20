# ===============================================
# Configurando o provedor Ollama
# ===============================================
from collections.abc import Mapping, Sequence

from ollama import Client

from ecommerce_intelligence.ai.llm.base import (
    ChatMessage,
    ChatResponse,
    GenerationResponse,
    LLMProvider,
    ToolCall,
    ToolDefinition,
)


class OllamaProvider(LLMProvider):

    provider_name = "ollama"

    def __init__(
        self,
        model: str,
        base_url: str,
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")

        self.client = Client(
            host=self.base_url
        )

    def generate(
        self,
        prompt: str,
        response_format: dict | None = None,
    ) -> str:
        return self.generate_with_metadata(
            prompt,
            response_format=response_format,
        ).content

    def generate_with_metadata(
        self,
        prompt: str,
        response_format: dict | None = None,
    ) -> GenerationResponse:
        response = self.client.chat(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            format=response_format,
        )
        prompt_tokens = self._token_count(response, "prompt_eval_count")
        completion_tokens = self._token_count(response, "eval_count")
        return GenerationResponse(
            content=response["message"]["content"],
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

    @staticmethod
    def _token_count(response: object, name: str) -> int | None:
        value = (
            response.get(name)
            if isinstance(response, Mapping)
            else getattr(response, name, None)
        )
        return value if type(value) is int and value >= 0 else None

    def chat(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolDefinition],
    ) -> ChatResponse:
        response = self.client.chat(
            model=self.model,
            messages=[
                self._serialize_message(message)
                for message in messages
            ],
            tools=[dict(tool) for tool in tools],
            stream=False,
        )

        tool_calls = []
        for call in response.message.tool_calls or ():
            name = call.function.name
            arguments = call.function.arguments
            if not name:
                raise ValueError("Ollama returned a tool call without a name.")
            if not isinstance(arguments, Mapping):
                raise TypeError("Ollama returned tool arguments that are not an object.")

            tool_calls.append(
                ToolCall(
                    name=name,
                    arguments=dict(arguments),
                )
            )

        return ChatResponse(
            content=response.message.content or "",
            tool_calls=tuple(tool_calls),
        )

    @staticmethod
    def _serialize_message(message: ChatMessage) -> dict[str, object]:
        serialized: dict[str, object] = {
            "role": message.role,
            "content": message.content,
        }

        if message.name is not None:
            serialized["tool_name"] = message.name

        if message.tool_calls:
            serialized["tool_calls"] = [
                {
                    "function": {
                        "name": call.name,
                        "arguments": dict(call.arguments),
                    }
                }
                for call in message.tool_calls
            ]

        return serialized
