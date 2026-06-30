"""Extractor for the GitHub Profile source."""

import re

import httpx

from pipeline.extractor.base import BaseExtractor
from pipeline.schema import RawRecord

_GITHUB_API = "https://api.github.com"
_PROFILE_URL_PATTERN = re.compile(
    r"^https?://github\.com/(?P<username>[A-Za-z0-9-]+)/?$"
)


def _extract_username(source: str) -> str:
    """Pull the username out of a github.com profile URL.

    Raises:
        ValueError: If the URL does not match the expected profile format.
    """
    match = _PROFILE_URL_PATTERN.match(source.strip())
    if not match:
        raise ValueError(
            f"Not a valid GitHub profile URL: {source!r}. "
            f"Expected format: https://github.com/<username>"
        )
    return match.group("username")


def _collect_repo_languages(username: str) -> list[str]:
    """Fetch the raw, unprocessed list of languages across a user's public repos.

    Returns an empty list if the repos endpoint is unavailable or rate
    limited -- repo languages are supplementary, not essential, so a
    failure here should not prevent the rest of the profile from being
    extracted.
    """
    try:
        response = httpx.get(
            f"{_GITHUB_API}/users/{username}/repos",
            params={"per_page": 100},
            timeout=10,
        )
    except httpx.RequestError:
        return []

    if response.status_code != 200:
        return []

    repos = response.json()
    if not isinstance(repos, list):
        return []

    return [repo["language"] for repo in repos if repo.get("language")]


class GitHubExtractor(BaseExtractor):
    """Extracts raw candidate data from a public GitHub profile.

    Performs extraction only: GitHub-provided fields are copied as-is.
    No inference (e.g. estimating years of experience from account age),
    no normalization, and no skill canonicalization happens here -- that
    is the normalizer's responsibility. Fields GitHub does not reliably
    provide are simply absent from the result rather than guessed at.
    """

    def extract(self, source: str) -> list[RawRecord]:
        """Fetch a GitHub user's public profile and repository languages.

        Args:
            source: A GitHub profile URL, e.g. "https://github.com/octocat".

        Returns:
            A list containing exactly one RawRecord for the profile.

        Raises:
            ValueError: If the URL is not a valid GitHub profile URL, or
                the API returns an unexpected response.
            LookupError: If the GitHub user does not exist (404).
            ConnectionError: If the request fails due to a network error.
            RuntimeError: If the GitHub API rate limit has been exceeded.
        """
        username = _extract_username(source)

        try:
            response = httpx.get(f"{_GITHUB_API}/users/{username}", timeout=10)
        except httpx.RequestError as exc:
            raise ConnectionError(
                f"Network error while contacting GitHub API for {username!r}: {exc}"
            ) from exc

        if response.status_code == 404:
            raise LookupError(f"GitHub user not found: {username!r}")

        if response.status_code == 403:
            raise RuntimeError(
                f"GitHub API rate limit exceeded while fetching {username!r}"
            )

        if response.status_code != 200:
            raise ValueError(
                f"Unexpected GitHub API response for {username!r}: "
                f"status {response.status_code}"
            )

        data = response.json()
        if not isinstance(data, dict):
            raise ValueError(
                f"Unexpected GitHub API response shape for {username!r}"
            )

        # Keys loosely follow CandidateProfile field names so the
        # normalizer and merger can treat sources uniformly. "login" and
        # "public_repos" have no canonical equivalent and are kept as-is
        # for identity tracking and supplementary context, respectively.
        fields: dict[str, object] = {"login": data["login"], "github_url": source}

        if data.get("name"):
            fields["full_name"] = data["name"]

        if data.get("bio"):
            fields["headline"] = data["bio"]

        if data.get("location"):
            fields["location"] = data["location"]

        if data.get("blog"):
            fields["links"] = data["blog"]

        if data.get("public_repos") is not None:
            fields["public_repos"] = data["public_repos"]

        languages = _collect_repo_languages(username)
        if languages:
            fields["skills"] = languages

        return [
            RawRecord(
                source_type="github_profile",
                source_id=username,
                fields=fields,
            )
        ]