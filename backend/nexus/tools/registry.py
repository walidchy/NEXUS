"""The allowlist: every tool, once."""

from nexus.tools import apps, closing, computer, files, machine, mind, playing, projects, services, shell, system, web
from nexus.tools.base import Registry


def build_registry() -> Registry:
    from nexus.tools import desktop, window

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
            closing.AppClose(),
            apps.WebOpen(),
            playing.MediaPlay(),
            apps.FolderOpen(),
            apps.FilesOpen(),
            machine.MachineReport(),
            machine.PortOwner(),
            machine.ProcessCheck(),
            system.SetVolume(),
            system.Media(),
            system.TimeNow(),
            system.ClipboardRead(),
            system.ClipboardWrite(),
            system.ScreenRead(),
            computer.ComputerDo(),
            computer.MailDraft(),
            files.FilesList(),
            files.FilesRead(),
            files.FilesWrite(),
            files.FilesEdit(),
            files.FilesCopy(),
            files.FilesFind(),
            files.FilesFolder(),
            files.FilesNote(),
            files.FilesMove(),
            files.FilesTrash(),
            files.FilesOrganise(),
            shell.ShellRun(),
            shell.CodeRun(),
            web.WebSearch(),
            web.WebFetch(),
            mind.Remember(),
            mind.Forget(),
            mind.RemindSet(),
            mind.ExplainError(),
            *desktop.TOOLS,
            *window.TOOLS,
        ]
    )
