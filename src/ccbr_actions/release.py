"""
Helpers for drafting releases and cleaning up after releases are published.
"""

import json
import os
import re
import shlex
import warnings
from pathlib import Path
from urllib.parse import quote

import yaml
from ccbr_tools.shell import shell_run

from .actions import set_output, trigger_workflow
from .citation import update_citation, write_citation
from .util import path_resolve, precommit_run, repo_base
from .versions import (
    check_version_increments_by_one,
    get_current_hash,
    match_semver,
)

AUTO_FORMAT_WORKFLOW = "auto-format.yml"


def is_r_package(description_filepath="DESCRIPTION"):
    """
    Detect whether this repository appears to be an R package.

    Args:
        description_filepath (str): Path to the R DESCRIPTION file.

    Returns:
        bool: True if the DESCRIPTION file exists and includes Package and Version keys.
    """
    description_filepath = path_resolve(description_filepath)
    if not description_filepath.is_file():
        return False
    has_package = False
    has_version = False
    with description_filepath.open("r") as infile:
        for line in infile:
            if line.startswith("Package:"):
                has_package = True
            elif line.startswith("Version:"):
                has_version = True
            if has_package and has_version:
                break
    return has_package and has_version


def get_news_filepath():
    """
    Get the NEWS filepath for an R package.

    Returns:
        str: "NEWS.md" if it exists, else "NEWS" if it exists, otherwise "NEWS.md".
    """
    for filepath in ("NEWS.md", "NEWS"):
        if path_resolve(filepath).is_file():
            return filepath
    return "NEWS.md"


def write_description_version(
    description_filepath="DESCRIPTION", version="0.0.0", debug=False
):
    """
    Update Version in an R DESCRIPTION file.

    Args:
        description_filepath (str): Path to DESCRIPTION file.
        version (str): Version string to write.
        debug (bool): If True, print updates instead of writing to file.
    """
    description_filepath = path_resolve(description_filepath)
    found_version = False
    with description_filepath.open("r") as infile:
        description_lines = infile.readlines()
    for i, line in enumerate(description_lines):
        if line.startswith("Version:"):
            description_lines[i] = f"Version: {version}\n"
            found_version = True
            break
    if not found_version:
        raise ValueError(
            f"No Version field found in DESCRIPTION file: {description_filepath}"
        )
    if debug:
        print("".join(description_lines))
    else:
        with description_filepath.open("w") as outfile:
            outfile.writelines(description_lines)


def regenerate_citation_from_description(
    citation_filepath="CITATION.cff",
    description_filepath="DESCRIPTION",
    debug=False,
):
    """
    Regenerate CITATION.cff from DESCRIPTION using cffr.

    Preserves custom fields (e.g., identifiers) from the existing CITATION.cff file.

    Args:
        citation_filepath (str): Path to output CITATION.cff.
        description_filepath (str): Path to DESCRIPTION file.
        debug (bool): If True, print command instead of running it.
    """
    citation_filepath_quoted = shlex.quote(str(citation_filepath))
    description_filepath = path_resolve(description_filepath)
    description_filepath_quoted = shlex.quote(str(description_filepath))
    script_filepath = repo_base("data", "regenerate_citation_from_description.R")
    script_filepath_quoted = shlex.quote(str(script_filepath))
    cmd = (
        f"DESCRIPTION_FILE={description_filepath_quoted} "
        f"CITATION_FILE={citation_filepath_quoted} "
        f"Rscript {script_filepath_quoted}"
    )
    if debug:
        print(cmd)
    else:
        shell_run(cmd)


def get_r_dev_version(version):
    """
    Get the next R package development version.

    Args:
        version (str): Current released version, with or without leading 'v'.

    Returns:
        str: R package development version in the form X.Y.Z.9000.

    Raises:
        ValueError: If version is not in X.Y.Z semantic version format.

    Examples:
        >>> get_r_dev_version("0.2.0")
        '0.2.0.9000'
    """
    version_strict = version.lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version_strict):
        raise ValueError(
            "R package release version must follow semantic versioning before "
            f"bumping to development version. Got: {version}"
        )
    return f"{version_strict}.9000"


def is_strict_semver(version_str: str, with_leading_v: bool = False) -> bool:
    """
    Check whether a version string fully matches semantic versioning.

    Args:
        version_str (str): Version string to validate.
        with_leading_v (bool): Whether the version must include a leading 'v'.

    Returns:
        bool: True if the entire string matches semantic versioning.

    Examples:
        >>> is_strict_semver("v1.2.3", with_leading_v=True)
        True
        >>> is_strict_semver("v1.2.3.9000", with_leading_v=True)
        False
    """
    semver_match = match_semver(version_str, with_leading_v=with_leading_v)
    return bool(semver_match and semver_match.group(0) == version_str)


def prepare_draft_release(
    next_version_manual="${{ github.event.inputs.version_tag }}",
    next_version_convco="${{ steps.semver.outputs.next }}",
    current_version="${{ steps.semver.outputs.current }}",
    gh_event_name="${{ github.event_name }}",
    changelog_filepath="CHANGELOG.md",
    dev_header="development version",
    release_notes_filepath=".github/latest-release.md",
    version_filepath="VERSION",
    citation_filepath="CITATION.cff",
    release_branch="release-draft",
    pr_ref_name="${{ github.ref_name }}",
    repo="${{ github.repository }}",
    description_filepath="DESCRIPTION",
    debug=False,
):
    """
    Prepare the release by updating version, changelog, and release notes.

    This function prepares the release by resolving file paths, determining the next version,
    updating the changelog and release notes, and setting the next version as an output.

    Args:
        next_version_manual (str): The manually specified next version (default is "${{ github.event.inputs.version_tag }}").
        next_version_convco (str): The next version determined by conventional commit history (default is "${{ steps.semver.outputs.next }}").
        current_version (str): The current version of the project (default is "${{ steps.semver.outputs.current }}").
        gh_event_name (str): The name of the GitHub event triggering the release (default is "${{ github.event_name }}").
        changelog_filepath (str): The path to the changelog file (default is "CHANGELOG.md").
        dev_header (str): The header for the development version section in the changelog (default is "development version").
        release_notes_filepath (str): The path to the release notes file (default is ".github/latest-release.md").
        version_filepath (str): The path to the version file (default is "VERSION").
        citation_filepath (str): The path to the citation file (default is "CITATION.cff").
        release_branch (str): The name of the release branch (default is "release-draft").
        pr_ref_name (str): The reference name of the pull request (default is "${{ github.ref_name }}").
        repo (str): The GitHub repository (default is "${{ github.repository }}").
        description_filepath (str): Path to the R DESCRIPTION file for R packages (default is "DESCRIPTION").
        debug (bool): If True, print debug information instead of writing to files (default is False).

    Raises:
        AssertionError: If the changelog or version file does not exist.

    Examples:
        >>> prepare_draft_release()
        >>> prepare_draft_release(dev_header="dev version", debug=True)
    """
    use_r_package_structure = is_r_package(description_filepath=description_filepath)
    if use_r_package_structure:
        if changelog_filepath == "CHANGELOG.md":
            changelog_filepath = get_news_filepath()
        if version_filepath == "VERSION":
            version_filepath = description_filepath

    release_notes_filepath = path_resolve(release_notes_filepath)
    changelog_filepath = path_resolve(changelog_filepath)
    version_filepath = path_resolve(version_filepath)
    citation_filepath = path_resolve(citation_filepath)
    required_files = {
        "changelog": changelog_filepath,
        "version": version_filepath,
    }
    missing_required_files = [
        f"{name} ({filepath})"
        for name, filepath in required_files.items()
        if not filepath.is_file()
    ]
    if missing_required_files:
        missing_required_files_str = ", ".join(missing_required_files)
        raise FileNotFoundError(
            "Missing required release file(s): "
            f"{missing_required_files_str}. "
            "Please create these files or update draft-release inputs."
        )

    next_version = get_release_version(
        next_version_manual=next_version_manual,
        next_version_convco=next_version_convco,
        current_version=current_version,
        gh_event_name=gh_event_name,
    )
    next_version_strict = next_version.lstrip("v")
    set_output("NEXT_VERSION", next_version)

    changelog_lines, next_release_lines = get_changelog_lines(
        latest_version_strict=current_version.lstrip("v") if current_version else "",
        next_version_strict=next_version_strict,
        changelog_filepath=changelog_filepath,
        dev_header=dev_header,
    )

    write_lines(release_notes_filepath, next_release_lines, debug=debug)
    write_lines(changelog_filepath, changelog_lines, debug=debug)
    if use_r_package_structure:
        write_description_version(
            description_filepath=version_filepath,
            version=next_version_strict,
            debug=debug,
        )
    else:
        write_lines(version_filepath, [f"{next_version_strict}\n"], debug=debug)

    if citation_filepath.is_file():
        if use_r_package_structure:
            regenerate_citation_from_description(
                citation_filepath=citation_filepath,
                description_filepath=description_filepath,
                debug=debug,
            )
        else:
            update_citation(
                citation_file=citation_filepath, version=next_version, debug=debug
            )
        if not debug:
            write_citation(
                citation_file=citation_filepath,
                output_file=citation_filepath.parent / "codemeta.json",
                output_format="codemeta",
            )
    else:
        citation_filepath = ""

    changed_files = [
        str(f) for f in (citation_filepath, changelog_filepath, version_filepath) if f
    ]
    precommit_run(f"--files {' '.join(changed_files)}")
    push_release_draft_branch(
        release_branch=release_branch,
        pr_ref_name=pr_ref_name,
        next_version=next_version,
        files=changed_files,
        debug=debug,
    )
    if not debug:
        if Path(".github", "workflows", AUTO_FORMAT_WORKFLOW).is_file():
            trigger_workflow(
                workflow_name=AUTO_FORMAT_WORKFLOW,
                branch=release_branch,
                repo=repo,
                wait_for_completion=True,
            )
        else:
            print(
                f"Skipping formatter: .github/workflows/{AUTO_FORMAT_WORKFLOW} "
                "does not exist."
            )
        release_target = _get_remote_branch_hash(release_branch)
        if not release_target:
            raise RuntimeError(
                f"Release branch {release_branch!r} is missing from the remote "
                "before creating the release draft."
            )
    else:
        release_target = get_current_hash()
    release_url = create_release_draft(
        release_branch=release_branch,
        next_version=next_version,
        release_notes_filepath=release_notes_filepath,
        release_target=release_target,
        repo=repo,
        debug=debug,
    )
    set_output("RELEASE_URL", release_url)
    return release_url


def write_lines(filepath, lines, debug=False):
    """
    Write lines to a file or return them as a string for debugging.

    This function writes the provided lines to a specified file. If debugging is enabled,
    it returns the lines as a single string instead of writing to the file.

    Args:
        filepath (str): The path to the file where the lines should be written.
        lines (list of str): The lines to write to the file.
        debug (bool): If True, return the lines as a single string instead of writing to the file (default is False).

    Returns:
        str: The lines as a single string if debugging is enabled, otherwise None.

    Examples:
        >>> write_lines("output.txt", ["line 1\n", "line 2\n"])

        >>> write_lines("output.txt", ["line 1\n", "line 2\n"], debug=True)
        'line 1\nline 2\n'
    """
    if not debug:
        with open(path_resolve(filepath), "w") as outfile:
            outfile.writelines(lines)
    else:
        return "\n".join(lines)


def _read_post_release_version(version_filepath: Path, is_r_package: bool) -> str:
    """Read the released version from a version file or R DESCRIPTION."""
    contents = version_filepath.read_text()
    if is_r_package:
        version = next(
            (
                line.removeprefix("Version:").strip()
                for line in contents.splitlines()
                if line.startswith("Version:")
            ),
            "",
        )
        if not version:
            raise ValueError(
                f"No Version field found in DESCRIPTION file: {version_filepath}"
            )
    else:
        version = contents.strip()
    return version


def validate_post_release_files(
    release_tag: str,
    changelog_filepath: str | os.PathLike[str] = "CHANGELOG.md",
    version_filepath: str | os.PathLike[str] = "VERSION",
    citation_filepath: str | os.PathLike[str] = "CITATION.cff",
    description_filepath: str | os.PathLike[str] = "DESCRIPTION",
    dev_header: str = "development version",
) -> str:
    """Validate release metadata before preparing post-release changes.

    The version file, latest versioned changelog heading, and any citation
    version must match the published tag. An existing development heading
    indicates that the tag does not contain a prepared release.

    Args:
        release_tag: The published release tag.
        changelog_filepath: Path to the changelog or news file.
        version_filepath: Path to the version file.
        citation_filepath: Path to the optional citation file.
        description_filepath: Path to the R DESCRIPTION file.
        dev_header: Text identifying the development changelog heading.

    Returns:
        str: The release version without a leading ``v``.

    Raises:
        ValueError: If the release tag or its metadata does not match.
    """
    use_r_package_structure = is_r_package(description_filepath=description_filepath)
    if use_r_package_structure:
        if os.fspath(changelog_filepath) == "CHANGELOG.md":
            changelog_filepath = get_news_filepath()
        if os.fspath(version_filepath) == "VERSION":
            version_filepath = description_filepath

    changelog_filepath = path_resolve(changelog_filepath)
    version_filepath = path_resolve(version_filepath)
    citation_filepath = path_resolve(citation_filepath)
    release_version = release_tag.removeprefix("v")
    if not is_strict_semver(release_version):
        raise ValueError(f"Release tag {release_tag!r} is not a semantic version.")

    version = _read_post_release_version(version_filepath, use_r_package_structure)
    if version.removeprefix("v") != release_version:
        raise ValueError(
            f"The version file {version_filepath} contains {version!r}, but release "
            f"{release_tag!r} requires {release_version!r}. Check that the published "
            "tag points to the prepared release commit."
        )

    if not dev_header:
        raise ValueError("The development header must not be empty.")
    headings = [
        line
        for line in changelog_filepath.read_text().splitlines()
        if line.lstrip().startswith("#")
        or (
            use_r_package_structure
            and re.match(r"^\s*Changes in version\b", line, re.IGNORECASE)
        )
    ]
    if any(dev_header.casefold() in heading.casefold() for heading in headings):
        raise ValueError(
            f"The changelog {changelog_filepath} still contains a development heading. "
            f"Check that release {release_tag!r} points to the prepared release commit."
        )
    version_pattern = re.compile(
        r"(?<![\w.])v?(\d+\.\d+\.\d+(?:\.[0-9A-Za-z-]+)*"
        r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
        r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)(?![\w+-]|\.\w)"
    )
    release_heading = next(
        (match for heading in headings if (match := version_pattern.search(heading))),
        None,
    )
    if not release_heading or release_heading.group(1) != release_version:
        raise ValueError(
            f"The latest release heading in {changelog_filepath} does not match "
            f"{release_tag!r}. Check that the tag points to the prepared release commit."
        )

    if citation_filepath.is_file():
        citation = yaml.safe_load(citation_filepath.read_text())
        if not isinstance(citation, dict):
            raise ValueError(
                f"Citation file {citation_filepath} must be a YAML mapping."
            )
        citation_version = citation.get("version")
        if (
            citation_version is not None
            and str(citation_version).removeprefix("v") != release_version
        ):
            raise ValueError(
                f"The citation version in {citation_filepath} is {citation_version!r}, "
                f"but release {release_tag!r} requires {release_version!r}."
            )

    return release_version


def post_release_cleanup(
    changelog_filepath="CHANGELOG.md",
    repo="${{ github.repository }}",
    release_tag="${{ github.ref_name }}",
    pr_branch="${{ inputs.branch }}",
    pr_reviewer="${{ github.triggering_actor }}",
    draft_branch="release-draft",
    dev_header="development version",
    version_filepath="VERSION",
    citation_filepath="CITATION.cff",
    description_filepath="DESCRIPTION",
    debug=False,
):
    """
    Perform post-release cleanup tasks.

    This function performs cleanup tasks after a release has been created. It updates the changelog,
    resets the version file, and creates a pull request to merge the changes back into the main branch.

    Args:
        changelog_filepath (str): The path to the changelog file (default is "CHANGELOG.md").
        repo (str): The GitHub repository (default is "${{ github.repository }}").
        release_tag (str): The tag of the release (default is "${{ github.ref_name }}").
        pr_branch (str): The branch for the pull request (default is "${{ inputs.branch }}").
        pr_reviewer (str): The reviewer for the pull request (default is "${{ github.triggering_actor }}").
        draft_branch (str): The name of the draft branch (default is "release-draft").
        dev_header (str): The header for the development version section in the changelog (default is "development version").
        version_filepath (str): The path to the version file (default is "VERSION").
        citation_filepath (str): The path to the citation file (default is "CITATION.cff").
        description_filepath (str): Path to the R DESCRIPTION file for R packages (default is "DESCRIPTION").
        debug (bool): If True, print debug information instead of executing commands (default is False).

    Examples:
        >>> post_release_cleanup()
        >>> post_release_cleanup(changelog_filepath="docs/CHANGELOG.md", pr_branch="main")
    """
    use_r_package_structure = is_r_package(description_filepath=description_filepath)
    if use_r_package_structure:
        if changelog_filepath == "CHANGELOG.md":
            changelog_filepath = get_news_filepath()
        if version_filepath == "VERSION":
            version_filepath = description_filepath

    changelog_filepath = path_resolve(changelog_filepath)
    version_filepath = path_resolve(version_filepath)
    citation_filepath = path_resolve(citation_filepath)

    if debug:
        _read_post_release_version(version_filepath, use_r_package_structure)
    else:
        version = validate_post_release_files(
            release_tag=release_tag,
            changelog_filepath=changelog_filepath,
            version_filepath=version_filepath,
            citation_filepath=citation_filepath,
            description_filepath=description_filepath,
            dev_header=dev_header,
        )

    with open(changelog_filepath, "r") as infile:
        lines = infile.readlines()
    lines.insert(0, f"## {os.path.basename(repo)} {dev_header}\n\n")

    changed_files = " ".join(
        [
            str(filepath)
            for filepath in (citation_filepath, changelog_filepath, version_filepath)
            if filepath.is_file()
        ]
    )

    commit_cmd = f'git add {changed_files} && git commit -m "chore: bump changelog & version after release of {release_tag}" && git push --set-upstream origin {pr_branch}'
    pr_cmd = (
        "gh pr create "
        f"--title 'chore: post-release cleanup for {release_tag}' "
        "--body 'Automated post-release cleanup.' "
        "--base main "
        f"--head {pr_branch} "
        f"--reviewer {pr_reviewer}"
    )
    delete_cmd = f'git push origin --delete {draft_branch} || echo "No {draft_branch} branch to delete"'

    if debug:
        print(commit_cmd, pr_cmd, delete_cmd, sep="\n", end="")
        pr_url = ""
    else:
        with open(path_resolve(changelog_filepath), "w") as outfile:
            outfile.writelines(lines)
        if use_r_package_structure:
            write_description_version(
                description_filepath=version_filepath,
                version=get_r_dev_version(version),
            )
            if citation_filepath.is_file():
                regenerate_citation_from_description(
                    citation_filepath=citation_filepath,
                    description_filepath=description_filepath,
                )
        else:
            with open(path_resolve(version_filepath), "w") as outfile:
                outfile.write(f"{version}-dev\n")
        precommit_run(f"--files {changed_files}")
        shell_run(commit_cmd)
        pr_url = shell_run(pr_cmd)
        shell_run(delete_cmd)

    set_output("PR_URL", pr_url)
    return pr_url


def _prerelease_identifiers(version: str) -> list:
    """Make validated prerelease identifiers comparable by SemVer precedence."""
    return [
        (0, int(identifier)) if identifier.isdecimal() else (1, identifier)
        for identifier in version.split(".")
    ]


def _advances_prerelease(current_version: str, next_version: str) -> bool:
    """Check for a valid prerelease advance with an unchanged core version."""
    current_core, _, current_prerelease = current_version.split("+", 1)[0].partition(
        "-"
    )
    next_core, _, next_prerelease = next_version.split("+", 1)[0].partition("-")
    current_series, _, current_number = current_prerelease.rpartition(".")
    next_series, _, next_number = next_prerelease.rpartition(".")
    same_numeric_series = (
        current_series == next_series
        and current_number.isdecimal()
        and next_number.isdecimal()
    )
    advances = False
    if current_core == next_core and current_prerelease:
        if not next_prerelease:
            advances = True
        elif same_numeric_series:
            advances = next_number == str(int(current_number) + 1)
        else:
            advances = _prerelease_identifiers(
                next_prerelease
            ) > _prerelease_identifiers(current_prerelease)
    return advances


def get_release_version(
    next_version_manual=None,
    next_version_convco=None,
    current_version=None,
    gh_event_name=None,
    with_leading_v=True,
):
    """
    Get the next release version based on manual input or conventional commit history.

    If a manual version is provided, it is used regardless of the conventional commit history.
    With an unchanged major, minor, and patch, a prerelease can increment its final
    numeric identifier by one, advance to a different prerelease in SemVer precedence,
    or be promoted to the final release.

    Args:
        next_version_manual (str, optional): The manually specified next version (default is None).
        next_version_convco (str, optional): The next version determined by conventional commit history (default is None).
        current_version (str, optional): The current version of the project (default is None).
        gh_event_name (str, optional): The name of the GitHub event triggering the release (default is None).
        with_leading_v (bool, optional): Whether to include a leading 'v' in the version string (default is True).

    Returns:
        str: The next release version.

    Raises:
        Warning: If the manual version does not match the version determined by conventional commit history.

    Examples:
        >>> get_release_version(next_version_manual="1.2.0")
        '1.2.0'
        >>> get_release_version(next_version_convco="1.2.1", current_version="1.2.0")
        '1.2.1'
    """
    if next_version_manual:
        next_version = next_version_manual
        if next_version_convco and next_version_manual != next_version_convco:
            warnings.warn(
                f"Manual version ({next_version_manual}) not equal to version determined by conventional commit history ({next_version_convco})"
            )
    else:
        next_version = next_version_convco
    if not next_version:
        raise ValueError(
            "Unable to determine next release version. "
            "Provide a manual next version (draft-release input: version-tag); "
            "this is required for first releases or when automatic version detection fails."
        )
    if not is_strict_semver(next_version, with_leading_v=with_leading_v):
        raise ValueError(
            f"Tag {next_version} does not match semantic versioning guidelines.\nView the guidelines here: https://semver.org/"
        )
    # assert semantic version pattern
    if current_version:
        if not is_strict_semver(current_version, with_leading_v=with_leading_v):
            raise ValueError(
                f"Current version {current_version} does not match semantic versioning guidelines.\n"
                "If this is the first release for this repository, set current version to blank "
                "and provide a manual next version (draft-release input: version-tag)."
            )
        if not _advances_prerelease(current_version, next_version):
            check_version_increments_by_one(
                current_version, next_version, with_leading_v=with_leading_v
            )
    return next_version


def set_release_version(
    next_version_manual="${{ github.event.inputs.version_tag }}",
    next_version_convco="${{ steps.semver.outputs.next }}",
    current_version="${{ steps.semver.outputs.current }}",
    gh_event_name="${{ github.event_name }}",
):
    """
    Set the next release version for GitHub Actions based on manual input or conventional commit history.

    This function determines and sets the next release version for GitHub Actions. It uses either a manually
    specified version or a version determined by conventional commit history. The determined version is then
    set as an output for use in subsequent GitHub Actions steps.

    Args:
        next_version_manual (str): The manually specified next version (default is "${{ github.event.inputs.version_tag }}").
        next_version_convco (str): The next version determined by conventional commit history (default is "${{ steps.semver.outputs.next }}").
        current_version (str): The current version of the project (default is "${{ steps.semver.outputs.current }}").
        gh_event_name (str): The name of the GitHub event triggering the release (default is "${{ github.event_name }}").

    Examples:
        >>> set_release_version()
        >>> set_release_version(next_version_manual="1.2.0")
    """
    next_version = get_release_version(
        next_version_manual, next_version_convco, current_version, gh_event_name
    )
    set_output("NEXT_VERSION", next_version)
    set_output("NEXT_STRICT", next_version.strip("v"))


def get_changelog_lines(
    latest_version_strict,
    next_version_strict,
    changelog_filepath="CHANGELOG.md",
    dev_header="development version",
):
    """
    Prepare the changelog to draft a release.

    This function reads the changelog file and prepares it for the next release by
    replacing the development version header with the next version string and
    collecting lines for the next release.

    Args:
        latest_version_strict (str): The latest version string that follows semantic versioning.
        next_version_strict (str): The next version string that follows semantic versioning.
        changelog_filepath (str, optional): The path to the changelog file. Defaults to "CHANGELOG.md".
        dev_header (str, optional): The header used for the development version in the changelog. Defaults to "development version".

    Returns:
        tuple: A tuple containing two lists:
            - changelog_lines (list): The complete list of lines from the changelog file with the development version header replaced.
            - next_release_lines (list): The list of lines that pertain to the next release.

    Raises:
        ValueError: If next_version_strict is blank or if any of the provided version strings do not match the semantic versioning pattern.
    """
    if not next_version_strict:
        raise ValueError("next_version_strict must not be blank")
    if not match_semver(next_version_strict):
        raise ValueError(
            f"Version {next_version_strict} does not match semantic versioning pattern"
        )
    if latest_version_strict and not match_semver(latest_version_strict):
        raise ValueError(
            f"Version {latest_version_strict} does not match semantic versioning pattern"
        )
    changelog_lines = []
    next_release_lines = []
    for_next = True
    with open(changelog_filepath, "r") as infile:
        for line in infile:
            if line.startswith("#") and dev_header.lower() in line.lower():
                line = re.sub(
                    re.escape(dev_header),
                    next_version_strict,
                    line,
                    flags=re.IGNORECASE,
                )
            elif (
                latest_version_strict
                and line.startswith("#")
                and latest_version_strict in line
            ):
                for_next = False

            changelog_lines.append(line)
            if for_next and next_version_strict not in line:
                next_release_lines.append(line)
    return changelog_lines, next_release_lines


def push_release_draft_branch(
    release_branch="release-draft",
    pr_ref_name="${{ github.ref_name }}",
    next_version=None,
    files=None,
    debug=False,
):
    """
    Pushes a release draft branch to the remote repository.

    This function creates or switches to a specified release branch, merges changes from a pull request reference,
    stages specified files, commits the changes with a message indicating the next version, and pushes the branch to
    the remote repository. If the branch already exists, it will be deleted before creating a new one.

    Args:
        release_branch (str): The name of the release branch to create or switch to. Defaults to "release-draft".
        pr_ref_name (str): The reference name of the pull request to merge. Defaults to "${{ github.ref_name }}".
        next_version (str, optional): The next version number to include in the commit message. Defaults to None.
        files (list): A list of files to stage and commit. Defaults to ["CHANGELOG.md", "VERSION", "CITATION.cff"].
        debug (bool): If True, prints the generated git commands instead of executing them. Defaults to False.

    Returns:
        None
    """
    if files is None:
        files = ["CHANGELOG.md", "VERSION", "CITATION.cff"]

    cmd = f"""git push origin --delete {release_branch} || echo "No {release_branch} branch to delete"
git switch -c {release_branch} || git switch {release_branch}
git merge --ff-only {pr_ref_name}

git add {" ".join(files)}
git commit -m 'chore: 🤖 prepare release {next_version}'
git push --set-upstream origin {release_branch}
"""
    if debug:
        print(cmd)
    else:
        shell_run(cmd)


def _get_remote_branch_hash(branch_name: str) -> str | None:
    """Return the commit a remote branch points to."""
    branch_ref = f"refs/heads/{branch_name}"
    output = shell_run(f"git ls-remote origin {shlex.quote(branch_ref)}")
    branch_hash = None
    for line in output.splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2 and parts[1] == branch_ref:
            branch_hash = parts[0]
            break
    return branch_hash


def _get_remote_tag_hash(tag_name: str, repo: str) -> str | None:
    """Return the commit a repository's tag resolves to, including annotated tags."""
    tag_ref = f"refs/tags/{tag_name}"
    endpoint = f"repos/{repo}/git/matching-refs/tags/{quote(tag_name, safe='/')}"
    output, _ = shell_run(f"gh api {shlex.quote(endpoint)}", concat_output=False)
    reference = next(
        (ref for ref in json.loads(output) if ref["ref"] == tag_ref),
        None,
    )
    if reference is None:
        return None
    tag = reference["object"]
    while tag["type"] == "tag":
        endpoint = f"repos/{repo}/git/tags/{tag['sha']}"
        output, _ = shell_run(f"gh api {shlex.quote(endpoint)}", concat_output=False)
        tag = json.loads(output)["object"]
    if tag["type"] != "commit":
        raise ValueError(f"Release tag {tag_name!r} does not resolve to a commit.")
    return tag["sha"]


def create_release_draft(
    release_branch="release-draft",
    next_version="${{ steps.release.outputs.NEXT_VERSION }}",
    release_notes_filepath=".github/latest-release.md",
    release_target=None,
    repo="${{ github.repository }}",
    debug=False,
):
    """
    Create a draft release on GitHub.

    Args:
        release_branch (str): The name of the release branch. Defaults to "release-draft".
        next_version (str): The next version of the release. Defaults to "${{ steps.release.outputs.NEXT_VERSION }}".
        release_notes_filepath (str): The file path to the release notes. Defaults to ".github/latest-release.md".
        release_target (str): The target commit hash for the release. Defaults to the current commit hash.
        repo (str): The GitHub repository in the format "owner/repo". Defaults to "${{ github.repository }}".
        debug (bool): If True, print the command instead of executing it. Defaults to False.

    Returns:
        str: The URL of the created release draft, or an empty string if in debug mode.
    """
    if release_target is None:
        release_target = get_current_hash()

    version_strict = next_version.lstrip("v")
    cmd = f"gh release create {next_version} --draft --notes-file {release_notes_filepath} --title '{os.path.basename(repo)} {version_strict}' --repo {repo} --target {release_target}"
    if debug:
        print(cmd)
        release_url = ""
    else:
        existing_tag_hash = _get_remote_tag_hash(next_version, repo)
        if existing_tag_hash and existing_tag_hash != release_target:
            raise ValueError(
                f"Release tag {next_version!r} already points to {existing_tag_hash}, "
                f"not the prepared release commit {release_target}. Refusing to create "
                "a draft release with a stale tag. Verify whether the tag has a "
                "published release before correcting it."
            )
        release_url = shell_run(cmd)
    return release_url
