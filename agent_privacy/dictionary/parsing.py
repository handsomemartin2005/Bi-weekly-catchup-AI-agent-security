"""Bounded safe YAML/JSON-subset parsing with duplicate and alias rejection."""
from __future__ import annotations

import json
import math
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field
from yaml.events import AliasEvent

from agent_privacy.common.errors import ErrorCode, PrivacyError


class ParserLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    max_file_bytes: int = Field(ge=1)
    max_total_bytes: int = Field(ge=1)
    max_depth: int = Field(ge=1)
    max_nodes: int = Field(ge=1)


def _json_domain(value: Any, *, depth: int, limits: ParserLimits, count: list[int]) -> None:
    count[0] += 1
    if depth > limits.max_depth or count[0] > limits.max_nodes:
        raise PrivacyError(ErrorCode.PARSER_LIMIT_EXCEEDED)
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float) and math.isfinite(value):
        return
    if isinstance(value, list):
        for item in value:
            _json_domain(item, depth=depth + 1, limits=limits, count=count)
        return
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        for item in value.values():
            _json_domain(item, depth=depth + 1, limits=limits, count=count)
        return
    raise PrivacyError(ErrorCode.STRUCTURED_DATA_INVALID)


def parse_structured(payload: bytes, limits: ParserLimits) -> dict[str, Any]:
    if len(payload) > limits.max_file_bytes:
        raise PrivacyError(ErrorCode.PARSER_LIMIT_EXCEEDED)
    try:
        text = payload.decode("utf-8")

        class BoundedLoader(yaml.SafeLoader):
            def __init__(self, stream):
                super().__init__(stream)
                self.depth = 0
                self.nodes_seen = 0

            def compose_node(self, parent, index):
                if self.check_event(AliasEvent):
                    raise PrivacyError(ErrorCode.YAML_ALIAS_FORBIDDEN)
                self.depth += 1
                self.nodes_seen += 1
                if self.depth > limits.max_depth or self.nodes_seen > limits.max_nodes:
                    raise PrivacyError(ErrorCode.PARSER_LIMIT_EXCEEDED)
                try:
                    return super().compose_node(parent, index)
                finally:
                    self.depth -= 1

            def construct_mapping(self, node, deep=False):
                mapping = {}
                for key_node, value_node in node.value:
                    key = self.construct_object(key_node, deep=deep)
                    if not isinstance(key, str):
                        raise PrivacyError(ErrorCode.STRUCTURED_DATA_INVALID)
                    if key in mapping:
                        raise PrivacyError(ErrorCode.DUPLICATE_KEY)
                    mapping[key] = self.construct_object(value_node, deep=deep)
                return mapping

        result = yaml.load(text, Loader=BoundedLoader)
        _json_domain(result, depth=0, limits=limits, count=[0])
        if not isinstance(result, dict):
            raise PrivacyError(ErrorCode.STRUCTURED_DATA_INVALID)
        return result
    except PrivacyError:
        raise
    except (UnicodeError, yaml.YAMLError, RecursionError, ValueError, TypeError):
        raise PrivacyError(ErrorCode.STRUCTURED_DATA_INVALID) from None


def canonical_json(value: Any) -> str:
    """A JSON wire representation, without implicit datetime/coercion fallbacks."""
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError):
        raise PrivacyError(ErrorCode.STRUCTURED_DATA_INVALID) from None
