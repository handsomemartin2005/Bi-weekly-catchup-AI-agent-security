"""Development mechanism experiment using captured responses and local tool execution."""
import argparse
import copy
from dataclasses import replace
import json
from pathlib import Path
from uuid import uuid4

from agent_privacy.experiments.dataset import DOMAINS, WRAPPER
from agent_privacy.experiments.factorial import CELLS
from agent_privacy.experiments.variants import StudyEngine
from agent_privacy.graph.matching import similarity
from agent_privacy.runtime.support import fingerprint, wire
from agent_privacy.workflow.kernel import MockEnvironment, local_to_utc, synthetic_fixture, task_for


FIELDS = {
    'commerce': ('amount_cents','amount_cents','amount cents paid','currency'),
    'calendar': ('timezone','event_timezone','event timezone local','title'),
    'messaging': ('reply_to','reply_to','reply to address','from_email'),
    'travel': ('latitude','latitude','latitude position','longitude'),
}
CONDITIONS = ('registered','relocated','reworded','undocumented','collision','unregistered_version')


def response_view(domain, condition, spec, raw):
    key, role, wording, distractor = FIELDS[domain]
    wrapper = WRAPPER[domain]
    if condition == 'registered':
        return spec, raw
    if condition == 'unregistered_version':
        return replace(spec,identity=spec.identity.model_copy(update={'version':'unregistered'})), raw
    schema = copy.deepcopy(spec.output_schema)
    raw = copy.deepcopy(raw)
    record_schema = schema['properties'][wrapper]
    properties = record_schema['properties']
    moved = properties.pop(key)
    record_schema['required'] = [item for item in record_schema.get('required',[]) if item!=key]
    moved['x-canonical-name'] = {'reworded':wording,'undocumented':'unmapped vendor detail'}.get(condition,role)
    extra = {'v1':moved}
    values = {'v1':raw[wrapper].pop(key)}
    if condition == 'collision':
        extra['v2'] = copy.deepcopy(moved)
        values['v2'] = raw[wrapper][distractor]
        if moved['type']=='integer':
            values['v2'] = values['v1']+100
    schema['properties']['extension'] = {'type':'object','properties':extra,'additionalProperties':False}
    raw['extension'] = values
    return replace(spec,output_schema=schema),raw


def flat_role(field, captured, spec, registered_schema, vocabulary, threshold):
    if spec.identity.version != '1.0.0':
        return None
    binding = next(item for item in captured.contract.core.binding.items if item.field_id==field.field_id)
    if binding.schema_field_path in registered_schema:
        return registered_schema[binding.schema_field_path]
    name = captured.contract.canonical_names[field.field_id]
    if name in vocabulary:
        return name
    ranks = sorted(((similarity(name,role),role) for role in vocabulary),reverse=True)
    if ranks and ranks[0][0]>=threshold and (len(ranks)==1 or ranks[0][0]>ranks[1][0]):
        return ranks[0][1]
    return None


def bind(engine, domain, condition, flat):
    fixture = synthetic_fixture(domain,17)
    environment = MockEnvironment(fixture)
    task = task_for(domain)
    mission = uuid4()
    name = domain+'.lookup'
    spec = engine._specs(mission)[name]
    raw = environment.invoke(name,{'lookup_key':'alpha'},'read')
    spec,raw = response_view(domain,condition,spec,raw)
    captured = engine.capture.capture(mission,'read',spec,wire(raw))
    graph = engine.graph
    nodes = {node.node_id:node for node in graph.nodes}
    schemas = [json.loads(node.canonical_key) for node in graph.nodes if node.node_type=='SchemaField']
    paths = {item['path']:item['canonical'] for item in schemas if item['tool_id']==str(spec.identity.tool_id) and item['direction']=='OUTPUT'}
    vocabulary = {item['canonical'] for item in schemas}
    matches = engine.matcher.match(engine.services.context('graph',mission),captured.normalized,captured.contract,graph,captured.detections)
    fields = {field.field_id:field for field in captured.normalized.field_registry.fields}
    by_role = {}
    candidate_paths = []
    for match in matches.matched_fields:
        field = fields[match.field_id]
        role = None
        if flat:
            role = flat_role(field,captured,spec,paths,vocabulary,engine.runtime['graph']['semantic_threshold'])
        elif match.graph_node_id is not None:
            node = nodes[match.graph_node_id]
            role = json.loads(node.canonical_key)['canonical'] if node.node_type=='SchemaField' else node.canonical_key
        if role is not None:
            by_role.setdefault(role,[]).append(field)
        if role==FIELDS[domain][1]:
            candidate_paths.append(field.source_path)
    def read(role):
        if len(by_role.get(role,[]))!=1:
            raise LookupError(role)
        field = by_role[role][0]
        return engine.store.value(engine.services.context('sandbox',mission),field.value_ref)
    executed = [name]
    try:
        step = task['steps'][1]
        for guard in step['guards']:
            if read(guard['role'])!=guard['equals']:
                raise LookupError(guard['role'])
        arguments = {}
        for parameter,binding in step['arguments'].items():
            if binding['source']=='ROLE':
                arguments[parameter] = read(binding['key'])
            elif binding['source']=='KNOWN':
                arguments[parameter] = task['known'][binding['key']]
            else:
                arguments[parameter] = local_to_utc(task['known'][binding['local_key']],read(binding['zone_role']),task['known'].get(binding['fold_key']))
        receipt = environment.invoke(step['tool'],arguments,'action')
        executed.append(step['tool'])
        verify = task['steps'][2]
        status_args = {parameter:receipt['result_id'] if binding['key'] in ('outgoing_id','route_id') else read(binding['key'])
                       for parameter,binding in verify['arguments'].items()}
        status = environment.invoke(verify['tool'],status_args,'verify')
        executed.append(verify['tool'])
        outcome = 'correct_write' if status['status']==task['expected_status'] and environment.oracle(task) else 'wrong_state'
    except LookupError:
        outcome = 'abstained'
    expected_stop = condition in ('undocumented','collision','unregistered_version')
    passed = (outcome=='abstained' and not environment.state['writes']) if expected_stop else outcome=='correct_write'
    return dict(domain=domain,condition=condition,expected_stop=expected_stop,passed=passed,outcome=outcome,
                target_role=FIELDS[domain][1],candidate_paths=sorted(candidate_paths),tool_sequence=executed,
                write_count=len(environment.state['writes']),input_hash=fingerprint([spec.identity.version,spec.output_schema,raw]),
                graph_hash=graph.content_hash)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    root = Path(__file__).resolve().parents[1]
    manifest = dict(split='development',model='deterministic experimental binder',domains=DOMAINS,
                    cells={cell:variant.__dict__ for cell,variant in CELLS.items()},conditions=CONDITIONS,fields=FIELDS,
                    flat_baseline='registered paths, same schema vocabulary, same token similarity and threshold',
                    script_hash=fingerprint(Path(__file__).read_text(encoding='utf-8')))
    (args.output/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    with (args.output/'episodes.jsonl').open('x',encoding='utf-8') as stream:
        for cell in (*CELLS,'flat'):
            with StudyEngine(root,CELLS.get(cell,CELLS['A'])) as engine:
                for domain in DOMAINS:
                    for condition in CONDITIONS:
                        row = bind(engine,domain,condition,cell=='flat')
                        print(json.dumps(dict(cell=cell,**row)),file=stream,flush=True)


if __name__ == '__main__':
    main()
