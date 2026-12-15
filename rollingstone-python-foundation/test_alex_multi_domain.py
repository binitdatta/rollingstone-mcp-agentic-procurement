"""Offline orchestration tests; no credentials, network or LLM requests."""
import json
from types import SimpleNamespace
import unittest
from alex_multi_domain import DOMAINS, ToolRegistry, reason

class FakeSession:
    def __init__(self, domain):
        self.domain = domain
        self.calls = []
    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return SimpleNamespace(structuredContent={'success': True, 'data': {'items': [], 'totalElements': 0}}, isError=False)

class FakeClaude:
    def __init__(self, calls):
        self.calls = calls
        self.rounds = 0
    def create_message(self, *, messages, system_prompt, tools):
        self.rounds += 1
        if self.rounds == 1:
            blocks = [{'type': 'tool_use', 'id': f'tool-{i}', 'name': name, 'input': args}
                      for i, (name, args) in enumerate(self.calls)]
            return SimpleNamespace(stop_reason='tool_use', requires_tool_execution=True,
                tool_calls=blocks, to_assistant_message=lambda: {'role': 'assistant', 'content': blocks})
        assert messages[-1]['role'] == 'user'
        results = messages[-1]['content']
        assert len(results) == len(self.calls)
        assert all(r['tool_use_id'] == f'tool-{i}' for i,r in enumerate(results))
        return SimpleNamespace(stop_reason='end_turn', requires_tool_execution=False, text='Test answer')

def registered():
    registry = ToolRegistry()
    for domain, (_, names) in DOMAINS.items():
        registry.register(domain, FakeSession(domain), [SimpleNamespace(name=n, description=n,
            inputSchema={'type': 'object'}) for n in sorted(names)])
    return registry

class RegistryTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_domains_and_denial(self):
        r = registered()
        self.assertEqual(len(r.tools), 39)
        for name, domain in r.routes.items():
            actual, content, error = await r.call(name, {})
            self.assertEqual(actual, domain)
            self.assertFalse(error)
            self.assertTrue(json.loads(content)['success'])
            self.assertEqual(r.sessions[domain].calls[-1][0], name)
        before = sum(len(s.calls) for s in r.sessions.values())
        self.assertTrue((await r.call('create_purchase_order', {}))[2])
        self.assertTrue((await r.call('list_suppliers', []))[2])
        self.assertEqual(sum(len(s.calls) for s in r.sessions.values()), before)

    async def test_missing_tools_fail_closed(self):
        r = ToolRegistry()
        with self.assertRaises(RuntimeError):
            r.register('supplier', FakeSession('supplier'), [])
        self.assertEqual(r.routes, {})

    async def test_extra_tools_not_exposed(self):
        r = ToolRegistry()
        r.register('supplier', FakeSession('supplier'), [SimpleNamespace(name=n, description=n,
            inputSchema={'type':'object'}) for n in ['list_suppliers','create_purchase_order']])
        self.assertEqual(set(r.routes), {'list_suppliers'})

    async def test_reasoning_and_routing(self):
        r = registered()
        calls = [('list_suppliers', {}), ('get_replenishment_candidates', {'size': 1}),
                 ('list_open_purchase_order_lines', {'size': 1}), ('list_open_inbound_lines', {'size': 1})]
        result = await reason(FakeClaude(calls), r, 'Test question')
        self.assertEqual(result.answer, 'Test answer')
        self.assertEqual(result.llm_calls, 2)
        self.assertEqual(result.tool_calls, 4)
        self.assertEqual(result.successful_domains, set(DOMAINS))
        for name,args in calls:
            self.assertIn((name,args), r.sessions[r.routes[name]].calls)

    async def test_unauthorized_llm_call(self):
        r = registered()
        result = await reason(FakeClaude([('create_purchase_order', {})]), r, 'Test question')
        self.assertFalse(result.successful_domains)
        self.assertFalse(result.tool_history[0]['success'])
        self.assertTrue(all(not s.calls for s in r.sessions.values()))

if __name__ == '__main__':
    unittest.main()
