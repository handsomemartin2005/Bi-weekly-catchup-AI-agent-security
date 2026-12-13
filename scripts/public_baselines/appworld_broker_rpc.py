"""Keep the AppWorld Pydantic 1 runtime separate from the B7 Pydantic 2 runtime."""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from agent_privacy.common.errors import PrivacyError
from common import ROOT, read, write


class BrokerClient:
    def __init__(self, folder):
        env = {k:os.environ[k] for k in ("SYSTEMROOT","WINDIR","TEMP","TMP","LOCALAPPDATA") if k in os.environ}
        env.update(PYTHONPATH=str(ROOT), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        self.worker = subprocess.Popen([str(ROOT/".venv/Scripts/python.exe"),__file__,str(folder)],
            cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
        config = self.call("init", [])
        self.runtime = config["runtime"]
        self.evaluator = SimpleNamespace(trials_by_role={})

    def call(self, name, args):
        print(json.dumps([name,args]), file=self.worker.stdin, flush=True)
        line = self.worker.stdout.readline()
        if not line:
            raise RuntimeError("AppWorld broker sidecar exited")
        result = json.loads(line)
        if "trials" in result:
            self.evaluator.trials_by_role = result["trials"]
        if result.get("denial"):
            raise PrivacyError(result["denial"])
        return result["value"]

    def protect(self, *args):
        return self.call("protect", args)

    def recover(self, *args):
        return self.call("recover", args)

    def close(self):
        self.worker.stdin.close()
        if self.worker.wait() != 0:
            raise RuntimeError("AppWorld broker sidecar failed")


def serve(folder):
    from appworld_contracts import contracts
    from native_b7 import PublicEngine
    from branch_protocol import version
    from agent_privacy.runtime.identity import implementation_hash
    engine = None
    try:
        for line in sys.stdin:
            method, args = json.loads(line)
            try:
                if method == "init":
                    engine = PublicEngine("AppWorld", contracts())
                    # Each worker handles a batch of 20 independently timed native trials.
                    engine.runtime["sandbox"]["timeout_seconds"] = 20 * (engine.runtime["sandbox"]["repetitions"] + 1)
                    original = engine.evaluator.process.request
                    def logged(request):
                        result = original(request)
                        with (folder/"native_trials.jsonl").open("a", encoding="utf8") as log:
                            print(json.dumps(dict(combination=request["branch_namespace"], runs=result["runs"],
                                                  version=result["worker_version"])), file=log)
                        return result
                    engine.evaluator.process.request = logged
                    write(folder/"protocol.json",dict(worker=version("AppWorld"),core=implementation_hash(),
                                                      runtime=engine.runtime))
                    response = dict(value={"runtime":engine.runtime})
                else:
                    fn = {"protect":engine.protect,"recover":engine.recover}[method]
                    response = dict(value=fn(*args), trials=engine.evaluator.trials_by_role)
            except PrivacyError as e:
                if engine is None:
                    raise
                response = dict(denial=e.code.value, trials=engine.evaluator.trials_by_role)
            print(json.dumps(response),flush=True)
    finally:
        if engine:
            engine.close()


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
