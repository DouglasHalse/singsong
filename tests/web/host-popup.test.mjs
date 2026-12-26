import test from "node:test";
import assert from "node:assert/strict";
import { setupBannerText } from "../../singsong/web/static/js/host-popup.js";

test("setupBannerText reports remaining steps in order", () => {
  assert.equal(
    setupBannerText({ setup_complete: false }, ["youtube", "microphones", "network"]),
    "Setup steps remaining: YouTube Premium, Microphones, Phones and network.",
  );
  assert.equal(
    setupBannerText({ setup_complete: false }, ["microphones", "network"]),
    "Setup steps remaining: Microphones, Phones and network.",
  );
});

test("setupBannerText guides finishing when only setup_complete is pending", () => {
  assert.equal(
    setupBannerText({ setup_complete: false }, []),
    "Everything is ready. Press Finish setup.",
  );
});

test("setupBannerText confirms completion only when every step is saved", () => {
  assert.equal(
    setupBannerText({ setup_complete: true }, []),
    "Setup complete. You can reopen this popup any time to change microphones, the guest address, or the backing track.",
  );
  assert.equal(
    setupBannerText({ setup_complete: true }, ["network"]),
    "Setup steps remaining: Phones and network.",
  );
});
