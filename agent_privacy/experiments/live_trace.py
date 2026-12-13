"""Local, value-free observations from the protected workflow."""
import json
import copy
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5


def atomic_json(path, value):
    temporary = path.with_name(str(uuid4())+'.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)


class LiveTrace:
    def __init__(self, directory, mission, graph, domain, method, task, seed, gold=None):
        self.root = Path(directory)
        self.root.mkdir(parents=True, exist_ok=True)
        self.file = self.root/(str(mission)+'.jsonl')
        self.step = 0
        destination = self.root/(graph.content_hash+'.graph.json')
        if not destination.exists():
            nodes = {}
            for node in graph.nodes:
                label = node.canonical_key
                if node.node_type=='SchemaField':
                    meta=json.loads(label)
                    label=meta['direction']+' '+meta['path']
                nodes[str(node.node_id)]=[node.node_type,label]
            edges=[[str(edge.source_node_id),edge.relation,str(edge.target_node_id),edge.status] for edge in graph.edges]
            atomic_json(destination,dict(nodes=nodes,edges=edges))
        self.reference = None if gold is None else {item.path:item for item in gold}
        self.emit('start', domain=domain, method=method, task=task['task_id'], seed=seed, graph=graph.content_hash,
                  workflow=[step['tool'] for step in task['steps']], report_role=(task.get('report') or {}).get('role'),
                  lookup_reference=None if gold is None else [dict(path=item.path,role=item.role,necessity=item.necessity) for item in gold])

    def emit(self, event, **data):
        with self.file.open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(dict(event=event,step=self.step,time=datetime.now(timezone.utc).isoformat(),**data),ensure_ascii=False)+'\n')

    def decision(self, engine, base, registry, captured, task, state, costs, telemetry):
        self.step+=1
        matches={item.field_id:item for item in base.graph_match.matched_fields}
        dependencies={node.dependency_node_id:node.node_type for node in base.necessity.dependency_nodes}
        action_names=[step['tool'] for step in task['steps'][state['step_index']:]]+['完成任务']
        for action,name in zip(base.task.pending_actions,action_names):
            for parameter in action.parameter_field_ids:
                key='parameter:'+str(action.action_id)+':'+parameter
                dependencies[uuid5(NAMESPACE_URL,'agent-privacy/dependency/'+key)]=name+' · '+parameter
        fields={}
        tool=captured.contract.core.contract.tool.name
        lookup_reference=self.reference if self.step==1 and tool==task['domain']+'.lookup' else None
        for item in base.necessity.items:
            for field in item.field_ids:
                match=matches[field]
                source_path=registry.fields[field].source_path
                expected=lookup_reference.get(source_path) if lookup_reference is not None else None
                fields[str(field)]=dict(role=captured.contract.canonical_names.get(field,'UNKNOWN'),node=str(match.graph_node_id) if match.graph_node_id else None,
                    path=source_path,expected=expected.necessity if expected else None,
                    match=match.match_method,status=item.status,reason=[entry.kind for entry in item.evidence],
                    paths=[[dependencies[node] for node in path] for path in item.downstream_paths])
        without = engine.cost_model.assess(registry,captured.detections,known=base.known) if telemetry else costs
        baseline={entry.candidate_id:entry.cost.privacy_score for entry in without.costs}
        actual={entry.candidate_id:entry.cost.privacy_score for entry in costs.costs}
        candidates={str(entry.candidate_id):dict(kind=entry.kind,fields=list(map(str,entry.field_ids)),cost=actual[entry.candidate_id],base=baseline[entry.candidate_id],
                    parameters=entry.transformation_parameters.model_dump(mode='json',exclude={'kind'})) for entry in registry.core.candidates}
        self.emit('decision',tool=captured.contract.core.contract.tool.name,fields=fields,candidates=candidates,
                  canary=self.counts(telemetry) if telemetry else None)

    @staticmethod
    def counts(summary):
        return dict(direct=summary.direct_exposure,transformed=summary.transformed_exposure,downstream=summary.downstream_propagation,behavior=summary.behavioral_dependence)

    def compare_canary(self,engine,actual,captured,registry,analysis,costs,base,task,state,forced,telemetry):
        baseline=actual
        mode='NO_SIGNAL' if telemetry is None else 'FIXED_CONTINUATION' if forced else 'COST_REPLAY'
        if mode=='COST_REPLAY':
            shadow=copy.copy(engine.solver)
            shadow.observer=None
            baseline=shadow.proposals(captured,registry,analysis,engine.cost_model.assess(registry,captured.detections,known=base.known),
                method=engine._proposal_method,candidate_filter=engine._candidate_filter(task,state,captured,analysis))
        before={str(combo.combination_id):list(map(str,combo.candidate_ids)) for combo in baseline}
        after={str(combo.combination_id) for combo in actual}
        self.emit('comparison',mode=mode,removed={key:before[key] for key in sorted(before.keys()-after)},
                  retained=sorted(before.keys()&after),added=sorted(after-before.keys()))


def start_trace(engine,mission,task,seed,method,gold=None):
    directory=os.environ.get('AGENT_PRIVACY_LIVE_DIR')
    if directory:
        engine.live=LiveTrace(directory,mission,engine.graph,task['domain'],method,task,seed,gold)
