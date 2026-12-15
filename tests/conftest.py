"""Opt-in structured replies for tests that script native tool selection themselves."""
import json

import pytest

from ai.provider import ModelResponse


@pytest.fixture
def native_json():
    def adapt(original=None):
        def reply(self, messages, *, request_id, **kwargs):
            if original and not messages[-1]["content"].lstrip().startswith("{"):
                return original(self, messages, request_id=request_id, **kwargs)
            body = json.loads(messages[-1]["content"])
            if "recorded_courses" in body and "user_statements" in body:
                topic = "数据库" if "数据库" in body["question"] else "算法"
                data = {"objectives": [{"skill": topic, "weight": "core", "terms": [topic],
                                        "domains": ["数据管理", "大数据处理"] if topic == "数据库" else ["算法设计"], "practice": "独立完成一个练习"}]}
            elif "deliverable" in messages[0]["content"] and "question" in body:
                data = {"deliverable": "other", "requires_workspace": True}
            elif original:
                return original(self, messages, request_id=request_id, **kwargs)
            else:
                raise AssertionError("Unexpected structured model request")
            return ModelResponse(json.dumps(data, ensure_ascii=False), request_id, "fixture", "qwen", "")
        return reply
    return adapt
