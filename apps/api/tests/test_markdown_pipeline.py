import uuid
import pytest

from src.services.markdown_service import (
    markdown_to_html,
    repair_broken_markdown_html,
    sanitize_html,
)


def test_commonmark_and_gfm_tables_with_alignment():
    md = """# Heading 1
## Heading 2
### Heading 3
#### Heading 4
##### Heading 5
###### Heading 6

Paragraph with **bold**, *italic*, ~~strikethrough~~, `inline_code`, and escaped \\*stars\\* and \\|pipes\\|.

Unicode: — – ’ → α β γ 🧪

| Factor | Center Col | Levels |
|:---|:---:|---:|
| Moisturizers | mid | 4 |
| **Total** | *sum* | **123** |

---

> Nested blockquote
>> Deeper quote

- Bullet 1
  - Nested bullet
- Bullet 2

1. First
2. Second
   1. Nested ordered

- [x] Completed task
- [ ] Open task
  - [x] Nested done

Inline math $E = mc^2$ and parens \\(a^2 + b^2 = c^2\\).

$$
\\int_0^1 x^2 \\, dx = \\frac{1}{3}
$$

\\[
\\sum_{i=1}^n i = \\frac{n(n+1)}{2}
\\]

Link: [VOID](https://void.example.com) and image: ![Diagram](https://void.example.com/img.png)

Footnote reference[^1].

[^1]: Footnote definition text.

```python
def hello():
    return "world"
```

```mermaid
graph TD
  A --> B
```
"""
    html = markdown_to_html(md)

    # Headings 1-6
    for lvl in range(1, 7):
        assert f"<h{lvl}>Heading {lvl}</h{lvl}>" in html

    # GFM table & alignments
    assert "<table>" in html
    assert "<thead>" in html
    assert "<tbody>" in html
    assert '<th style="text-align:left">Factor</th>' in html
    assert '<th style="text-align:center">Center Col</th>' in html
    assert '<th style="text-align:right">Levels</th>' in html
    assert '<td style="text-align:right"><strong>123</strong></td>' in html
    assert "<p>| Factor" not in html

    # Strikethrough, escaped chars, unicode
    assert "<s>strikethrough</s>" in html
    assert "*stars*" in html
    assert "|pipes|" in html
    assert "— – ’ → α β γ 🧪" in html

    # Task lists & nested lists
    assert 'type="checkbox"' in html
    assert "checked" in html
    assert "Nested done" in html
    assert "Nested bullet" in html

    # Math
    assert 'class="math inline"' in html
    assert "E = mc^2" in html
    assert 'class="math block"' in html

    # Footnotes
    assert 'class="footnote-ref"' in html
    assert 'class="footnotes"' in html

    # Links, images, code, mermaid, hr
    assert 'href="https://void.example.com"' in html
    assert 'src="https://void.example.com/img.png"' in html
    assert 'class="language-python"' in html
    assert 'class="language-mermaid"' in html
    assert "<hr" in html


def test_xss_sanitization():
    malicious = """
# Safe Title

<script>alert("xss")</script>
<img src="x" onerror="alert(1)" />
<a href="javascript:alert(1)">bad</a>
<th style="background:url(javascript:alert(1)); text-align:right">Header</th>
"""
    # markdown_to_html escapes raw HTML (`html: False`) as literal text, never executable tags
    from_md = markdown_to_html(malicious)
    assert "<script>" not in from_md
    assert "<img " not in from_md
    assert "<a href=\"javascript:" not in from_md

    # sanitize_html on raw HTML strips dangerous tags/attrs while keeping safe alignment
    raw_html = (
        '<h1>Title</h1><script>alert(1)</script>'
        '<img src="https://example.com/a.png" onerror="alert(1)" />'
        '<a href="javascript:alert(1)">Click</a>'
        '<table><thead><tr><th style="text-align:right">Col</th>'
        '<th style="color:red;background:url(x)">BadStyle</th></tr></thead></table>'
    )
    cleaned = sanitize_html(raw_html)
    assert "<script>" not in cleaned
    assert "onerror" not in cleaned
    assert "javascript:" not in cleaned
    assert 'style="text-align:right"' in cleaned
    assert "background:url" not in cleaned


def test_repair_broken_markdown_html():
    broken = (
        "<h2>Planned matrix</h2>"
        "<p>| Factor | Levels |<br />"
        "|---|---:|<br />"
        "| Moisturizers | 4 |<br />"
        "| <strong>Total planned trials</strong> | <strong>123</strong> |</p>"
        "<p>Following paragraph stays intact.</p>"
    )
    repaired, changed = repair_broken_markdown_html(broken)
    assert changed is True
    assert "<h2>Planned matrix</h2>" in repaired
    assert "<table><thead><tr><th>Factor</th><th style=\"text-align:right\">Levels</th></tr></thead>" in repaired
    assert "<td><strong>Total planned trials</strong></td><td style=\"text-align:right\"><strong>123</strong></td>" in repaired
    assert "<p>Following paragraph stays intact.</p>" in repaired
    assert "<p>| Factor" not in repaired

    # Idempotent on already-repaired HTML
    repaired_again, changed_again = repair_broken_markdown_html(repaired)
    assert changed_again is False
    assert repaired_again == repaired


async def test_mcp_and_api_research_markdown_roundtrip(db_sessions, local_api_client):
    """Verify MCP create_research/update_research and REST API preserve tables & markdown source."""
    import json as _json
    from src.core.security import create_access_token
    from src.models.user import User

    test_uid = uuid.uuid4()
    test_email = f"md_test_{test_uid.hex[:8]}@void-test.local"

    async with db_sessions() as db:
        u = User(
            id=test_uid,
            email=test_email,
            display_name="MD Tester",
            is_active=True,
            is_email_verified=True,
        )
        db.add(u)
        await db.commit()

    token = create_access_token(subject=str(test_uid), is_private_member=False)
    headers = {"Authorization": f"Bearer {token}"}

    ws_res = await local_api_client.post(
        "/api/v1/workspaces",
        headers=headers,
        json={"name": f"MD Lab {uuid.uuid4().hex[:6]}", "slug": f"md-lab-{uuid.uuid4().hex[:6]}"},
    )
    assert ws_res.status_code in (200, 201), ws_res.text
    ws_id = ws_res.json()["data"]["id"]

    md_doc = (
        "# Experiment\n\n"
        "| Metric | Value |\n"
        "|:---|---:|\n"
        "| Accuracy | **98.4%** |\n\n"
        "- [x] Verified table\n"
    )

    # 1. MCP create_research
    mcp_create = await local_api_client.post(
        "/api/v1/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "create_research",
                "arguments": {
                    "workspace_id": ws_id,
                    "title": "Markdown Table Paper",
                    "markdown_pages": [{"title": "Results", "markdown": md_doc}],
                },
            },
        },
    )
    assert mcp_create.status_code == 200, mcp_create.text
    created_payload = _json.loads(mcp_create.json()["result"]["content"][0]["text"])
    rid = created_payload["id"]

    # 2. Fetch via REST API and verify semantic table + markdown source
    get_res = await local_api_client.get(f"/api/v1/researches/{rid}?workspace_id={ws_id}", headers=headers)
    assert get_res.status_code == 200
    pages = get_res.json()["data"]["pages"]
    assert len(pages) == 1
    assert "<table>" in pages[0]["html"]
    assert '<td style="text-align:right"><strong>98.4%</strong></td>' in pages[0]["html"]
    assert pages[0]["markdown"] == md_doc

    # 3. MCP update_research
    updated_md = "| Col A | Col B |\n|---|---|\n| 1 | 2 |\n"
    mcp_upd = await local_api_client.post(
        "/api/v1/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "update_research",
                "arguments": {
                    "workspace_id": ws_id,
                    "research_id": rid,
                    "markdown": updated_md,
                },
            },
        },
    )
    assert mcp_upd.status_code == 200
    get_res2 = await local_api_client.get(f"/api/v1/researches/{rid}?workspace_id={ws_id}", headers=headers)
    pages2 = get_res2.json()["data"]["pages"]
    assert "<table>" in pages2[0]["html"]
    assert "<td>1</td>" in pages2[0]["html"]
    assert pages2[0]["markdown"] == updated_md

    # 4. REST PATCH with XSS attempt inside pages.html is sanitized
    patch_res = await local_api_client.patch(
        f"/api/v1/researches/{rid}?workspace_id={ws_id}",
        headers=headers,
        json={
            "pages": [
                {
                    "id": pages2[0]["id"],
                    "title": "Results",
                    "html": '<table><thead><tr><th>A</th></tr></thead><tbody><tr><td>1</td></tr></tbody></table><script>alert(1)</script>',
                }
            ]
        },
    )
    assert patch_res.status_code == 200
    patched_html = patch_res.json()["data"]["pages"][0]["html"]
    assert "<table>" in patched_html
    assert "<script>" not in patched_html
