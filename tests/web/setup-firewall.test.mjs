import test from "node:test";
import assert from "node:assert/strict";
import { describeFirewall, firewallResultMessage } from "../../singsong/web/static/js/setup-helpers.js";

test("describeFirewall keeps Windows UAC wording", () => {
  const text = describeFirewall({ platform: "win32", backend: "netsh", active: true });
  assert.match(text, /Windows Firewall/);
  assert.match(text, /UAC/);
});

test("describeFirewall reports ufw states", () => {
  assert.match(
    describeFirewall({ platform: "linux", backend: "ufw", active: true, allowed: true }),
    /already allows/,
  );
  assert.match(
    describeFirewall({ platform: "linux", backend: "ufw", active: true, allowed: false }),
    /does not allow/,
  );
  assert.match(
    describeFirewall({ platform: "linux", backend: "ufw", active: false }),
    /inactive/,
  );
  assert.match(
    describeFirewall({ platform: "linux", backend: "ufw", active: null }),
    /without an administrator password/,
  );
});

test("describeFirewall reports firewalld and generic fallback", () => {
  assert.match(
    describeFirewall({ platform: "linux", backend: "firewalld", active: false }),
    /not running/,
  );
  assert.match(
    describeFirewall({ platform: "linux", backend: "firewalld", active: true, allowed: true }),
    /already allows/,
  );
  assert.match(
    describeFirewall({ platform: "linux", backend: "iptables", active: null, allowed: null }),
    /No ufw or firewalld/,
  );
  assert.equal(describeFirewall(null), "");
});

test("firewallResultMessage includes the copyable command when manual", () => {
  const manual = firewallResultMessage({
    started: false,
    guidance: "No ufw or firewalld was detected.",
    command: "sudo iptables -I INPUT -p tcp --dport 8765 -j ACCEPT",
  });
  assert.match(manual, /No ufw or firewalld/);
  assert.match(manual, /sudo iptables -I INPUT -p tcp --dport 8765 -j ACCEPT/);
  const prompted = firewallResultMessage({
    started: true,
    guidance: "ufw is active and does not allow TCP 8765 yet.",
    command: "sudo ufw allow 8765/tcp",
  });
  assert.equal(prompted, "ufw is active and does not allow TCP 8765 yet.");
  assert.equal(firewallResultMessage(null), "");
});
