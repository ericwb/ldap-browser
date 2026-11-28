/* The WebExtension API namespace: `browser` in Firefox, `chrome` in Chrome.
 * Both return promises in Manifest V3, so shared code only needs one name. */
export const ext = globalThis.browser ?? globalThis.chrome;
