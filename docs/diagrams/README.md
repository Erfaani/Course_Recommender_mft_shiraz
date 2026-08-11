# Architecture diagrams

Six Mermaid diagrams, covering the system end to end. Each is embedded in the
relevant doc under `docs/` and also kept here as a standalone `.mmd` source
file.

| File | Also embedded in |
|---|---|
| `01-system-architecture.mmd` | [`../architecture.md`](../architecture.md#system-architecture) |
| `02-user-flow.mmd` | [`../architecture.md`](../architecture.md#user-flow) |
| `03-recommendation-pipeline.mmd` | [`../architecture.md`](../architecture.md#the-recommendation-engine) |
| `04-wordpress-integration.mmd` | [`../wordpress-integration.md`](../wordpress-integration.md#sync-pipeline) |
| `05-database-erd.mmd` | [`../architecture.md`](../architecture.md#database-erd) |
| `06-deployment-architecture.mmd` | [`../deployment.md`](../deployment.md#deployment-architecture) |

## Opening these in draw.io / diagrams.net

draw.io has native Mermaid support — no conversion needed:

1. **Extras → Edit Diagram…** on a blank canvas, paste the contents of any
   `.mmd` file, and switch the format dropdown to **Mermaid**. draw.io
   renders it as an editable diagram you can then reshape, recolour or embed.
2. Alternatively, **Arrange → Insert → Advanced → Mermaid…** in newer draw.io
   versions does the same thing without opening the XML editor.

Either path turns the Mermaid source into real draw.io shapes (not a flat
image), so it stays editable — reflow layout, change the colour scheme, or
merge diagrams onto one page as needed.

## Rendering without draw.io

Any Markdown renderer with Mermaid support (GitHub, GitLab, VS Code with the
Mermaid extension, [mermaid.live](https://mermaid.live) for a quick SVG/PNG
export) renders these directly — that's also how they display inline in the
docs listed above.
