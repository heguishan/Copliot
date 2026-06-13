import re
from typing import Dict, Iterable, List, Optional
from urllib.parse import quote_plus, urlparse

import requests

from .models import SkillCandidate


DEFAULT_HEADERS = {
    "User-Agent": "Copliot-Vibe-Recommendation/1.0",
    "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
}


class SkillsMPProvider:
    name = "skillsmp"

    def __init__(self, api_key: Optional[str] = None, timeout: float = 4.0):
        self.api_key = api_key
        self.timeout = timeout

    def search(self, query: str, limit: int = 5) -> List[SkillCandidate]:
        headers = dict(DEFAULT_HEADERS)
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        response = requests.get(
            "https://skillsmp.com/api/v1/skills/search",
            params={"q": query, "limit": limit, "sortBy": "stars"},
            headers=headers,
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            return []
        payload = response.json()
        items = self._extract_items(payload)
        return [candidate for candidate in (self._candidate(item) for item in items) if candidate][:limit]

    @staticmethod
    def _extract_items(payload) -> Iterable[Dict]:
        if isinstance(payload, list):
            return payload
        if not isinstance(payload, dict):
            return []
        data = payload.get("data")
        if isinstance(data, dict):
            for key in ("skills", "data", "items", "results"):
                if isinstance(data.get(key), list):
                    return data[key]
        if isinstance(data, list):
            return data
        for key in ("skills", "items", "results"):
            if isinstance(payload.get(key), list):
                return payload[key]
        return []

    def _candidate(self, item: Dict) -> Optional[SkillCandidate]:
        github_url = item.get("githubUrl") or item.get("github_url") or item.get("repositoryUrl")
        skill_url = item.get("skillUrl") or item.get("url")
        package = github_package(github_url) or github_package(skill_url)
        if not package:
            package = item.get("repository") or item.get("package") or item.get("source")
        if not package:
            return None
        name = item.get("name") or item.get("title") or item.get("id") or package
        return SkillCandidate(
            name=str(name),
            description=str(item.get("description") or item.get("summary") or ""),
            source=self.name,
            package=str(package),
            skill_name=slug_skill_name(str(name)),
            url=skill_url or github_url,
            score=float(item.get("stars") or item.get("score") or 0),
            metadata={
                "author": item.get("author"),
                "stars": item.get("stars"),
                "updatedAt": item.get("updatedAt"),
            },
        )


class SkillsShProvider:
    name = "skills.sh"

    def __init__(self, timeout: float = 4.0):
        self.timeout = timeout

    def search(self, query: str, limit: int = 5) -> List[SkillCandidate]:
        for url in self._candidate_urls(query, limit):
            try:
                response = requests.get(url, headers=DEFAULT_HEADERS, timeout=self.timeout)
            except Exception:
                continue
            if response.status_code >= 400:
                continue
            if "application/json" in response.headers.get("content-type", ""):
                candidates = self._from_json(response.json(), limit)
            else:
                candidates = self._from_html(response.text, limit)
            if candidates:
                return candidates
        return []

    @staticmethod
    def _candidate_urls(query: str, limit: int) -> List[str]:
        encoded = quote_plus(query)
        return [
            f"https://skills.sh/api/skills/search?q={encoded}&limit={limit}",
            f"https://skills.sh/api/search?q={encoded}&limit={limit}",
            f"https://skills.sh/?q={encoded}",
        ]

    def _from_json(self, payload, limit: int) -> List[SkillCandidate]:
        items = SkillsMPProvider._extract_items(payload)
        candidates = []
        for item in items:
            package = github_package(item.get("repo") or item.get("repository") or item.get("source") or item.get("url"))
            if not package:
                continue
            name = str(item.get("name") or item.get("skill") or item.get("title") or package)
            candidates.append(SkillCandidate(
                name=name,
                description=str(item.get("description") or ""),
                source=self.name,
                package=package,
                skill_name=slug_skill_name(name),
                url=item.get("url"),
                score=float(item.get("installs") or item.get("score") or 0),
            ))
        return candidates[:limit]

    def _from_html(self, html: str, limit: int) -> List[SkillCandidate]:
        packages = []
        for match in re.finditer(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", html):
            package = match.group(1).rstrip(".")
            if package not in packages:
                packages.append(package)
            if len(packages) >= limit:
                break
        return [
            SkillCandidate(
                name=package.split("/")[-1],
                description="skills.sh indexed skill repository",
                source=self.name,
                package=package,
                url=f"https://skills.sh/{package}",
            )
            for package in packages
        ]


class GitHubSkillProvider:
    name = "github"

    def __init__(self, timeout: float = 4.0):
        self.timeout = timeout

    def search(self, query: str, limit: int = 5) -> List[SkillCandidate]:
        response = requests.get(
            "https://api.github.com/search/repositories",
            params={
                "q": f"{query} agent skills SKILL.md",
                "per_page": limit,
                "sort": "stars",
                "order": "desc",
            },
            headers=DEFAULT_HEADERS,
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            return []
        items = response.json().get("items", [])
        candidates = []
        for item in items[:limit]:
            full_name = item.get("full_name")
            if not full_name:
                continue
            candidates.append(SkillCandidate(
                name=item.get("name") or full_name,
                description=item.get("description") or "GitHub skill repository candidate",
                source=self.name,
                package=full_name,
                url=item.get("html_url"),
                score=float(item.get("stargazers_count") or 0),
                metadata={"language": item.get("language")},
            ))
        return candidates


def default_external_providers(api_key: Optional[str] = None) -> List:
    return [
        SkillsMPProvider(api_key=api_key),
        SkillsShProvider(),
        GitHubSkillProvider(),
    ]


def github_package(url_or_package: Optional[str]) -> Optional[str]:
    if not url_or_package:
        return None
    value = str(url_or_package).strip()
    if re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", value):
        return value
    parsed = urlparse(value)
    if parsed.netloc not in {"github.com", "www.github.com"}:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        return None
    return f"{parts[0]}/{parts[1].removesuffix('.git')}"


def slug_skill_name(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.lower()).strip("-")
    return slug or name
