"""Freeze ToolSandbox's native business clock at the archived screening start."""
import datetime
import sys
from types import SimpleNamespace


def install(timestamp):
    import toolsandbox_run  # load native tools and scenario definitions
    class BusinessDatetime(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(timestamp, tz)
    clock = SimpleNamespace(**{**vars(datetime), "datetime":BusinessDatetime, "_native_business_clock":True})
    for name,module in list(sys.modules.items()):
        binding=getattr(module,"datetime",None) if name.startswith("tool_sandbox.") else None
        if binding is datetime or getattr(binding,"_native_business_clock",False):
            module.datetime = clock
