let text = "";
let records = [];
let status = "";
const api = self.voidUI;

function render() {
  api.render([
    { type: "input", id: "note", label: "Note", value: text },
    { type: "button", id: "save", label: "Save note", disabled: !api.canWrite },
    { type: "button", id: "check", label: "Check browser isolation" },
    ...(status ? [{ type: "text", id: "status", text: status }] : []),
    ...records.map((record) => ({ type: "text", id: record.id, text: record.data.text })),
  ]);
}

async function refresh() {
  records = (await api.storage.list()).items;
  render();
}

api.onEvent(async (event) => {
  if (event.type === "input" && event.id === "note") {
    text = event.value;
  }
  if (event.type === "press" && event.id === "save" && text.trim()) {
    try {
      await api.storage.create({ text: text.trim() });
      text = "";
      await refresh();
    } catch (error) {
      status = error.message;
      render();
    }
  }
  if (event.type === "press" && event.id === "check") {
    if (typeof document !== "undefined" || typeof window !== "undefined") {
      status = "Unexpected DOM access";
      render();
      return;
    }
    self.addEventListener("securitypolicyviolation", (event) => {
      status = `No DOM access · ${event.effectiveDirective} blocked the network`;
      render();
    }, { once: true });
    await fetch("http://127.0.0.1:8316/health").catch(() => {});
  }
});
refresh().catch((error) => {
  status = error.message;
  render();
});
