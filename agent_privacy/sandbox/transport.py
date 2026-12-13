from __future__ import annotations

import json,os,subprocess,sys,tempfile
from pathlib import Path

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import wire


class ClosedProcess:
    """Fresh bounded worker with empty credentials and enforced effect denial."""
    def __init__(self,settings):self.settings=settings;self.calls=0

    def request(self,request):
        body=wire(request)
        if len(body)>self.settings['max_request_bytes']:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
        environment={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','COMSPEC') if k in os.environ}
        environment.update(PYTHONIOENCODING='utf-8',PYTHONHASHSEED='0',PYTHONDONTWRITEBYTECODE='1')
        with tempfile.TemporaryDirectory(prefix='agent-privacy-worker-') as work:
            environment.update(TEMP=work,TMP=work)
            try:
                self.calls+=1
                result=subprocess.run([sys.executable,'-I','-m','agent_privacy.sandbox.worker'],input=body,cwd=work,env=environment,
                    capture_output=True,timeout=self.settings['timeout_seconds'])
            except subprocess.TimeoutExpired:raise PrivacyError(ErrorCode.TIMEOUT) from None
        if len(result.stdout)>self.settings['max_output_bytes'] or result.stderr or result.returncode:
            raise PrivacyError(ErrorCode.SANDBOX_SIDE_EFFECT_BLOCKED)
        try:
            parsed=json.loads(result.stdout)
            if parsed.get('status')!='OK':raise ValueError()
            return parsed['result']
        except (ValueError,KeyError):raise PrivacyError(ErrorCode.REPLAY_DIVERGED) from None


class IsolatedAgent:
    def __init__(self,settings,specs,profile):self.process=ClosedProcess(settings);self.specs=specs;self.profile=profile
    def decide(self,task,state):
        return self.process.request({'mode':'AGENT','settings':self.process.settings,'task':task,'state':state,
            'representation_specs':self.specs,'profile':self.profile})
