"""Preserve enumerated dictionary keys from the native tool's declared return annotation."""
from typing import Literal, get_args, get_origin, get_type_hints
from pydantic import TypeAdapter
from native_schemas import annotated, contract_map


def contracts(benchmark, tools):
    specs = contract_map(benchmark, tools)
    if benchmark != "ToolSandbox":
        return specs
    from tool_sandbox.common.execution_context import get_current_context
    functions = get_current_context().get_available_tools(scrambling_allowed=False)
    for name, spec in specs.items():
        annotation = get_type_hints(functions[name])["return"]
        if get_origin(annotation) is not dict:
            continue
        keys, value = get_args(annotation)
        names = get_args(keys)
        if get_origin(keys) is Literal and names and all(isinstance(k, str) for k in names):
            schema = TypeAdapter(value).json_schema()
            spec["output"] = annotated(dict(type="object", properties={k:schema for k in names},
                                             additionalProperties=False))
    return specs
