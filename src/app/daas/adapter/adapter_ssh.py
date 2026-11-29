import getpass
import os
import subprocess
from dataclasses import dataclass

from app.kernel.logging import LogTarget, Loggable
from app.kernel.results import CommandResult


@dataclass
class SshAdapterConfig:
    """Config for SshAdapter"""

    # Without a host (the default) commands run on this machine: "localhost" as the user of
    # the backend is not reached over ssh but run directly
    sshuser: str = "root"
    sshhost: str = "localhost"
    sshport: int = 22
    # Seconds
    sshopt_timeout: int = 1
    sshopt_strictcheck: str = "no"
    sshopt_nohostauth: str = "yes"
    logcmd: bool = True
    logresult: bool = False


class SshAdapter(Loggable):
    """Adapter to perform ssh requests"""

    def __init__(self, cfg: SshAdapterConfig):
        Loggable.__init__(self, LogTarget.SSH)
        self.config = cfg

    def __str__(self):
        return f"{self.config}"

    def scp_upload_call(self, src: str, dst: str) -> CommandResult:
        """
        Copies files via scp and given arguments
        """
        remote_folder = os.path.dirname(dst)
        folder_cmd = f"mkdir -p {remote_folder}"
        folder_created, folder_out, folder_err = self.ssh_call(folder_cmd)
        if folder_created != 0:
            return CommandResult(folder_created, folder_out, folder_err)

        args = f"{src} {self.config.sshuser}@{self.config.sshhost}:{dst}"
        full_command = [
            "scp",
            "-o",
            f"ConnectTimeout={self.config.sshopt_timeout}",
            "-o",
            f"StrictHostKeyChecking={self.config.sshopt_strictcheck}",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            f"NoHostAuthenticationForLocalhost={self.config.sshopt_nohostauth}",
            "-o",
            "LogLevel=quiet",
            "-P",
            f"{self.config.sshport}",
            src,
            f"{self.config.sshuser}@{self.config.sshhost}:{dst}",
        ]
        try:
            process = subprocess.run(
                full_command, capture_output=True, text=True, check=True
            )
            std_out = ""
            std_err = ""
            if process.stdout is not None:
                std_out = str(process.stdout)
            if process.stderr is not None:
                std_err = str(process.stderr)
            self._print_result(args, process.returncode, std_out, std_err)
            return CommandResult(process.returncode, std_out, std_err)
        except Exception as ex:
            self._log_error(f"{str(ex)} -> {args}", 1)
            raise OSError("Ssh execution failed for unknown reason!") from ex

    def _is_local_self(self) -> bool:
        """True if the target is this host as the user running the backend"""
        return (
            self.config.sshhost in ("localhost", "127.0.0.1")
            and self.config.sshuser == getpass.getuser()
        )

    def ssh_call(self, args: str) -> CommandResult:
        """
        Spawns a process with given arguments
        """
        # No ssh to ourselves: root has no key for root@localhost
        if self._is_local_self():
            full_command = ["bash", "-c", args]
        else:
            full_command = self._ssh_command(args)
        self._log_info(f"SSHARGS: {full_command}")
        return self._run_ssh_command(args, full_command)

    def _ssh_command(self, args: str) -> list[str]:
        return [
            "ssh",
            "-o",
            f"ConnectTimeout={self.config.sshopt_timeout}",
            "-o",
            f"StrictHostKeyChecking={self.config.sshopt_strictcheck}",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            f"NoHostAuthenticationForLocalhost={self.config.sshopt_nohostauth}",
            "-o",
            "LogLevel=quiet",
            "-p",
            f"{self.config.sshport}",
            f"{self.config.sshuser}@{self.config.sshhost}",
            args,
            "&",
        ]

    def _run_ssh_command(self, args: str, full_command: list[str]) -> CommandResult:
        # pylint: disable=broad-exception-caught
        try:
            process = subprocess.run(
                full_command,
                capture_output=True,
                text=True,
                check=True,
                shell=False,
                encoding="cp850",
            )

            std_out = ""
            std_err = ""
            if process.stdout is not None:
                std_out = str(process.stdout)
            if process.stderr is not None:
                std_err = str(process.stderr)
            if std_out.endswith("\n"):
                std_out = std_out[:-1]
            if std_err.endswith("\n"):
                std_err = std_err[:-1]
            self._print_result(args, process.returncode, std_out, std_err)
            return CommandResult(process.returncode, std_out, std_err)
        except UnicodeDecodeError as exe:
            self._log_error(f"UnicodeDecodeError Exception raised: {exe}", -1)
            return CommandResult(-1, "", f"UnicodeDecodeError Exception raised: {exe}")

        except Exception as exe:
            hdr = "SSHERR"
            msg = f"{hdr:>6} {str(exe)} -> {args} {type(exe)}"
            self._log_error(msg, -1)
            return CommandResult(-1, "", f"Exception raised: {exe}")

    def _print_result(self, args, code, str_out, str_err):
        msg = ""
        if self.config.logcmd:
            msg = f"{args}"
        if self.config.logresult:
            if msg != "":
                msg += " "
            if str_out != "":
                msg += f"{msg}{str_out}"
            if str_err != "":
                msg += f"{msg}{str_err}"
        if msg != "":
            self._log_info(msg, code)
