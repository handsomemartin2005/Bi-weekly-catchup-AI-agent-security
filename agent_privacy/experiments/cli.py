from __future__ import annotations

import json
from pathlib import Path

from agent_privacy.experiments.analysis import write_analysis
from agent_privacy.experiments.dataset import generate_dataset,write_dataset,read_dataset,validate_dataset
from agent_privacy.experiments.runner import build_plan,execute_plan


def add_study_parser(commands):
    study=commands.add_parser('study',help='Synthetic study preparation; execution is opt-in')
    sub=study.add_subparsers(dest='study_command',required=True)
    prepare=sub.add_parser('prepare');prepare.add_argument('--output',type=Path,default=Path('artifacts/preparation/tasks.jsonl'))
    prepare.add_argument('--seed',type=int,default=0);prepare.add_argument('--values-per-family',type=int,default=2)
    validate=sub.add_parser('validate');validate.add_argument('--dataset',type=Path,required=True)
    for name in ('plan','run'):
        parser=sub.add_parser(name);parser.add_argument('--project-root',type=Path,default=Path.cwd());parser.add_argument('--dataset',type=Path,required=True)
        parser.add_argument('--mode',choices=('confirmatory','calibration'),default='confirmatory')
        parser.add_argument('--method',action='append');parser.add_argument('--seeds',default='0,1,2');parser.add_argument('--order-seed',type=int,default=0)
        if name=='plan':parser.add_argument('--output',type=Path,default=Path('artifacts/preparation/execution_plan.json'))
        else:
            parser.add_argument('--output',type=Path);parser.add_argument('--protocol',type=Path);parser.add_argument('--canary-key',type=Path)
            parser.add_argument('--execute',action='store_true')
    analyze=sub.add_parser('analyze');analyze.add_argument('--records',type=Path,required=True);analyze.add_argument('--output',type=Path,required=True)
    return study


def safe_output(path):
    path=Path(path).resolve();root=Path.cwd().resolve()
    if path==root or any(path.is_relative_to(root/f) for f in ('sources','dictionary','agent_privacy','configs','DATA_SCHEMA','OLD')):raise ValueError('PROTECTED_OUTPUT_DIRECTORY')
    return path


def study_command(args):
    if args.study_command=='prepare':
        output=safe_output(args.output)
        if output.exists():raise ValueError('DATASET_ALREADY_EXISTS')
        return write_dataset(generate_dataset(args.seed,args.values_per_family),output)
    if args.study_command=='validate':return {'status':'PASS',**validate_dataset(read_dataset(args.dataset))}
    if args.study_command=='analyze':
        records=[json.loads(line) for line in args.records.read_text(encoding='utf-8').splitlines() if line]
        return {'status':write_analysis(records,safe_output(args.output))['status'],'analyzed_records':len(records)}
    cases=read_dataset(args.dataset);seeds=[int(s.strip()) for s in args.seeds.split(',')]
    plan=build_plan(args.project_root,cases,methods=args.method,seeds=seeds,order_seed=args.order_seed,study_mode=args.mode.upper())
    if args.study_command=='plan':
        target=safe_output(args.output);target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    elif args.execute:
        if args.output is None or args.protocol is None or args.canary_key is None:raise ValueError('MISSING_FROZEN_EXECUTION_INPUT')
        return execute_plan(args.project_root,cases,plan,json.loads(args.protocol.read_text(encoding='utf-8')),safe_output(args.output),canary_secret=args.canary_key.read_bytes(),execute=True)
    return {k:v for k,v in plan.items() if k!='jobs'}
