# Interface design references
Approved look for the new interface. Open the HTML files in a browser. They are references, not app code.

- `prototype.html`: opening scene, loader and live build (WebGL). The scene in `web/` is ported from it.
- `screens.html` (its pictures are in `web/public/art/`): every other screen.
- `render-art.js`: how `web/public/art/` was rendered from the prototype's scene. It expects a copy of the prototype, `render.html`, that exposes its scene as `window.__k`.
