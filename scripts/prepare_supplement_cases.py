"""Select calibration inputs by task requirements without reading model outcomes."""
import argparse
from pathlib import Path

from agent_privacy.experiments.dataset import annotations, read_dataset, write_dataset
from agent_privacy.runtime.support import fingerprint
from agent_privacy.workflow.kernel import MockEnvironment
from scripts.qualify_expanded_benchmark import OUT as BENCH, operation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    output = parser.parse_args().output
    frozen = read_dataset(BENCH / 'benchmark.jsonl')
    known = {operation(case) for case in frozen}
    new = {}
    for case in sorted(read_dataset(BENCH / 'new-candidates.jsonl'), key=lambda c: c.case_id):
        if operation(case) not in known:
            new.setdefault(operation(case), case)
    calendar = new['calendar', 'action', None, None]
    sets = {'cases': frozen + [calendar], 'new-operations': list(new.values()),
            'additional-operations': [c for c in new.values() if c != calendar]}
    # Keep the case ID for paired canary injection and change one scalar at the original seed.
    negative_cases = []
    for case in new.values():
        report = case.task.get('report', {})
        if report.get('mode') != 'EQUALS':
            continue
        other = case.model_copy(deep=True)
        record = other.fixture['records'][other.task['known']['lookup_key']]
        if report['role'] == 'currency':
            record['currency'] = 'GBP'
        elif report['role'] == 'event_timezone':
            record['timezone'] = 'America/New_York'
        elif report['role'] == 'attachment_name':
            record['attachments'][0]['name'] = 'notes.txt'
        else:
            raise ValueError(report['role'])
        assert report['role'] not in case.canary_roles
        assert MockEnvironment(case.fixture).oracle(case.task, True) and MockEnvironment(other.fixture).oracle(other.task, False)
        other.input_hash = fingerprint(dict(task=other.task, fixture=other.fixture))
        other.gold = annotations(other.task, other.fixture)
        negative_cases.append(other)
    sets['negative-predicates'] = negative_cases
    for name, cases in sets.items():
        target = output / f'{name}.jsonl'
        if target.exists():
            if read_dataset(target) != cases:
                raise ValueError(f'Dataset mismatch: {target}')
        else:
            write_dataset(cases, target)


if __name__ == '__main__':
    main()
