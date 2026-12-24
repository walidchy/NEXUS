"""The allowlist: every tool, once."""

from nexus.tools import apps, files, machine, mind, projects, services
from nexus.tools.base import Registry


def build_registry() -> Registry:
    from nexus.tools import desktop

    return Registry(
        [
            services.ServiceCheck(),
            services.ServiceStart(),
            services.ServiceStop(),
            projects.TaskStart(),
            projects.TaskCheck(),
            projects.TaskStop(),
            projects.TaskStopAll(),
            projects.TaskTest(),
            projects.ProjectOpen(),
            projects.ProjectStatus(),
            apps.AppOpen(),
            apps.WebOpen(),
            apps.FolderOpen(),
            machine.MachineReport(),
            machine.PortOwner(),
            machine.ProcessCheck(),
            machine.ProcessStop(),
            files.FilesFind(),
            files.FilesFolder(),
            files.FilesNote(),
            files.FilesMove(),
            files.FilesTrash(),
            files.FilesOrganise(),
            mind.Remember(),
            mind.Forget(),
            mind.RemindSet(),
            mind.ExplainError(),
            *desktop.TOOLS,
        ]
    )
