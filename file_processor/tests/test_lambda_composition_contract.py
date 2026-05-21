import json
import subprocess
import sys

from file_processor.contracts.record_processor import RecordProcessorProtocol
from file_processor.services.router_service import RouterService
from file_processor.services.worker_service import WorkerService


def _run_import_probe(module: str, extra_env: dict[str, str] | None = None) -> dict:
	code = f"""
import importlib, json, os, sys
for key, value in {extra_env or {}}.items():
    os.environ[key] = value
try:
    importlib.import_module('{module}')
    ok = True
    error = None
except Exception as exc:
    ok = False
    error = f"{{type(exc).__name__}}: {{exc}}"
print(json.dumps({{
    'ok': ok,
    'error': error,
    'loaded': {{name: name in sys.modules for name in ['fastapi', 'starlette', 'redis', 'fitz', 'docx', 'openai', 'llama_parse']}},
}}))
"""
	result = subprocess.run([sys.executable, "-c", code], text=True, capture_output=True, check=True)
	return json.loads(result.stdout.strip().splitlines()[-1])


def test_router_container_import_does_not_load_worker_parser_or_embedder_modules():
	probe = _run_import_probe("file_processor.lambdas.router.container")

	assert probe["ok"] is True
	assert probe["loaded"]["redis"] is False
	assert probe["loaded"]["fitz"] is False
	assert probe["loaded"]["docx"] is False
	assert probe["loaded"]["openai"] is False
	assert probe["loaded"]["llama_parse"] is False


def test_router_and_worker_services_satisfy_record_processor_contract():
	assert isinstance(RouterService.__new__(RouterService), RecordProcessorProtocol)
	assert isinstance(WorkerService.__new__(WorkerService), RecordProcessorProtocol)


def test_worker_handler_import_uses_new_composition_root_and_keeps_web_deps_out():
	probe = _run_import_probe(
		"file_processor.lambdas.worker.handler",
		{
			"ENVIRONMENT": "prod",
			"S3_DOCUMENTS_BUCKET": "documents",
			"EMBEDDING_PROVIDER": "bedrock",
			"EMBEDDING_DIMENSIONS": "1024",
			"REQUIRED_EMBEDDING_PROVIDER": "bedrock",
			"REQUIRED_EMBEDDING_MODEL": "amazon.titan-embed-text-v2:0",
			"REQUIRED_EMBEDDING_DIMENSIONS": "1024",
			"PARSER_PROVIDER": "basic_text",
			"ALLOWED_PARSER_PROVIDERS": "basic_text",
			"MONGODB_URI": "mongodb://localhost:27017",
		},
	)

	assert probe["ok"] is True
	assert probe["loaded"]["redis"] is False
	assert probe["loaded"]["openai"] is False
	assert probe["loaded"]["llama_parse"] is False


def test_lambda_containers_import_when_web_dependencies_are_absent():
	code = """
import builtins, importlib
orig = builtins.__import__
def blocked(name, globals=None, locals=None, fromlist=(), level=0):
    if name.startswith('fastapi') or name.startswith('starlette'):
        raise ImportError(name)
    return orig(name, globals, locals, fromlist, level)
builtins.__import__ = blocked
importlib.import_module('file_processor.lambdas.router.container')
print('ok')
"""
	result = subprocess.run([sys.executable, "-c", code], text=True, capture_output=True, check=True)
	assert result.stdout.strip() == "ok"
