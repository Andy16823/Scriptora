"use strict";

const links = window.SKRIPTORA_LINKS || {};

document.querySelectorAll("[data-link]").forEach((element) => {
  const value = links[element.dataset.link];
  if (!value) return;

  try {
    const url = new URL(value, document.baseURI);
    const localPreview = url.protocol === "file:" && location.protocol === "file:";
    if (url.protocol !== "https:" && url.protocol !== "http:" && !localPreview) {
      throw new Error("Only HTTP(S) links and local preview links are supported.");
    }
    element.href = url.href;
    element.removeAttribute("aria-disabled");
    if (element.dataset.availableLabel) {
      element.textContent = element.dataset.availableLabel;
    }
  } catch (error) {
    console.error(`Invalid URL for ${element.dataset.link}:`, error);
  }
});
