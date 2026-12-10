"""Talk to a local Ollama server (https://ollama.com). Nothing leaves the machine."""
import requests

from . import config


class LLMUnavailable(Exception):
    pass


def chat(system, user, model=None, temperature=0.2):
    model = model or config.OLLAMA_MODEL
    try:
        r = requests.post(f'{config.OLLAMA_URL}/api/chat', timeout=config.OLLAMA_TIMEOUT, json={
            'model': model,
            'stream': False,
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
            'options': {'temperature': temperature, 'num_ctx': 8192},
        })
    except requests.RequestException as e:
        raise LLMUnavailable(f'Ollama is not reachable at {config.OLLAMA_URL} ({e.__class__.__name__}). '
                             f'Start it with "ollama serve".') from e
    if r.status_code == 404:
        raise LLMUnavailable(f'Ollama has no model "{model}". Run: ollama pull {model}')
    if r.status_code != 200:
        raise LLMUnavailable(f'Ollama returned HTTP {r.status_code}: {r.text[:200]}')
    return r.json()['message']['content'].strip()


def status():
    try:
        r = requests.get(f'{config.OLLAMA_URL}/api/tags', timeout=3)
        models = [m['name'] for m in r.json().get('models', [])]
        has = any(m.split(':')[0] == config.OLLAMA_MODEL.split(':')[0] for m in models)
        return {'reachable': True, 'model': config.OLLAMA_MODEL, 'model_pulled': has, 'models': models}
    except Exception:
        return {'reachable': False, 'model': config.OLLAMA_MODEL, 'model_pulled': False, 'models': []}
