"""Quick smoke test for programmatic tool calling components."""

import sys
sys.path.insert(0, ".")

from core.script_validator import ScriptValidator, ValidationError

v = ScriptValidator()
passed = 0
failed = 0

def test(name, fn):
    global passed, failed
    try:
        fn()
        passed += 1
        print(f"  PASS: {name}")
    except AssertionError as e:
        failed += 1
        print(f"  FAIL: {name} — {e}")
    except Exception as e:
        failed += 1
        print(f"  FAIL: {name} — {type(e).__name__}: {e}")

print("=== ScriptValidator Tests ===")

def test_safe_script():
    r = v.validate("x = 1 + 2\nresult = str(x)")
    assert r.valid, "Expected valid"
    assert r.line_count == 2
test("Safe script passes", test_safe_script)

def test_blocked_import():
    try:
        v.validate('import os\nos.system("whoami")')
        assert False, "Should have raised"
    except ValidationError:
        pass  # Expected
test("Blocked import (os)", test_blocked_import)

def test_blocked_builtin():
    try:
        v.validate('exec("print(1)")')
        assert False, "Should have raised"
    except ValidationError:
        pass
test("Blocked builtin (exec)", test_blocked_builtin)

def test_allowed_import():
    r = v.validate('import json\ndata = json.loads("{}")')
    assert r.valid
test("Allowed import (json)", test_allowed_import)

def test_class_blocked():
    try:
        v.validate("class Foo:\n    pass")
        assert False, "Should have raised"
    except ValidationError:
        pass
test("Class definition blocked", test_class_blocked)

def test_subprocess_blocked():
    try:
        v.validate('import subprocess\nsubprocess.run(["ls"])')
        assert False, "Should have raised"
    except ValidationError:
        pass
test("Blocked import (subprocess)", test_subprocess_blocked)

def test_open_blocked():
    try:
        v.validate('f = open("secret.txt")')
        assert False, "Should have raised"
    except ValidationError:
        pass
test("Blocked builtin (open)", test_open_blocked)

def test_long_script_blocked():
    code = "\n".join([f"x_{i} = {i}" for i in range(250)])
    try:
        v.validate(code)
        assert False, "Should have raised"
    except ValidationError as e:
        assert "too long" in str(e).lower()
test("Script too long (250 lines)", test_long_script_blocked)

# --- ScriptRunner test (with mock registry) ---
print("\n=== ScriptRunner Tests ===")

from core.script_runner import ScriptRunner, ScriptResult
from core.tool_proxy import ToolProxyGenerator

# Create a minimal mock registry
class MockDescriptor:
    def __init__(self, name, fn):
        self.name = name
        self.description = f"Mock tool: {name}"
        self.tier = 0  # Tier.LOW
        self.parameters = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
        self.fn = fn
    def to_schema(self):
        return {"name": self.name, "description": self.description, "parameters": self.parameters}

class MockRegistry:
    def __init__(self):
        self._registry = {
            "mock_search": MockDescriptor("mock_search", lambda query="": f"Results for: {query}"),
            "mock_write": MockDescriptor("mock_write", lambda path="", content="": f"Wrote to {path}"),
        }
        self._permission_gate = None
    def execute(self, tool_name, args):
        if tool_name not in self._registry:
            return f"Error: tool '{tool_name}' not found"
        try:
            return str(self._registry[tool_name].fn(**(args or {})))
        except Exception as e:
            return f"Error: {e}"
    def get_schemas(self, tier_limit=2):
        return [d.to_schema() for d in self._registry.values()]
    def list_tools(self):
        return sorted(self._registry.keys())

mock_reg = MockRegistry()
runner = ScriptRunner(mock_reg, timeout=10.0)

def test_basic_execution():
    result = runner.execute('result = "hello world"')
    assert result.success, f"Expected success, got: {result.error}"
    assert result.output == "hello world"
test("Basic script execution", test_basic_execution)

def test_tool_call_in_script():
    code = 'r = mock_search(query="test topic")\nresult = f"Got: {r}"'
    result = runner.execute(code)
    assert result.success, f"Expected success, got: {result.error}"
    assert "Results for: test topic" in result.output
    assert len(result.tool_calls) == 1
test("Script with tool call", test_tool_call_in_script)

def test_multi_tool_script():
    code = (
        'r1 = mock_search(query="data")\n'
        'r2 = mock_write(path="out.txt", content=r1)\n'
        'result = f"Search: {r1}, Write: {r2}"'
    )
    result = runner.execute(code)
    assert result.success, f"Expected success, got: {result.error}"
    assert len(result.tool_calls) == 2
test("Script with multiple tool calls", test_multi_tool_script)

def test_loop_in_script():
    code = (
        'items = []\n'
        'for i in range(3):\n'
        '    r = mock_search(query=f"topic {i}")\n'
        '    items.append(r)\n'
        'result = "\\n".join(items)'
    )
    result = runner.execute(code)
    assert result.success, f"Expected success, got: {result.error}"
    assert len(result.tool_calls) == 3
    assert "topic 0" in result.output
    assert "topic 2" in result.output
test("Script with loop (3 tool calls)", test_loop_in_script)

def test_blocked_script_rejected():
    code = 'import os\nos.system("whoami")\nresult = "done"'
    result = runner.execute(code)
    assert not result.success
    assert "validation" in result.error.lower() or "not allowed" in result.error.lower()
test("Blocked script rejected at validation", test_blocked_script_rejected)

def test_syntax_error_caught():
    code = 'result = "unclosed string'
    result = runner.execute(code)
    assert not result.success
    assert "syntax" in result.error.lower() or "error" in result.error.lower()
test("Syntax error caught", test_syntax_error_caught)

def test_stdout_capture():
    code = 'print("hello from stdout")'
    result = runner.execute(code)
    assert result.success
    assert "hello from stdout" in result.output
test("Stdout capture as fallback output", test_stdout_capture)

# --- ToolProxyGenerator test ---
print("\n=== ToolProxyGenerator Tests ===")

def test_stub_generation():
    gen = ToolProxyGenerator(mock_reg)
    stubs = gen.get_tool_stubs()
    assert "mock_search" in stubs
    assert "mock_write" in stubs
    assert "def " in stubs
test("Tool stub generation", test_stub_generation)

def test_namespace_generation():
    gen = ToolProxyGenerator(mock_reg)
    ns = gen.build_namespace()
    assert "mock_search" in ns
    assert callable(ns["mock_search"])
test("Namespace generation", test_namespace_generation)

# --- ScriptModeConfig Tests ---
print("\n=== ScriptModeConfig Tests ===")

from core.config import DayzeeConfig, ScriptModeConfig, load_config

def test_config_defaults():
    cfg = DayzeeConfig()
    sm = cfg.script_mode
    assert sm.enabled is True
    assert sm.timeout == 60.0
    assert sm.max_retries == 1
    assert sm.max_script_lines == 200
    assert sm.min_tool_threshold == 3
    assert sm.max_tier == 2
    assert sm.excluded_tools == []
    assert sm.generation_temperature == 0.2
test("ScriptModeConfig defaults", test_config_defaults)

def test_config_enabled_toggle():
    cfg = DayzeeConfig()
    cfg.script_mode.enabled = False
    assert cfg.script_mode.enabled is False
test("ScriptModeConfig enabled toggle", test_config_enabled_toggle)

def test_config_max_script_lines_propagation():
    """Verify max_script_lines flows through ScriptRunner to ScriptValidator."""
    runner_short = ScriptRunner(mock_reg, max_script_lines=10)
    code = "\n".join([f"x_{i} = {i}" for i in range(15)])
    result = runner_short.execute(code)
    assert not result.success
    assert "too long" in result.error.lower()
test("max_script_lines propagates to validator", test_config_max_script_lines_propagation)

# --- Pre-scan HIGH-tier tool detection ---
print("\n=== Pre-scan HIGH-tier Tool Tests ===")

from tools.registry import Tier

class MockDescriptorWithTier:
    def __init__(self, name, fn, tier):
        self.name = name
        self.description = f"Mock tool: {name}"
        self.tier = tier
        self.parameters = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
        self.fn = fn

class MockRegistryWithTiers:
    def __init__(self):
        self._registry = {
            "safe_search": MockDescriptorWithTier("safe_search", lambda query="": f"Results: {query}", Tier.LOW),
            "write_file": MockDescriptorWithTier("write_file", lambda query="": f"Wrote", Tier.MEDIUM),
            "open_app": MockDescriptorWithTier("open_app", lambda query="": "Opened", Tier.HIGH),
            "type_text": MockDescriptorWithTier("type_text", lambda query="": "Typed", Tier.HIGH),
            "self_edit": MockDescriptorWithTier("self_edit", lambda query="": "Edited", Tier.CRITICAL),
        }
        self._permission_gate = None
    def execute(self, tool_name, args):
        if tool_name not in self._registry:
            return f"Error: tool '{tool_name}' not found"
        return str(self._registry[tool_name].fn(**(args or {})))
    def list_tools(self):
        return sorted(self._registry.keys())

tiered_reg = MockRegistryWithTiers()
tiered_runner = ScriptRunner(tiered_reg, max_tier=Tier.HIGH)

def test_prescan_finds_high_tools():
    code = 'r = safe_search(query="data")\nopen_app(query="notepad")\nresult = r'
    found = tiered_runner.pre_scan_high_tier_tools(code)
    names = [t[0] for t in found]
    assert "open_app" in names
    assert "safe_search" not in names  # LOW tier — not included
test("Pre-scan finds HIGH-tier tools", test_prescan_finds_high_tools)

def test_prescan_returns_empty_for_low_only():
    code = 'r = safe_search(query="hello")\nresult = r'
    found = tiered_runner.pre_scan_high_tier_tools(code)
    assert found == []
test("Pre-scan empty for LOW-only script", test_prescan_returns_empty_for_low_only)

def test_prescan_finds_medium_tools():
    code = 'write_file(query="test")\nresult = "done"'
    found = tiered_runner.pre_scan_high_tier_tools(code)
    names = [t[0] for t in found]
    assert "write_file" in names
test("Pre-scan finds MEDIUM-tier tools", test_prescan_finds_medium_tools)

def test_prescan_excludes_critical():
    code = 'self_edit(query="hack")\nresult = "done"'
    found = tiered_runner.pre_scan_high_tier_tools(code)
    names = [t[0] for t in found]
    assert "self_edit" not in names  # CRITICAL is above max_tier
test("Pre-scan excludes CRITICAL tools", test_prescan_excludes_critical)

def test_prescan_deduplicates():
    code = (
        'open_app(query="notepad")\n'
        'open_app(query="chrome")\n'
        'result = "done"'
    )
    found = tiered_runner.pre_scan_high_tier_tools(code)
    assert len(found) == 1  # deduplicated
test("Pre-scan deduplicates same tool", test_prescan_deduplicates)

def test_prescan_syntax_error_returns_empty():
    code = 'def foo(:\nresult = "bad"'
    found = tiered_runner.pre_scan_high_tier_tools(code)
    assert found == []
test("Pre-scan returns [] on syntax error", test_prescan_syntax_error_returns_empty)

# --- PermissionGate batch confirm tests ---
print("\n=== PermissionGate Batch Confirm Tests ===")

from security.permissions import PermissionGate

gate_cfg = DayzeeConfig()

def test_batch_confirm_accept():
    """Batch confirm + pre-approved bypass."""
    confirmations = []
    def mock_confirm(prompt):
        confirmations.append(prompt)
        return True
    gate = PermissionGate(gate_cfg, confirm_fn=mock_confirm)
    result = gate.batch_confirm_tools(["open_app", "type_text"], ["HIGH", "HIGH"])
    assert result is True
    assert len(confirmations) == 1
    assert "open_app" in confirmations[0]
    # Pre-approved should now bypass check()
    assert gate.check("open_app", Tier.HIGH, {}) is True
    assert gate.check("type_text", Tier.HIGH, {}) is True
test("Batch confirm accept → pre-approved bypass", test_batch_confirm_accept)

def test_batch_confirm_deny():
    def mock_deny(prompt):
        return False
    gate = PermissionGate(gate_cfg, confirm_fn=mock_deny)
    result = gate.batch_confirm_tools(["open_app"], ["HIGH"])
    assert result is False
    # Should NOT be pre-approved
    assert gate.check("open_app", Tier.HIGH, {}) is False  # no confirm_fn that says yes
test("Batch confirm deny → not pre-approved", test_batch_confirm_deny)

def test_clear_pre_approved():
    def mock_yes(prompt):
        return True
    gate = PermissionGate(gate_cfg, confirm_fn=mock_yes)
    gate.batch_confirm_tools(["open_app"], ["HIGH"])
    assert gate.check("open_app", Tier.HIGH, {}) is True  # pre-approved
    gate.clear_pre_approved()
    # After clear, should prompt again (mock_yes → True)
    assert gate.check("open_app", Tier.HIGH, {}) is True  # still True via confirm_fn
    # But the _pre_approved_tools set should be empty
    assert len(gate._pre_approved_tools) == 0
test("clear_pre_approved empties set", test_clear_pre_approved)

def test_batch_confirm_empty_list():
    gate = PermissionGate(gate_cfg)
    result = gate.batch_confirm_tools([], [])
    assert result is True  # no tools to confirm
test("Batch confirm with empty list", test_batch_confirm_empty_list)

# --- Orchestrator _should_use_script_mode with Understanding ---
print("\n=== Orchestrator Script Mode Decision Tests ===")

from core.understand import UnderstandingResult

class MockBrain:
    """Minimal mock Brain for orchestrator tests."""
    def __init__(self):
        self.config = DayzeeConfig()
    def chat(self, *args, **kwargs):
        yield "mock response"
    def think(self, *args, **kwargs):
        yield "mock thought"
    def generate_script(self, *args, **kwargs):
        return None

class MockRoute:
    def __init__(self, mode="tools", tools=None, is_multi_step=True):
        self.mode = mode
        self.tools = tools or ["t1", "t2", "t3"]
        self.is_multi_step = is_multi_step
        self.confidence = 0.9

from core.orchestrator import Orchestrator

def test_script_mode_with_complex_understanding():
    orch = Orchestrator(DayzeeConfig(), MockBrain())
    orch._tools = mock_reg  # need tools set
    route = MockRoute(tools=["t1", "t2", "t3"])
    understanding = UnderstandingResult(
        intent="multi_step",
        complexity="complex",
        confidence=0.9,
    )
    assert orch._should_use_script_mode(route, understanding) is True
test("Script mode ON with complex understanding", test_script_mode_with_complex_understanding)

def test_script_mode_off_with_simple_understanding():
    orch = Orchestrator(DayzeeConfig(), MockBrain())
    orch._tools = mock_reg
    route = MockRoute(tools=["t1", "t2", "t3"])
    understanding = UnderstandingResult(
        intent="multi_step",
        complexity="simple",
        confidence=0.9,
    )
    assert orch._should_use_script_mode(route, understanding) is False
test("Script mode OFF with simple understanding", test_script_mode_off_with_simple_understanding)

def test_script_mode_fallback_to_tool_count():
    orch = Orchestrator(DayzeeConfig(), MockBrain())
    orch._tools = mock_reg
    route = MockRoute(tools=["t1", "t2", "t3"])
    # No understanding provided → uses tool-count fallback (>= 3)
    assert orch._should_use_script_mode(route, None) is True
test("Script mode fallback to tool count", test_script_mode_fallback_to_tool_count)

def test_script_mode_disabled_via_config():
    cfg = DayzeeConfig()
    cfg.script_mode.enabled = False
    orch = Orchestrator(cfg, MockBrain())
    orch._tools = mock_reg
    route = MockRoute(tools=["t1", "t2", "t3"])
    assert orch._should_use_script_mode(route, None) is False
test("Script mode disabled via config", test_script_mode_disabled_via_config)

def test_script_mode_low_confidence_uses_fallback():
    orch = Orchestrator(DayzeeConfig(), MockBrain())
    orch._tools = mock_reg
    route = MockRoute(tools=["t1", "t2"])  # only 2 tools
    understanding = UnderstandingResult(
        intent="multi_step",
        complexity="complex",
        confidence=0.3,  # below 0.5 threshold
    )
    # Low confidence → skips understanding → falls back to tool count → 2 < 3 → False
    assert orch._should_use_script_mode(route, understanding) is False
test("Low confidence understanding → tool count fallback", test_script_mode_low_confidence_uses_fallback)

# Summary
print(f"\n{'='*40}")
print(f"Results: {passed} passed, {failed} failed out of {passed + failed}")
if failed == 0:
    print("ALL TESTS PASSED")
else:
    print(f"SOME TESTS FAILED")
    sys.exit(1)
