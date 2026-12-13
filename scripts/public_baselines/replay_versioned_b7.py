"""Replace pre-freeze pilot runs whose native worker source was under development."""
import argparse
from pathlib import Path
from unittest.mock import patch

from branch_protocol import version
from common import ROOT, read, write
from compare_run import OUT
from native_b7 import NativeProcess
from run_public_b7 import Episode, jsonl, run
from agent_privacy.runtime.identity import implementation_hash


def main(index, repeat):
    if not (index in (0,1) or (2 <= index <= 5 and repeat == 1)):
        raise ValueError("Allocation outside the pre-freeze pilot interval")
    path = OUT/str(index)/"broker"/str(repeat)/"result.json"
    archive = path.parent/"pre-freeze.json"
    if not archive.exists():
        src = read(path)
        src["superseded_reason"] = "WORKER_IMPLEMENTATION_UNFROZEN"
        write(archive, src)
    if path.exists() and read(path)["raw_directory"] == read(archive)["raw_directory"]:
        # The same complete record and raw trajectory are retained at archive.
        path.unlink()
    if path.exists():
        return
    original_init = Episode.__init__
    original_request = NativeProcess.request
    def init(episode, row, rep, folder, source):
        nonlocal episode_folder
        episode_folder = folder
        original_init(episode,row,rep,folder,source)
        write(folder/"protocol.json",dict(worker=version(row["benchmark"]),core=implementation_hash()))
    def request(process, body):
        result = original_request(process,body)
        jsonl(episode_folder/"native_trials.jsonl",dict(combination=body["branch_namespace"],runs=result["runs"],
                                                       version=result["worker_version"]))
        return result
    episode_folder = None
    with patch.object(Episode,"__init__",init),patch.object(NativeProcess,"request",request):
        run(index,repeat)

if __name__ == "__main__":
    args=argparse.ArgumentParser()
    args.add_argument("index",type=int)
    args.add_argument("repeat",type=int)
    options=args.parse_args()
    main(options.index,options.repeat)
