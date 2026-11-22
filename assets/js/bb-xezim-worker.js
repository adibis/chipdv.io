// Runs a brokenbench exercise on Xezim compiled to WebAssembly, off the
// page's thread: compiling and simulating is one synchronous call that can
// take seconds, and the page can only stop a runaway run by terminating the
// worker. The engine is loaded on the first run and kept for later ones.
let engine = null;

self.onmessage = async (e) => {
  const { base, files, top, plusargs, maxTimeNs } = e.data;
  try {
    if (!engine) {
      self.postMessage({ stage: "loading" });
      engine = import(base + "xezim_web.js").then(async (m) => {
        await m.default({ module_or_path: base + "xezim_web_bg.wasm" });
        return m;
      });
    }
    const m = await engine;
    self.postMessage({ stage: "running" });
    const t0 = performance.now();
    const raw = m.compileAndRunProjectWithOptions(JSON.stringify(files), "sha256:brokenbench", top,
      BigInt(maxTimeNs), 1 << 20, 0, JSON.stringify({ plusargs }));
    self.postMessage({ result: JSON.parse(raw), seconds: (performance.now() - t0) / 1000 });
  } catch (err) {
    engine = null;
    self.postMessage({ error: String((err && err.message) || err) });
  }
};
