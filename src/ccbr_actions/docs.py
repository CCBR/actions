"""
Module for managing documentation versions.

Determine the appropriate version and alias for the documentation website
based on the latest release tag and the current hash.
"""

import warnings

import yaml

from .actions import set_output
from .versions import (
    get_current_hash,
    get_latest_release_hash,
    get_latest_release_tag,
    get_major_minor_version,
    is_ancestor,
    match_semver,
)


def is_prerelease(tag):
    """
    Check whether a release tag is a semantic versioning pre-release.

    Args:
        tag (str): The release tag, with or without a leading 'v'.

    Returns:
        bool: True if the tag has a pre-release component (e.g. `v3.0.0-alpha.1`).

    Examples:
        >>> is_prerelease("v3.0.0-alpha.1")
        True
        >>> is_prerelease("v3.0.0")
        False
    """
    semver_match = match_semver(tag.lstrip("v"), strict_semver=True)
    return bool(semver_match and semver_match.group("prerelease"))


def get_docs_version(repo, release_args="", release_tag=None, strict_semver=True):
    """
    Get correct version and alias for documentation website.

    Determines the appropriate version and alias for the
    documentation based on the latest release tag and the current hash.

    Args:
        repo (str): The name of the GitHub repository to check for releases.
        release_args (str, optional): Additional arguments to pass to the `gh release` GitHub CLI command (default is "").
        release_tag (str, optional): The tag of the release (default: None). Set this when running this code from a github release event. Only set this if the tag is currently checked out.
        strict_semver (bool): If True, the version string must match the full semantic versioning pattern. Otherwise, a relaxed format with only the major and minor components is allowed.

    Returns:
        tuple: A tuple containing:
            - docs_version (str): The major and minor version of the latest release.
            - docs_alias (str): The alias for the documentation version, e.g., "latest".

    Raises:
        ValueError: If the current commit hash is not a descendant of the latest release.

    See Also:
        [](`~ccbr_actions.docs.set_docs_version`): Sets the version and alias in the GitHub environment.

    Examples:
        >>> get_docs_version()
        ('1.0', 'latest')
    """
    latest_release_tag = get_latest_release_tag(repo=repo)
    if not latest_release_tag:
        warnings.warn("No latest release found")

    if not release_tag:
        release_tag = latest_release_tag

    # no stable release yet, or a pre-release (e.g. v3.0.0-alpha.1): deploy as dev
    if not latest_release_tag or is_prerelease(release_tag):
        return "dev", ""

    docs_version = get_major_minor_version(
        release_tag.lstrip("v"), strict_semver=strict_semver
    )

    release_hash = get_latest_release_hash(repo=repo)
    current_hash = get_current_hash()

    if release_hash == current_hash:
        docs_alias = "latest"
    elif release_tag != latest_release_tag:
        docs_alias = ""
    else:
        if not release_hash or is_ancestor(
            ancestor=release_hash, descendant=current_hash
        ):
            docs_alias = ""
            docs_version = "dev"
        else:
            raise ValueError(
                f"The current commit hash {current_hash[:7]} is not a descendent of the latest release {release_tag} {release_hash[:7]}"
            )

    if not docs_version:
        raise ValueError(
            f"The major & minor components of the version cannot be determined from the release tag: {release_tag}. Hint: does the release tag follow semantic versioning?"
        )

    return docs_version, docs_alias


def set_docs_version(
    repo, release_tag=None, strict_semver=True, environ="GITHUB_OUTPUT"
):
    """
    Set version and alias in GitHub environment variables for docs website action.

    This function retrieves the documentation version and alias using
    `get_docs_version` and sets them as environment variables in the GitHub
    Actions environment.

    Args:
        repo (str): The name of the GitHub repository to check for releases.
        release_tag (str, optional): Specific release tag to use for determining the version. Defaults to None.
        strict_semver (bool, optional): Whether to enforce strict semantic versioning. Defaults to True.

    Raises:
        ValueError: If the current commit hash is not a descendant of the latest release.

    See Also:
        [](`~ccbr_actions.docs.get_docs_version`): Retrieves the documentation version and alias.
        [](`~ccbr_actions.actions.set_output`): Sets the GitHub Actions environment variable.

    Examples:
        >>> set_docs_version()
    """
    version, alias = get_docs_version(
        repo=repo, release_tag=release_tag, strict_semver=strict_semver
    )
    set_output("VERSION", version, environ=environ)
    set_output("ALIAS", alias, environ=environ)


def parse_action_yaml(filename):
    """
    Parses a YAML file and returns its contents as a dictionary.

    Args:
        filename (str): The path to the YAML file to be parsed.

    Returns:
        dict: The contents of the YAML file as a dictionary.
    """
    with open(filename, "r") as infile:
        action = yaml.load(infile, Loader=yaml.FullLoader)
    return action


def action_markdown_desc(action_dict):
    """
    Generates a markdown formatted description for a given action.

    Args:
        action_dict (dict): A dictionary containing action details. Expected keys are:
            - "name" (str): The name of the action.
            - "description" (str): A brief description of the action.

    Returns:
        str: A markdown formatted string with the action name in bold and code format, followed by the description.
    """
    name = action_dict.get("name", "")
    description = action_dict.get("description", "")
    return f"**`{name}`** - {description}\n\n"


def action_markdown_header(action_dict):
    """
    Generates a markdown header for a given action.

    Args:
        action_dict (dict): A dictionary containing action details. Expected keys are:
            - "name" (str): The name of the action.
            - "description" (str): A brief description of the action.

    Returns:
        str: A formatted markdown string with the action's name as a header and the description as the content.
    """
    name = action_dict.get("name", "")
    description = action_dict.get("description", "")
    return f"# {name}\n\n{description}\n\n"


def action_markdown_io(action_dict):
    """
    Generates a markdown string documenting the inputs and outputs of a given action.

    Args:
        action_dict (dict): A dictionary containing the action's inputs and outputs.
            The dictionary should have the following structure:
            {
                "inputs": {
                    "input_name": {
                        "description": "Description of the input",
                        "required": bool,
                        "default": "default_value"
                    },
                    ...
                },
                "outputs": {
                    "output_name": {
                        "description": "Description of the output"
                    },
                    ...
                }
            }

    Returns:
        str: A markdown formatted string documenting the inputs and outputs of the action.
    """

    def format_description(description, continuation_indent="    "):
        """
        Preserve multiline descriptions so continuation lines remain part of
        the same markdown list item.
        """
        formatted_description = ""
        if description is not None:
            lines = str(description).splitlines()
            if lines:
                first_line = lines[0].strip()
                continuation_lines = [
                    f"{continuation_indent}{line.lstrip()}" for line in lines[1:]
                ]
                formatted_description = (
                    "\n".join([first_line] + continuation_lines)
                    if continuation_lines
                    else first_line
                )
        return formatted_description

    markdown = []
    inputs = action_dict.get("inputs", {})
    if inputs:
        markdown.append("## Inputs\n\n")
        for name, details in inputs.items():
            required = " **Required.**" if details.get("required", False) else ""
            default = (
                f" Default: `{details['default']}`."
                if details.get("default", None)
                else ""
            )
            description = format_description(details.get("description", ""))
            markdown.append(f"  - `{name}`: {description}{required}{default}")
    outputs = action_dict.get("outputs", {})
    if outputs:
        markdown.append("\n## Outputs\n\n")
        for name, details in outputs.items():
            description = format_description(details.get("description", ""))
            markdown.append(f"  - `{name}`: {description}")
    return "\n".join(markdown)
