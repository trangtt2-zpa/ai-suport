#!/usr/bin/env python3
"""Create and push a semantic-version release tag.

Usage:
    python3 scripts/release.py patch
    python3 scripts/release.py minor
    python3 scripts/release.py major
    python3 scripts/release.py 1.2.3
    python3 scripts/release.py minor --pre rc
    python3 scripts/release.py prerelease

    python3 scripts/release.py patch --dry-run
    python3 scripts/release.py patch --ref <sha>
    python3 scripts/release.py patch --yes
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

BUMPS = ("major", "minor", "patch", "prerelease")
PRE_IDENTIFIER = r"(?:0|[1-9]\d*|[A-Za-z][0-9A-Za-z-]*)"
SEMVER = re.compile(
    r"^(?P<major>0|[1-9]\d*)"
    r"\.(?P<minor>0|[1-9]\d*)"
    r"\.(?P<patch>0|[1-9]\d*)"
    rf"(?:-(?P<pre>{PRE_IDENTIFIER}(?:\.{PRE_IDENTIFIER})*))?$"
)


class Fail(Exception):
    """A user-facing error printed without a traceback."""


def git(*args: str, check: bool = True) -> str:
    result = subprocess.run(
        ("git",) + args, capture_output=True, text=True, check=False
    )
    if check and result.returncode != 0:
        raise Fail(
            f"git {' '.join(args)} failed ({result.returncode}):\n"
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return result.stdout.strip()


def prerelease_key(value: str) -> list[tuple[int, int, str]]:
    key = []
    for identifier in value.split("."):
        if identifier.isdigit():
            key.append((0, int(identifier), ""))
        else:
            key.append((1, 0, identifier))
    return key


class Version:
    def __init__(self, major: int, minor: int, patch: int, pre: str | None = None):
        self.major = major
        self.minor = minor
        self.patch = patch
        self.pre = pre

    @classmethod
    def parse(cls, value: str) -> "Version":
        match = SEMVER.match(value.removeprefix("v"))
        if not match:
            raise Fail(
                f"'{value}' is not valid semantic versioning; expected "
                "MAJOR.MINOR.PATCH with an optional prerelease suffix"
            )
        return cls(
            int(match["major"]),
            int(match["minor"]),
            int(match["patch"]),
            match["pre"],
        )

    def __str__(self) -> str:
        value = f"{self.major}.{self.minor}.{self.patch}"
        return f"{value}-{self.pre}" if self.pre else value

    @property
    def tag(self) -> str:
        return f"v{self}"

    def sort_key(self) -> tuple:
        return (
            self.major,
            self.minor,
            self.patch,
            0 if self.pre else 1,
            prerelease_key(self.pre) if self.pre else [],
        )

    def bump(self, kind: str, pre_label: str | None) -> "Version":
        if kind == "major":
            target = Version(self.major + 1, 0, 0)
        elif kind == "minor":
            target = Version(self.major, self.minor + 1, 0)
        elif kind == "patch":
            target = (
                Version(self.major, self.minor, self.patch)
                if self.pre
                else Version(self.major, self.minor, self.patch + 1)
            )
        elif kind == "prerelease":
            if not self.pre:
                raise Fail(
                    f"cannot bump the prerelease of {self}; start one with "
                    "a command such as 'minor --pre rc'"
                )
            identifiers = self.pre.split(".")
            if identifiers[-1].isdigit():
                identifiers[-1] = str(int(identifiers[-1]) + 1)
            else:
                identifiers.append("1")
            return Version(
                self.major, self.minor, self.patch, ".".join(identifiers)
            )
        else:
            raise Fail(f"unknown bump '{kind}'")

        if pre_label:
            target.pre = f"{pre_label}.1"
        return target


def latest_version(tags: list[str]) -> Version | None:
    versions = []
    for tag in tags:
        try:
            versions.append(Version.parse(tag))
        except Fail:
            continue
    return max(versions, key=Version.sort_key) if versions else None


def preflight(ref: str, tag: str) -> tuple[str, str]:
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if git("tag", "-l", tag):
        raise Fail(f"tag {tag} already exists locally")
    if git("ls-remote", "--tags", "origin", f"refs/tags/{tag}"):
        raise Fail(f"tag {tag} already exists on origin")

    try:
        sha = git("rev-parse", "--verify", f"{ref}^{{commit}}")
    except Fail:
        raise Fail(f"cannot resolve --ref '{ref}' to a commit")

    if not git("branch", "--remotes", "--contains", sha, check=False):
        raise Fail(
            f"commit {sha[:8]} is not on a remote branch; push it before releasing"
        )
    return branch, sha


def project_url() -> str:
    url = git("remote", "get-url", "origin", check=False)
    url = re.sub(r"^git@([^:]+):", r"https://\1/", url)
    return url.removesuffix(".git")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create and push a semantic-version release tag."
    )
    parser.add_argument(
        "version",
        help="a bump (%s) or an explicit version" % ", ".join(BUMPS),
    )
    parser.add_argument("--pre", metavar="LABEL", help="prerelease label, e.g. rc")
    parser.add_argument("--ref", default="HEAD", help="commit to tag (default: HEAD)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", "-y", action="store_true")
    args = parser.parse_args()

    git("fetch", "--quiet", "origin", "--tags")
    current = latest_version(git("tag", "-l").splitlines())

    if args.version in BUMPS:
        if current is None:
            raise Fail("no version tag exists; start with an explicit version, e.g. 0.1.0")
        target = current.bump(args.version, args.pre)
    else:
        target = Version.parse(args.version)
        if args.pre:
            raise Fail("--pre cannot be combined with an explicit version")

    Version.parse(str(target))

    if current and target.sort_key() <= current.sort_key():
        raise Fail(f"{target.tag} is not newer than the latest tag {current.tag}")

    branch, sha = preflight(args.ref, target.tag)
    subject = git("log", "-1", "--pretty=%s", sha)
    print(f"  latest tag : {current.tag if current else '(none)'}")
    print(f"  new tag    : {target.tag}")
    print(f"  commit     : {sha[:8]} {subject}")
    print(f"  branch     : {branch}")
    if git("status", "--porcelain"):
        print("  WARNING    : uncommitted changes will not be included")
    if git("rev-parse", "HEAD") != sha:
        print(f"  WARNING    : tagging {sha[:8]}, not the current HEAD")

    if args.dry_run:
        print("\ndry run, nothing changed")
        return 0
    if not args.yes and input(f"\ncreate and push {target.tag}? [y/N] ").lower() != "y":
        print("aborted")
        return 1

    git("tag", "-a", target.tag, sha, "-m", f"Release {target.tag}")
    try:
        git("push", "origin", f"refs/tags/{target.tag}")
    except Fail:
        git("tag", "-d", target.tag, check=False)
        raise

    base_url = project_url()
    print(f"\npushed {target.tag}")
    print(f"  pipelines : {base_url}/-/pipelines")
    print(f"  release   : {base_url}/-/releases/{target.tag}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Fail as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\naborted", file=sys.stderr)
        sys.exit(130)
