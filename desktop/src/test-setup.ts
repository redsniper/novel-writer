import "@testing-library/jest-dom/vitest";

// jsdom does not implement scrolling; ChatPanel scrolls to the newest message.
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => {};
}
