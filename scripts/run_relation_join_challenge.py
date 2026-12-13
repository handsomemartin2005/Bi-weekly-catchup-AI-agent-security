"""Late selection between two tool receipts, with graph and flat metadata baselines."""
import argparse
import copy
import json
from pathlib import Path
from uuid import uuid4

from agent_privacy.experiments.factorial import CELLS
from agent_privacy.experiments.variants import StudyEngine
from agent_privacy.graph.matching import similarity
from agent_privacy.runtime.support import fingerprint,wire
from agent_privacy.workflow.kernel import MockEnvironment,synthetic_fixture


TASKS = {
    'quote_in_native_currency': ('commerce','/order/amount_cents',['/order/currency'],'alpha'),
    'dispatch_coordinate_pair': ('travel','/location/latitude',['/location/longitude'],'beta'),
    'audit_original_zoned_time': ('calendar','/event/start_utc',['/event/timezone'],'alpha'),
    'reply_address_only': ('messaging','/message/reply_to',[],'beta'),
    'event_title_only': ('calendar','/event/title',[],'beta'),
}


def episode(engine, case, method):
    domain, anchor, required, selected = TASKS[case]
    mission = uuid4()
    spec = engine._specs(mission)[domain+'.lookup']
    fixture = synthetic_fixture(domain,17)
    fixture['records']['beta'] = copy.deepcopy(synthetic_fixture(domain,841)['records']['alpha'])
    if domain=='commerce':
        fixture['records']['beta']['currency'] = 'EUR'
    if domain=='calendar':
        fixture['records']['beta'].update(title='Another appointment',timezone='Europe/Paris',start_utc='2026-12-03T09:00:00Z')
    env = MockEnvironment(fixture)
    receipts = {}
    facts = []
    for key in ('alpha','beta'):
        raw = env.invoke(spec.identity.name,{'lookup_key':key},key)
        captured = engine.capture.capture(mission,key,spec,wire(raw))
        result = engine.matcher.match(engine.services.context('graph',mission),captured.normalized,captured.contract,engine.graph,captured.detections)
        nodes = {item.field_id:item.graph_node_id for item in result.matched_fields}
        receipts[key] = {field.source_path:(nodes[field.field_id],captured.contract.canonical_names[field.field_id],
                                          fingerprint(engine.store.value(engine.services.context('sandbox',mission),field.value_ref)))
                         for field in captured.normalized.field_registry.fields}
        facts.append(raw)
    fields = receipts[selected]
    anchor_node, role, _ = fields[anchor]
    chosen = {anchor}
    if method=='flat_groups':
        for group in spec.groups:
            if anchor in group:
                chosen.update(group)
    elif method=='lexical':
        chosen.update(path for path,(_,other,_) in fields.items()
                      if similarity(role,other)>=engine.runtime['graph']['semantic_threshold'])
    else:
        neighbors = {edge.target_node_id for edge in engine.graph.edges
                     if edge.source_node_id==anchor_node and edge.relation=='MUST_CO_OCCUR_WITH' and edge.status=='DECLARED'}
        chosen.update(path for path,(node,_,_) in fields.items() if node in neighbors)
    from agent_privacy.runtime.support import pointer_get
    expected = {path:fingerprint(pointer_get(facts[('alpha','beta').index(selected)],path)) for path in [anchor,*required]}
    delivered = {path:fields[path][2] for path in chosen}
    return dict(case=case,method=method,source_calls=env.state['tool_state']['call_count'],selected_receipt=selected,
                input_hash=fingerprint([facts,anchor,selected]),received_paths=sorted(chosen),expected_paths=sorted(expected),
                correct=delivered==expected,extra_fields=len(chosen-expected.keys()),missing_fields=len(expected.keys()-chosen))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    root = Path(__file__).resolve().parents[1]
    (args.output/'manifest.json').write_bytes(wire(dict(split='development',cases=TASKS,
        instructions='Read both records. For the selected receipt return the anchor and its required companion fields only.',
        script_hash=fingerprint(Path(__file__).read_text(encoding='utf-8')))))
    with (args.output/'episodes.jsonl').open('x',encoding='utf-8') as stream:
        for method in (*CELLS,'lexical','flat_groups'):
            with StudyEngine(root,CELLS.get(method,CELLS['A'])) as engine:
                for case in TASKS:
                    print(json.dumps(episode(engine,case,method)),file=stream,flush=True)


if __name__=='__main__':
    main()
