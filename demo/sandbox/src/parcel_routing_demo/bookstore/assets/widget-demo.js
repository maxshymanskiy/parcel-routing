"use strict";

const widget = document.querySelector("#delivery-widget");
const selection = document.querySelector("#demo-selection");
window.addEventListener("message", (event) => {
  if (event.source !== widget.contentWindow || event.origin !== widget.dataset.origin) return;
  const choice = event.data;
  if (choice?.type === "delivery.resize" && Number.isFinite(choice.height)) {
    widget.style.height = Math.min(Math.max(choice.height, 260), 900) + "px";
    return;
  }
  if (choice?.type === "delivery.selected" && typeof choice.delivery_id === "string") {
    selection.textContent = "Магазин отримав вибір пункту. Замовлення не оформлено.";
  }
});
