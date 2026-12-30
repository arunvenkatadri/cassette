# Icon candidates for Cassette

Four original candidates, drawn before the owner supplied the icon the plugins now use (see `../README.md`). They are kept here, outside the plugin
bundles, in case one is wanted later. Each candidate is a plain SVG (shapes and gradients only, checked against the directory's SVG rule by `render.py`)
plus PNGs at 1024, 256 and 48 px in `png/`. `contact-sheet.png` shows all four large and small on a light and a dark background.

| | Idea |
| --- | --- |
| `1-tape` | A flat compact cassette on a teal tile |
| `2-cells` | The two reels drawn as cells with nuclei, inside a cassette outline |
| `3-strand` | A tape reel whose tape unwinds as a double helix |
| `4-monogram` | The letter C as a reel flange, with the hub in the middle |

Re-render everything with `uv run --with resvg-py --with pillow python design/icons/candidates/render.py`.
