"""Verify omarchy-agent config loading, provider request builders, and stream delta parsers."""
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import unittest

PROJECT = Path(__file__).resolve().parents[1]
AGENT_PATH = PROJECT / 'overlay/usr/local/bin/omarchy-agent'


def load_agent():
    loader = importlib.machinery.SourceFileLoader('omarchy_agent', str(AGENT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class TestAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agent = load_agent()

    def test_default_config_profiles(self):
        cfg_path = PROJECT / 'overlay/home/tablet/.config/omarchy/agents.json'
        cfg = self.agent.load_config(cfg_path)
        for name in ('openai', 'anthropic', 'gemini', 'openrouter', 'ollama-local', 'remote-devbox'):
            self.assertIn(name, cfg['profiles'])

    def test_build_request_openai(self):
        profile = {'provider': 'openai', 'endpoint': 'https://api.openai.com/v1/chat/completions', 'model': 'gpt-4o-mini'}
        url, headers, body = self.agent.build_request(profile, [{'role': 'user', 'content': 'hi'}], 'sk-test')
        self.assertEqual(url, profile['endpoint'])
        self.assertEqual(headers['Authorization'], 'Bearer sk-test')
        self.assertTrue(body['stream'])
        self.assertEqual(body['model'], 'gpt-4o-mini')

    def test_build_request_anthropic(self):
        profile = {'provider': 'anthropic', 'endpoint': 'https://api.anthropic.com/v1/messages', 'model': 'claude-sonnet-4'}
        msgs = [{'role': 'system', 'content': 'sys'}, {'role': 'user', 'content': 'hi'}]
        _, headers, body = self.agent.build_request(profile, msgs, 'sk-ant')
        self.assertEqual(headers['x-api-key'], 'sk-ant')
        self.assertEqual(body['system'], 'sys')
        self.assertEqual(body['messages'], [{'role': 'user', 'content': 'hi'}])

    def test_build_request_gemini(self):
        profile = {
            'provider': 'gemini',
            'endpoint': 'https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse',
            'model': 'gemini-2.5-flash',
        }
        msgs = [{'role': 'system', 'content': 'be brief'}, {'role': 'user', 'content': 'hi'}]
        url, _, body = self.agent.build_request(profile, msgs, 'gem-key')
        self.assertIn('gemini-2.5-flash:streamGenerateContent', url)
        self.assertIn('key=gem-key', url)
        self.assertEqual(body['systemInstruction']['parts'][0]['text'], 'be brief')
        self.assertEqual(body['contents'][0]['role'], 'user')

    def test_build_request_ollama(self):
        profile = {'provider': 'ollama', 'endpoint': 'http://127.0.0.1:11434/api/chat', 'model': 'qwen2.5-coder:3b'}
        url, _, body = self.agent.build_request(profile, [{'role': 'user', 'content': 'hi'}])
        self.assertEqual(url, profile['endpoint'])
        self.assertTrue(body['stream'])

    def test_parse_stream_lines(self):
        self.assertEqual(
            self.agent.parse_stream_line('openai', 'data: ' + json.dumps({'choices': [{'delta': {'content': 'Hel'}}]})),
            'Hel',
        )
        self.assertEqual(self.agent.parse_stream_line('openai', 'data: [DONE]'), '')
        self.assertEqual(
            self.agent.parse_stream_line('anthropic', 'data: ' + json.dumps({'type': 'content_block_delta', 'delta': {'text': 'lo'}})),
            'lo',
        )
        self.assertEqual(
            self.agent.parse_stream_line('gemini', 'data: ' + json.dumps({'candidates': [{'content': {'parts': [{'text': '!'}]}}]})),
            '!',
        )
        self.assertEqual(
            self.agent.parse_stream_line('ollama', json.dumps({'message': {'content': 'ok'}})),
            'ok',
        )


if __name__ == '__main__':
    unittest.main()
