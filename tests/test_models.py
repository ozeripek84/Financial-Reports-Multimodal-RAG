"""Each provider is reached through its variables. A stand-in on this computer answers; nothing leaves it."""

import importlib
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from finreport import config, models

FORM = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}
CHAT, MESSAGES = "/v1/chat/completions", "/v1/messages"


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            path = self.path.partition("?")[0]
            key = self.headers["x-api-key"] or self.headers["Authorization"].removeprefix("Bearer ")
            fake.seen.append((path, key, body["model"]))
            fake.bodies.append(body)
            if path == MESSAGES:
                reply = {
                    "id": "m",
                    "type": "message",
                    "role": "assistant",
                    "model": body["model"],
                    "content": [{"type": "text", "text": fake.text}],
                    "stop_reason": "end_turn" if fake.complete else "max_tokens",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 7, "output_tokens": 3},
                }
            else:
                message = {"role": "assistant", "content": fake.text}
                end = "stop" if fake.complete else "length"
                reply = {
                    "id": "x",
                    "object": "chat.completion",
                    "created": 0,
                    "model": body["model"],
                    "choices": [{"index": 0, "finish_reason": end, "message": message}],
                    "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
                }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())

        def log_message(self, *_):
            pass

    fake = HTTPServer(("127.0.0.1", 0), Handler)
    fake.seen, fake.bodies, fake.text, fake.complete = [], [], '{"ok": true}', True
    fake.url = f"http://127.0.0.1:{fake.server_port}"
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    yield fake
    fake.shutdown()
    fake.server_close()


@pytest.fixture
def settings(monkeypatch):
    """Load the settings again as if only these variables were set (empty ones also hide the .env file)."""

    def load(**env):
        for name in ["LLM_PROVIDER", "LLM_MODEL", "OPENAI_BASE_URL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"]:
            monkeypatch.setenv(name, env.get(name, ""))
        monkeypatch.setenv("ANTHROPIC_BASE_URL", env.get("ANTHROPIC_BASE_URL", "http://127.0.0.1:9"))
        importlib.reload(config)

    yield load
    monkeypatch.undo()
    importlib.reload(config)


PROVIDERS = {
    "ollama": ({"OPENAI_BASE_URL": "{url}/v1"}, (CHAT, "none", config.LOCAL_MODEL)),
    "openai": (
        {"LLM_PROVIDER": "openai", "LLM_MODEL": "some-model", "OPENAI_BASE_URL": "{url}/v1", "OPENAI_API_KEY": "k"},
        (CHAT, "k", "some-model"),
    ),
    "anthropic": (
        {"LLM_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "k", "ANTHROPIC_BASE_URL": "{url}"},
        (MESSAGES, "k", "claude-opus-5-6"),
    ),
}


@pytest.mark.parametrize("name", PROVIDERS)
def test_question_and_picture_reach_the_provider(server, settings, name):
    env, expected = PROVIDERS[name]
    settings(**{key: text.format(url=server.url) for key, text in env.items()})
    model = models.connect()
    assert model.ask("system", "user", FORM) == ({"ok": True}, 7, 3)
    server.text = "A bar chart."
    assert model.describe(b"\x89PNG", "Describe it.") == "A bar chart."
    assert server.seen == [expected, expected]
    assert '"ok"' in json.dumps(server.bodies[0])  # the form is sent along
    assert "iVBORw" in json.dumps(server.bodies[1]) or "iVBO" in json.dumps(server.bodies[1])  # the picture too


@pytest.mark.parametrize("name", PROVIDERS)
def test_half_an_answer_is_an_error(server, settings, name):
    settings(**{key: text.format(url=server.url) for key, text in PROVIDERS[name][0].items()})
    server.complete = False
    with pytest.raises(models.ModelError):
        models.connect().ask("system", "user", FORM)
    server.complete, server.text = True, '{"ok": tr'
    with pytest.raises(models.ModelError):
        models.connect().ask("system", "user", FORM)


@pytest.mark.parametrize("env", [{"LLM_PROVIDER": "typo"}, {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "k"}])
def test_incomplete_settings_say_what_is_missing(settings, env):
    settings(**env)
    with pytest.raises(models.ModelError, match="LLM_"):
        models.connect()


def test_env_example_lists_the_shared_names_and_no_key():
    lines = (config.ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    values = dict(line.removeprefix("# ").split("=", 1) for line in lines if "=" in line)
    shared = {"LLM_PROVIDER", "LLM_MODEL", "OPENAI_BASE_URL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"}
    assert shared <= set(values) and not values["OPENAI_API_KEY"] and not values["ANTHROPIC_API_KEY"]
