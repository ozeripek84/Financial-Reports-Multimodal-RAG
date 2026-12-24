"""One interface over three providers: a question in, an answer in a fixed JSON form out; and a picture in, text out."""

import base64
import json
import re

from . import config


class ModelError(RuntimeError):
    """The provider returned nothing usable."""


class Compatible:
    """Ollama, OpenAI, or any service or local server that speaks the same language."""

    def __init__(self) -> None:
        import openai

        local = config.LLM_PROVIDER == "ollama"
        self.client = openai.OpenAI(
            base_url=config.OPENAI_BASE_URL or ("http://127.0.0.1:11434/v1" if local else None),
            api_key="none" if local else None,  # None: from OPENAI_API_KEY
            timeout=1800 if local else 120,
        )
        # Small local models think for minutes on a processor; the task here is to look something up.
        # The limit stops a model that repeats itself: the longest right answer has about 600 tokens.
        self.options = {"reasoning_effort": "none", "temperature": 0, "max_tokens": 2000} if local else {}

    def ask(self, system: str, user: str, form: dict) -> tuple[dict, int, int]:
        reply = self.client.chat.completions.create(
            model=config.LLM_MODEL,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_schema", "json_schema": {"name": "answer", "schema": form, "strict": True}},
            **self.options,
        )
        choice = reply.choices[0]
        if choice.finish_reason != "stop" or not choice.message.content:
            raise ModelError(f"no complete answer: {choice.finish_reason}")
        return parsed(choice.message.content), reply.usage.prompt_tokens, reply.usage.completion_tokens

    def describe(self, png: bytes, task: str) -> str:
        url = f"data:image/png;base64,{base64.b64encode(png).decode()}"
        content = [{"type": "text", "text": task}, {"type": "image_url", "image_url": {"url": url}}]
        reply = self.client.chat.completions.create(
            model=config.LLM_MODEL, messages=[{"role": "user", "content": content}], **self.options
        )
        if not reply.choices[0].message.content:
            raise ModelError("no description")
        return reply.choices[0].message.content.strip()


class Claude:
    def __init__(self) -> None:
        import anthropic

        self.client = anthropic.Anthropic()

    def send(self, content, **options):
        reply = self.client.beta.messages.create(
            model=config.LLM_MODEL,
            max_tokens=8000,
            messages=[{"role": "user", "content": content}],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            **options,
        )
        if reply.stop_reason != "end_turn":
            raise ModelError(f"no complete answer: {reply.stop_reason}")
        return [block.text for block in reply.content if block.type == "text"][-1], reply.usage

    def ask(self, system: str, user: str, form: dict) -> tuple[dict, int, int]:
        text, usage = self.send(
            user, system=system, output_config={"effort": "low", "format": {"type": "json_schema", "schema": form}}
        )
        return parsed(text), usage.input_tokens, usage.output_tokens

    def describe(self, png: bytes, task: str) -> str:
        source = {"type": "base64", "media_type": "image/png", "data": base64.b64encode(png).decode()}
        return self.send([{"type": "image", "source": source}, {"type": "text", "text": task}])[0].strip()


def parsed(text: str) -> dict:
    try:
        return json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip()))
    except json.JSONDecodeError as error:
        raise ModelError(f"not JSON: {error}") from error


def connect() -> Compatible | Claude:
    providers = {"ollama": Compatible, "openai": Compatible, "anthropic": Claude}
    if config.LLM_PROVIDER not in providers:
        raise ModelError(f"LLM_PROVIDER is {config.LLM_PROVIDER!r}, expected one of {', '.join(providers)}")
    if not config.LLM_MODEL:
        raise ModelError("set LLM_MODEL to the model name of your provider")
    return providers[config.LLM_PROVIDER]()
