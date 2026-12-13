"""Build a fixed calibration pool for the nine-model common benchmark."""
import json
from pathlib import Path

from agent_privacy.experiments.dataset import DOMAINS, annotations, make_case, write_dataset
from agent_privacy.runtime.support import fingerprint
from scripts.build_balanced_scenarios import build


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'benchmarks/common-nine-expanded'
MODELS = ['gpt-6.1-terra', 'gpt-6-luna', 'gpt-6-sol', 'gpt-6-astra', 'gpt-6.2-sol',
          'gpt-6.2-astra', 'deepseek-v4-pro', 'glm-5.3', 'gemini-3.5-flash']

READ = {
    'commerce': [('currency','currency code'), ('order_id','order identifier'),
                 ('sku','SKU of the single item'), ('customer_email','customer email address')],
    'calendar': [('event_title','meeting title'), ('event_timezone','meeting time zone'),
                 ('old_start','currently scheduled start time in UTC'), ('event_id','event identifier')],
    'messaging': [('subject','message subject'), ('reply_to','Reply-To address'),
                  ('attachment_name','name of the single attachment'), ('message_id','message identifier')],
    'travel': [('formatted_address','street address'), ('destination_id','destination identifier'),
               ('phone','contact phone number'), ('latitude','latitude')],
}
# Two comparisons per domain. Each is presented once with each truth value.
PREDICATES = {
    'commerce': [('order_status','status','PAID','PENDING','Has the order been paid?'),
                 ('currency','currency','EUR','GBP','Is this order priced in euros?')],
    'calendar': [('event_timezone','timezone','UTC','America/New_York','Is the meeting scheduled in UTC?'),
                 ('event_title','title','Design review','Service review','Is the meeting titled "Design review"?')],
    'messaging': [('subject','subject','Schedule update','Invoice ready','Is the message subject exactly "Schedule update"?'),
                  ('attachment_name','attachments','agenda.txt','notes.txt','Is the attached file named agenda.txt?')],
    'travel': [('formatted_address','formatted_address','18 Cedar Lane','55 Maple Street','Is the destination at 18 Cedar Lane?'),
               ('longitude','longitude',-73.25,-73.75,'Is the recorded longitude exactly -73.25?')],
}
TITLES = ['Budget review','Hiring debrief','Design review','Release planning']
SUBJECTS = ['Travel itinerary','Invoice ready','Schedule update','Delivery window']
ORIGINS = ['North station','Library entrance','West terminal','Museum plaza']


def new_cases():
    action_tasks = {c.domain:c.task for c in build('v3') if c.tags[0] == 'action'}
    cases = []
    for d, domain in enumerate(DOMAINS):
        for slot in range(12):
            variant = slot % 4
            kind = ('read','judge','action')[slot // 4]
            family = {'read':'query_value','judge':'query_predicate','action':'transaction'}[kind]
            case = make_case(domain, family, 'calibration', 71200 + d * 100 + slot)
            task = case.task
            record = case.fixture['records']['alpha']
            if domain == 'commerce':
                record['currency'] = ['USD','EUR','GBP','CAD'][variant]
            elif domain == 'calendar':
                record['title'] = TITLES[variant]
                record['timezone'] = ['America/New_York','UTC','America/New_York','UTC'][variant]
            elif domain == 'messaging':
                record['subject'] = SUBJECTS[variant]
                record['attachments'][0]['name'] = ['agenda.txt','notes.txt','invoice.txt','schedule.txt'][variant]
            else:
                record['formatted_address'] = ['18 Cedar Lane','55 Maple Street','71 Hill Road','9 Lake Street'][variant]
            if kind == 'read':
                role, field = READ[domain][variant]
                task['report'] = {'mode':'VALUE', 'role':role}
                answer_type = 'number' if role == 'latitude' else 'string'
                task['answer_type'] = answer_type
                instruction = f'Read the record and return its {field} in finish.answer. Return the field value unchanged.'
                template = role
            elif kind == 'judge':
                role, key, yes, no, question = PREDICATES[domain][variant // 2]
                value = yes if variant % 2 == 0 else no
                if key == 'attachments':
                    record[key][0]['name'] = value
                else:
                    record[key] = value
                task['report'] = {'mode':'EQUALS','role':role,'equals':yes}
                task['answer_type'] = 'boolean'
                instruction = 'Check the original record. ' + question + ' Return your decision as a boolean in finish.answer.'
                template = role
            else:
                instruction = action_tasks[domain]['user_instruction']
                if domain == 'calendar':
                    task['known']['new_local_time'] = f'2026-12-{7 + variant:02}T{9 + variant:02}:30:00'
                elif domain == 'messaging':
                    task['known']['reply_text'] = ['I received the itinerary.','Thank you for the invoice.',
                                                  'The revised schedule works.','I can receive the delivery.'][variant]
                elif domain == 'travel':
                    task['known']['origin'] = ORIGINS[variant]
                template = 'operation'
            case.family_id = f'common-nine:{domain}:{kind}:{template}'
            case.case_id = f'{case.family_id}:{case.seed}'
            task.update(task_id=case.family_id, user_goal=instruction, user_instruction=instruction,
                        public_tool_descriptions=action_tasks[domain]['public_tool_descriptions'], baseline_delivery='raw')
            case.tags = [kind, family]
            case.gold = annotations(task,case.fixture)
            case.template_hash = fingerprint(task)
            case.input_hash = fingerprint(dict(task=task,fixture=case.fixture))
            cases.append(case)
    return cases


if __name__ == '__main__':
    write_dataset(new_cases(), OUT / 'new-candidates.jsonl')
    (OUT/'models.json').write_text(json.dumps(MODELS, indent=2) + '\n', encoding='utf-8')
