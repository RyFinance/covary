"use strict";
const save = document.querySelector("#save");
save.hidden = false;
save.addEventListener("click", () => {
  const raw = document.querySelector("#bundle").textContent;
  const data = JSON.parse(raw);
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "covary-" + data.plan.plan_id.slice(0, 10) + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
});
for (const plot of document.querySelectorAll(".plot")) {
  const bars = plot.querySelectorAll(".bar");
  for (const bar of bars) {
    bar.addEventListener("click", () => {
      for (const item of bars) item.setAttribute("aria-pressed", String(item === bar));
      plot.querySelector("output").textContent = bar.getAttribute("aria-label");
    });
  }
}
