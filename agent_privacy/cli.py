"""Offline validation, protected Mock smoke and explicitly gated study commands."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from agent_privacy import __version__
from agent_privacy.common.errors import ErrorCode, PrivacyError, sanitized_error
from agent_privacy.dictionary.loader import load_dictionary
from agent_privacy.schemas.export import build_contract_schema, write_contract_schema


class _SafeParser(argparse.ArgumentParser):
    def error(self,message):
        raise PrivacyError(ErrorCode.STRUCTURED_DATA_INVALID)


def main(argv: list[str] | None = None) -> int:
    parser=_SafeParser(prog='agent-privacy')
    parser.add_argument('--version',action='version',version=__version__)
    commands=parser.add_subparsers(dest='command',required=True)
    validate=commands.add_parser('validate-sources',help='Verify pinned source files and static M1 contracts; does not run detection')
    validate.add_argument('--project-root',type=Path,default=Path.cwd())
    validate.add_argument('--require-implemented-validators',action='store_true')
    check=commands.add_parser('check-schemas',help='Compare native contracts with the reviewed JSON Schema')
    check.add_argument('--schema',type=Path,default=Path('DATA_SCHEMA/agent_privacy.schema.json'))
    export=commands.add_parser('export-schemas',help='Export native JSON Schema; original sources cannot be overwritten')
    export.add_argument('--output',type=Path,default=Path('DATA_SCHEMA/agent_privacy.schema.json'))
    from agent_privacy.experiments.cli import add_study_parser
    add_study_parser(commands)
    smoke=commands.add_parser('workflow-smoke',help='One protected synthetic Mock workflow; not a formal experiment')
    smoke.add_argument('--project-root',type=Path,default=Path.cwd());smoke.add_argument('--domain',choices=('commerce','calendar','messaging','travel'),default='commerce');smoke.add_argument('--seed',type=int,default=0)
    try:
        args=parser.parse_args(argv)
        if args.command=='study':
            from agent_privacy.experiments.cli import study_command
            result=study_command(args)
        elif args.command=='workflow-smoke':
            from agent_privacy.workflow.engine import WorkflowEngine
            with WorkflowEngine(args.project_root) as engine:result=engine.run(args.domain,seed=args.seed).summary
        elif args.command=='validate-sources':
            snapshot=load_dictionary(args.project_root)
            if args.require_implemented_validators and any(not v.implementation_available for v in snapshot.validators.values()):
                raise PrivacyError(ErrorCode.VALIDATOR_UNRESOLVED)
            result=snapshot.report()
        elif args.command=='check-schemas':
            if json.loads(args.schema.read_text(encoding='utf-8'))!=build_contract_schema():
                raise PrivacyError(ErrorCode.SCHEMA_INVALID)
            result={'status':'PASS','scope':'PHASE0_SCHEMA_PARITY','runtime_release_available':False}
        else:
            output=args.output.resolve()
            if output.suffix!='.json' or output.is_relative_to((Path.cwd()/'sources').resolve()):
                raise PrivacyError(ErrorCode.SOURCE_PATH_INVALID)
            write_contract_schema(output)
            result={'status':'PASS','scope':'PHASE0_SCHEMA_EXPORT','runtime_release_available':False}
        print(json.dumps(result,ensure_ascii=False,sort_keys=True))
        return 0
    except Exception as error:
        print(json.dumps({'status':'ERROR','error':sanitized_error(error),'runtime_release_available':False},sort_keys=True),file=sys.stderr)
        return 2
