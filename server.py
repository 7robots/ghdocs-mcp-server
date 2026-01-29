"""
MCP Server for 7robots.github.io Documentation.

Provides tools to browse, search, and read markdown documentation
from the 7robots GitHub Pages repository.

Usage:
    Local:  python server.py
    Test:   fastmcp inspect server.py
    Deploy: Push to GitHub, connect to fastmcp.cloud
"""

import json
import os
import re
import base64
from typing import Any, Optional

import httpx
from fastmcp import FastMCP

# =============================================================================
# Configuration
# =============================================================================

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
REPO_OWNER = "7robots"
REPO_NAME = "7robots.github.io"
DEFAULT_BRANCH = "main"

# Section descriptions for context
SECTION_INFO = {
    "agora": "Conference notes, tech events, and summit summaries",
    "anthologia": "Collected writings organized by subject (biology, climate, physics, etc.)",
    "hypomnemata": "Personal notes and memoranda",
    "melete": "Practice exercises and studies",
    "polis": "Civic and political topics",
    "selene": "Lunar science and moon-related content",
    "techne": "Technology and craft",
}

# Initialize MCP server
mcp = FastMCP(
    "ghdocs-mcp",
    instructions="""
    MCP server for browsing and searching the 7robots.github.io documentation site.

    This is a personal knowledge base organized into sections:
    - agora: Conference notes and tech events
    - anthologia: Collected writings by subject
    - hypomnemata: Personal notes and memoranda
    - melete: Practice and exercises
    - polis: Civic and political topics
    - selene: Lunar science content
    - techne: Technology and craft

    Available tools:
    - ghdocs_list_sections: Overview of all documentation sections
    - ghdocs_list_pages: List pages in a section or subsection
    - ghdocs_get_page: Read a specific documentation page
    - ghdocs_search: Search across all documentation

    All tools support 'response_format' parameter:
    - 'markdown' (default): Human-readable formatted output
    - 'json': Structured data for programmatic use
    """,
)


# =============================================================================
# GitHub API Client
# =============================================================================


def get_headers() -> dict[str, str]:
    """Get headers for GitHub API requests."""
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return headers


async def github_request(
    endpoint: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any] | list[Any]:
    """Make a request to the GitHub API.

    Args:
        endpoint: API endpoint path (without base URL)
        params: Query parameters

    Returns:
        Parsed JSON response

    Raises:
        httpx.HTTPStatusError: On HTTP errors
    """
    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"https://api.github.com/{endpoint}",
            headers=get_headers(),
            params=params,
            timeout=30.0,
        )
        response.raise_for_status()
        return response.json()


def handle_api_error(e: Exception) -> str:
    """Format API errors consistently."""
    if isinstance(e, httpx.HTTPStatusError):
        status = e.response.status_code
        if status == 401:
            return "Error: GitHub authentication failed. Check GITHUB_TOKEN."
        elif status == 403:
            if "rate limit" in e.response.text.lower():
                return "Error: GitHub API rate limit exceeded. Try again later or add GITHUB_TOKEN."
            return "Error: Access denied to repository."
        elif status == 404:
            return "Error: Resource not found. Check the path is correct."
        return f"Error: GitHub API error (status {status})"
    elif isinstance(e, httpx.TimeoutException):
        return "Error: Request timed out. Please try again."
    return f"Error: {type(e).__name__}: {e}"


# =============================================================================
# Data Fetching Functions
# =============================================================================


async def get_repo_tree() -> list[dict[str, Any]]:
    """Get the full repository tree."""
    data = await github_request(
        f"repos/{REPO_OWNER}/{REPO_NAME}/git/trees/{DEFAULT_BRANCH}",
        params={"recursive": "1"},
    )
    return data.get("tree", [])


async def get_markdown_files() -> list[str]:
    """Get all markdown file paths from the repository."""
    tree = await get_repo_tree()
    return [
        item["path"]
        for item in tree
        if item["type"] == "blob" and item["path"].endswith(".md")
    ]


async def get_file_content(path: str) -> str:
    """Get the content of a file from the repository."""
    data = await github_request(
        f"repos/{REPO_OWNER}/{REPO_NAME}/contents/{path}",
        params={"ref": DEFAULT_BRANCH},
    )
    content = data.get("content", "")
    return base64.b64decode(content).decode("utf-8")


async def search_code(query: str) -> list[dict[str, Any]]:
    """Search for code/content in the repository."""
    # GitHub code search requires specific formatting
    search_query = f"{query} repo:{REPO_OWNER}/{REPO_NAME} language:markdown"
    data = await github_request(
        "search/code",
        params={"q": search_query, "per_page": 30},
    )
    return data.get("items", [])


# =============================================================================
# Helper Functions
# =============================================================================


def extract_title_from_markdown(content: str, path: str) -> str:
    """Extract title from markdown content or derive from path."""
    # Try to find YAML frontmatter title
    frontmatter_match = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if frontmatter_match:
        title_match = re.search(r"^title:\s*(.+)$", frontmatter_match.group(1), re.MULTILINE)
        if title_match:
            title = title_match.group(1).strip().strip('"\'')
            return title

    # Try to find first H1 heading
    h1_match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    if h1_match:
        return h1_match.group(1).strip()

    # Fall back to filename
    filename = os.path.basename(path)
    return filename.replace(".md", "").replace("-", " ").replace("_", " ")


def get_section_from_path(path: str) -> str:
    """Get the section name from a file path."""
    parts = path.split("/")
    if len(parts) > 1 and parts[0] in SECTION_INFO:
        return parts[0]
    return "root"


def format_page_list_markdown(pages: list[dict], section: str | None = None) -> str:
    """Format a list of pages as markdown."""
    if not pages:
        return "No pages found."

    lines = []
    if section:
        section_desc = SECTION_INFO.get(section, "")
        lines.append(f"# {section.title()}")
        if section_desc:
            lines.append(f"*{section_desc}*")
        lines.append("")
    else:
        lines.append("# Pages")
        lines.append("")

    lines.append(f"Found {len(pages)} page(s)")
    lines.append("")

    # Group by subsection if applicable
    subsections: dict[str, list] = {}
    for page in pages:
        path_parts = page["path"].split("/")
        if len(path_parts) > 2:
            subsection = path_parts[1]
        else:
            subsection = "_root"
        if subsection not in subsections:
            subsections[subsection] = []
        subsections[subsection].append(page)

    for subsection, sub_pages in sorted(subsections.items()):
        if subsection != "_root":
            lines.append(f"## {subsection.replace('-', ' ').title()}")
            lines.append("")
        for page in sub_pages:
            lines.append(f"- **{page['title']}**")
            lines.append(f"  - Path: `{page['path']}`")
        lines.append("")

    return "\n".join(lines)


# =============================================================================
# MCP Tools
# =============================================================================


@mcp.tool()
async def ghdocs_list_sections(
    response_format: str = "markdown",
) -> str:
    """List all documentation sections with descriptions and page counts.

    Args:
        response_format: 'markdown' for human-readable or 'json' for structured data
    """
    try:
        md_files = await get_markdown_files()

        # Count files per section
        section_counts: dict[str, int] = {}
        for path in md_files:
            section = get_section_from_path(path)
            section_counts[section] = section_counts.get(section, 0) + 1

        sections = []
        for section, count in sorted(section_counts.items(), key=lambda x: -x[1]):
            sections.append({
                "name": section,
                "description": SECTION_INFO.get(section, "Root level documentation"),
                "page_count": count,
            })

        if response_format == "json":
            return json.dumps({
                "total_pages": len(md_files),
                "sections": sections,
            }, indent=2)

        lines = ["# Documentation Sections", ""]
        lines.append(f"**Total Pages**: {len(md_files)}")
        lines.append("")

        for section in sections:
            lines.append(f"## {section['name'].title()} ({section['page_count']} pages)")
            lines.append(f"*{section['description']}*")
            lines.append("")

        lines.append("---")
        lines.append("*Use `ghdocs_list_pages` with a section name to browse pages.*")

        return "\n".join(lines)

    except Exception as e:
        return handle_api_error(e)


@mcp.tool()
async def ghdocs_list_pages(
    section: Optional[str] = None,
    subsection: Optional[str] = None,
    limit: int = 50,
    response_format: str = "markdown",
) -> str:
    """List documentation pages, optionally filtered by section.

    Args:
        section: Filter by section (e.g., 'selene', 'anthologia', 'agora')
        subsection: Filter by subsection within a section (e.g., 'biology' within 'anthologia')
        limit: Maximum pages to return (1-100, default 50)
        response_format: 'markdown' for human-readable or 'json' for structured data
    """
    try:
        limit = max(1, min(100, limit))
        md_files = await get_markdown_files()

        # Filter by section/subsection
        filtered_paths = []
        for path in md_files:
            if section:
                if not path.startswith(f"{section}/"):
                    continue
                if subsection and not path.startswith(f"{section}/{subsection}/"):
                    continue
            filtered_paths.append(path)

        # Limit results
        filtered_paths = filtered_paths[:limit]

        # Build page info (we'll extract titles for a better experience)
        pages = []
        for path in filtered_paths:
            try:
                content = await get_file_content(path)
                title = extract_title_from_markdown(content, path)
            except Exception:
                title = os.path.basename(path).replace(".md", "")

            pages.append({
                "path": path,
                "title": title,
                "section": get_section_from_path(path),
            })

        if response_format == "json":
            return json.dumps({
                "count": len(pages),
                "section": section,
                "subsection": subsection,
                "pages": pages,
            }, indent=2)

        return format_page_list_markdown(pages, section)

    except Exception as e:
        return handle_api_error(e)


@mcp.tool()
async def ghdocs_get_page(
    path: str,
    include_frontmatter: bool = False,
    response_format: str = "markdown",
) -> str:
    """Get the full content of a documentation page.

    Args:
        path: Path to the markdown file (e.g., 'selene/Apollo-Missions.md')
        include_frontmatter: Include YAML frontmatter in output (default False)
        response_format: 'markdown' for content or 'json' for structured data with metadata
    """
    try:
        # Ensure .md extension
        if not path.endswith(".md"):
            path = f"{path}.md"

        content = await get_file_content(path)
        title = extract_title_from_markdown(content, path)

        # Optionally strip frontmatter
        display_content = content
        if not include_frontmatter:
            display_content = re.sub(r"^---\s*\n.*?\n---\s*\n", "", content, flags=re.DOTALL)

        if response_format == "json":
            return json.dumps({
                "path": path,
                "title": title,
                "section": get_section_from_path(path),
                "content": display_content,
                "character_count": len(content),
            }, indent=2)

        lines = [
            f"# {title}",
            f"*Source: `{path}`*",
            "",
            "---",
            "",
            display_content,
        ]

        return "\n".join(lines)

    except Exception as e:
        return handle_api_error(e)


@mcp.tool()
async def ghdocs_search(
    query: str,
    section: Optional[str] = None,
    limit: int = 20,
    response_format: str = "markdown",
) -> str:
    """Search for content across all documentation pages.

    Args:
        query: Search query (searches in file content and names)
        section: Optional section to limit search (e.g., 'selene', 'anthologia')
        limit: Maximum results to return (1-30, default 20)
        response_format: 'markdown' for human-readable or 'json' for structured data
    """
    try:
        if not query or not query.strip():
            return "Error: Search query cannot be empty."

        limit = max(1, min(30, limit))

        # Use GitHub code search
        results = await search_code(query.strip())

        # Filter by section if specified
        if section:
            results = [r for r in results if r["path"].startswith(f"{section}/")]

        # Filter to only markdown files
        results = [r for r in results if r["path"].endswith(".md")]
        results = results[:limit]

        if not results:
            return f"No results found for '{query}'" + (f" in section '{section}'" if section else "")

        # Enrich with titles
        enriched_results = []
        for result in results:
            path = result["path"]
            try:
                content = await get_file_content(path)
                title = extract_title_from_markdown(content, path)

                # Find matching snippet
                snippet = ""
                query_lower = query.lower()
                content_lower = content.lower()
                idx = content_lower.find(query_lower)
                if idx != -1:
                    start = max(0, idx - 50)
                    end = min(len(content), idx + len(query) + 100)
                    snippet = content[start:end].replace("\n", " ").strip()
                    if start > 0:
                        snippet = "..." + snippet
                    if end < len(content):
                        snippet = snippet + "..."
            except Exception:
                title = os.path.basename(path).replace(".md", "")
                snippet = ""

            enriched_results.append({
                "path": path,
                "title": title,
                "section": get_section_from_path(path),
                "snippet": snippet,
            })

        if response_format == "json":
            return json.dumps({
                "query": query,
                "section": section,
                "count": len(enriched_results),
                "results": enriched_results,
            }, indent=2)

        lines = [f"# Search Results: '{query}'", ""]
        if section:
            lines.append(f"*Filtered to section: {section}*")
            lines.append("")
        lines.append(f"Found {len(enriched_results)} result(s)")
        lines.append("")

        for result in enriched_results:
            lines.append(f"## {result['title']}")
            lines.append(f"**Path**: `{result['path']}`")
            if result["snippet"]:
                lines.append(f"**Snippet**: {result['snippet']}")
            lines.append("")

        lines.append("---")
        lines.append("*Use `ghdocs_get_page` with a path to read the full content.*")

        return "\n".join(lines)

    except Exception as e:
        return handle_api_error(e)


# =============================================================================
# Server Entry Point
# =============================================================================

if __name__ == "__main__":
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_PORT", "8000"))
    mcp.run(transport="http", host=host, port=port)
