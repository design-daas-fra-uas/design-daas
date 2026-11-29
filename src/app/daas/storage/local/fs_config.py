from dataclasses import dataclass


@dataclass(kw_only=True)
class FilestoreConfig:
    """Config data for Filestore"""

    folder_upload: str
    """Folder for user uploads"""

    folder_shared: str
    """Folder for shared user uploads"""

    folder_tmp: str
    """Global temp folder"""

    folder_docker: str
    """Global dockerfile folder"""

    folder_endpoint_info: str
    """JSON files describing endpoint permission groups"""

    # Folder and file names inside an instance: the instance agent uses the same ones
    folder_inst_status: str = "status"
    """Instance status folder"""

    instance_status_outfile_name: str = "cmdout.txt"
    """The filename where output is stored"""

    @classmethod
    def under(cls, data_path: str) -> "FilestoreConfig":
        """Every folder is a subfolder of the data folder (relative to src/)"""
        return cls(
            folder_tmp=f"{data_path}/tmp",
            folder_shared=f"{data_path}/shared",
            folder_upload=f"{data_path}/upload",
            folder_docker=f"{data_path}/docker",
            folder_endpoint_info=f"{data_path}/endpoint_info",
        )
