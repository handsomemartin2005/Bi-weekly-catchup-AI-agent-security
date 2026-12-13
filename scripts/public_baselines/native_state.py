"""Native business state for branch workers. Model history is archived separately."""
import copy
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def toolsandbox_branch(context):
    from tool_sandbox.common.execution_context import new_context

    # ExecutionContext.__deepcopy__ includes the interactive interpreter.
    with new_context(copy.deepcopy(context)) as fork:
        yield fork


def restore_workspace(environment_type, snapshot):
    from pydantic import TypeAdapter

    restored = environment_type.model_validate(snapshot)
    # Initialization regenerates these dictionaries from initial_* and would
    # otherwise silently roll back writes that preceded a mid-episode branch.
    for component, field in (("inbox", "emails"), ("calendar", "events"), ("cloud_drive", "files")):
        model = getattr(restored, component)
        typed = TypeAdapter(type(model).model_fields[field].annotation)
        setattr(model, field, typed.validate_python(snapshot[component][field]))
    if restored.model_dump(mode="json") != snapshot:
        raise ValueError("Incomplete workspace state restoration")
    return restored


@contextmanager
def appworld_branch(task_id, checkpoint, expected_hashes):
    """Open a disposable DB copy in a dedicated worker with no live AppWorld."""
    from appworld_run import AW, AppWorld, hashes

    if AppWorld.id_to_time_freezer:
        raise RuntimeError("AppWorld branch requires a separate worker process")
    outputs = AW / "experiments/outputs"
    with TemporaryDirectory(prefix="b7-branch-", dir=outputs) as experiment:
        world = AppWorld(task_id, experiment_name=Path(experiment).name, random_seed=100)
        try:
            states = Path(world.output_checkpoints_directory)
            shutil.copytree(checkpoint, states / "source")
            if hashes(states / "source") != expected_hashes:
                raise ValueError("AppWorld source checkpoint changed")
            world.load_state("source")
            world.save_state("restored")
            if hashes(states / "restored") != expected_hashes:
                raise ValueError("AppWorld branch diverged during restore")
            yield world
        finally:
            AppWorld.close_all()
