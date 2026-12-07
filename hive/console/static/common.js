// Shared by both console pages: element builders and formatting.
// Every piece of text from a run (overseer rationales included) goes in through text nodes, never
// innerHTML, so nothing a run wrote can become markup.
"use strict";

const SVG_NS = "http://www.w3.org/2000/svg";

function build(element, attrs, children) {
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") element.setAttribute("class", value);
    else if (key === "style") Object.assign(element.style, value);
    else if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else element.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}

function h(tag, attrs, ...children) {
  return build(document.createElement(tag), attrs, children);
}

function s(tag, attrs, ...children) {
  return build(document.createElementNS(SVG_NS, tag), attrs, children);
}

function fmtScore(value, digits = 3) {
  return value === null || value === undefined ? "none" : value.toFixed(digits);
}

function fmtUsd(value) {
  if (value === null || value === undefined) return "none";
  if (value > 0 && value < 0.005) return "<$0.01";
  return "$" + value.toFixed(2);
}

function fmtDuration(seconds) {
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return "under a minute";
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours} h ${minutes % 60} min`;
  return `${Math.floor(hours / 24)} days`;
}

function fmtWhen(iso) {
  if (!iso) return "unknown";
  const moment = new Date(iso);
  const date = moment.toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const time = moment.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return `${date} ${time}`;
}

function fmtAgo(iso) {
  if (!iso) return "";
  return fmtDuration((Date.now() - new Date(iso).getTime()) / 1000) + " ago";
}

async function getJSON(url) {
  const response = await fetch(url, { cache: "no-store" });
  let body = null;
  try {
    body = await response.json();
  } catch (error) {
    body = null;
  }
  if (!response.ok) {
    const message = body && body.error ? body.error : `${response.status} ${response.statusText}`;
    throw new Error(message);
  }
  return body;
}

// A state as a coloured dot and words; running pulses, so a live run is visible at a glance.
function stateBadge(state) {
  return h("span", { class: `state state-${state.kind}` }, h("span", { class: "state-dot", "aria-hidden": "true" }), state.label);
}

function shortId(id) {
  return id ? id.slice(0, 8) : "none";
}
