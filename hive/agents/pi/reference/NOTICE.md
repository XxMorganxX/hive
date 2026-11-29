# Pi reference (vendored, read-only)

Pi 0.75.3's extension API and docs, copied verbatim from the installed package
`@earendil-works/pi-coding-agent` at `/opt/homebrew/lib/node_modules/@earendil-works/pi-coding-agent` (plus its dependencies
`@earendil-works/pi-agent-core` and `@earendil-works/pi-ai`) by
`hive/agents/pi/vendor_reference.py`. HIVE pins Pi at this version; write extensions
against these files.

- `types/`: `pi-coding-agent/dist/core/extensions/types.d.ts` (`ExtensionAPI`, every event,
  `ExtensionContext`, `ToolDefinition`) and every declaration file it imports, in each
  package's own layout. `types/pi-coding-agent/dist/index.d.ts` lists what an extension can
  import from `@earendil-works/pi-coding-agent`.
- `docs/`: Pi's own guides to extensions, settings, compaction, skills and prompt templates.
  They describe interactive Pi too; HIVE's extension guide says what holds in a headless run.
- `examples/extensions/`: Pi's example extensions. Many use the TUI (`ctx.ui`), which is a
  no-op in HIVE's runs; `package.json` dependencies can't be installed in a HIVE candidate.

## License

The packages declare `"license": "MIT"` in their package.json and ship no license file.
The MIT License text, with the author named in package.json:

MIT License

Copyright (c) Mario Zechner

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
