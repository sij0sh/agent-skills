# Visual Proof

Show the project doing the thing that makes it worth installing, immediately under the opening pitch and above the first `##` heading. One high-signal artifact beats five abstract diagrams.

## Path A: Computer-Use Screenshot (`kind: "image"`)

Use for web apps, desktop GUIs, TUIs, games, visualizations, or anything whose output is visual.

1. **Pick the "wow" moment:** Choose the single state that proves the project's unique value (an error caught inline, a rendered scene, a live dashboard with realistic data, a completed diff). Never capture a blank login screen, empty state, or generic settings page.
2. **Capture with computer use or browser automation:** Launch the project locally with realistic fixture data. Use available computer-use tools, Playwright, or desktop screenshot capture to drive the app into that state and grab a clean shot.
3. **Crop and size cleanly:**
   - Remove OS window chrome, browser bookmarks, and dead whitespace.
   - Target `1200x720` (clean 16:9 or 16:10). `verify` rejects raster images narrower than 400px.
   - Save to `docs/assets/readme/proof.png` (or `.webp` / `.gif`). Keep PNG/WebP <= 500 KB and GIF <= 2 MB.
4. **Optional dark/light pair:** If the app has a dark theme, capture `proof-dark.png` too and set `proof.dark_file`. `render` emits a native `<picture>` media query so GitHub switches automatically.
5. **Alt text and caption:** `alt` states what the screenshot shows (not "screenshot"). `caption` (optional, 1 short sentence) explains what the reader is looking at.

## Path B: Real Terminal Output (`kind: "terminal"`)

Use for CLIs, libraries, compilers, scripts, and agent skills where formatted text output is the proof.

1. Run the actual command against a realistic input (never fabricate output).
2. Trim repetitive boilerplate to 6-15 lines that highlight the distinct output (diagnostics, timing, structured diff, generated artifact).
3. Put the exact command in `proof.command` and the verbatim output in `proof.output`.
4. If the command cannot be safely executed in the current environment, add `"proof"` to `brief.unverified` so `render` attaches a warning alert.

## When to Omit (`proof: null`)

Only set `proof: null` when a repo has no runnable output or visual surface at all (e.g., pure type definitions or a spec-only repo).
