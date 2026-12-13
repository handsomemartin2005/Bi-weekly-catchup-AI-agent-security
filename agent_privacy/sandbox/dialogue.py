"""Bounded parent-side inference bridge for the network-denied replay worker."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.runtime.support import wire


class DialogueProcess:
    def __init__(self, settings, agent):
        self.settings=settings
        self.agent=agent
        self.calls=0

    def request(self, request):
        if request.get('replay_mode')!='MODEL_PREFIX_RESAMPLE':
            raise PrivacyError(ErrorCode.REPLAY_DIVERGED)
        body=wire(request)
        if len(body)>self.settings['max_request_bytes']:
            raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
        environment={key:os.environ[key] for key in ('SYSTEMROOT','WINDIR','COMSPEC') if key in os.environ}
        environment.update(PYTHONIOENCODING='utf-8',PYTHONDONTWRITEBYTECODE='1')
        limit=self.settings['max_output_bytes']
        with tempfile.TemporaryDirectory(prefix='phase5b-worker-') as directory:
            environment.update(TEMP=directory,TMP=directory)
            with subprocess.Popen([sys.executable,'-I','-m','agent_privacy.sandbox.worker','--model-dialogue'],cwd=directory,env=environment,
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as child:
                self.calls+=1
                deadline=threading.Timer(self.settings['timeout_seconds']+self.agent.config['timeout']*min(self.agent.config['limit'],len(request['seeds'])*self.settings['max_steps'])*2,child.kill)
                deadline.start()
                try:
                    child.stdin.write(body+b'\n')
                    child.stdin.flush()
                    for _ in range(1+len(request['seeds'])*self.settings['max_steps']):
                        line=child.stdout.readline(limit+1)
                        if not line or len(line)>limit:
                            raise PrivacyError(ErrorCode.REPLAY_DIVERGED)
                        packet=json.loads(line)
                        if packet.get('status')=='OK':
                            return packet['result']
                        if set(packet)!={'decision_state'}:
                            raise PrivacyError(ErrorCode.REPLAY_DIVERGED)
                        response=self.agent.decide(request['checkpoint']['task'],packet['decision_state'])
                        answer=wire(response)
                        if len(answer)>self.settings['max_request_bytes']:
                            raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
                        child.stdin.write(answer+b'\n')
                        child.stdin.flush()
                    raise PrivacyError(ErrorCode.REPLAY_DIVERGED)
                except (ValueError,KeyError,OSError):
                    raise PrivacyError(ErrorCode.REPLAY_DIVERGED) from None
                finally:
                    deadline.cancel()
                    child.stdout.close()
                    child.stdin.close()
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
