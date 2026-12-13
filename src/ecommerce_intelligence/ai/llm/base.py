# ===============================================
# Configurando a base de trabalho do LLM
# ===============================================
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: Mapping[str, object]


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    name: str | None = None


@dataclass(frozen=True)
class ChatResponse:
    content: str
    tool_calls: tuple[ToolCall, ...] = ()


ToolDefinition = Mapping[str, object]


class LLMProvider(ABC):

    provider_name: str
    model: str

    @abstractmethod
    def generate(
        self,
        prompt: str,
        response_format: dict | None = None,
    ) -> str:
        pass

    @abstractmethod
    def chat(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolDefinition],
    ) -> ChatResponse:
        pass
