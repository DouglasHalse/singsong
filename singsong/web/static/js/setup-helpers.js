export function describeFirewall(status) {
  if (!status || !status.platform) return "";
  if (status.platform === "win32") {
    return "Windows Firewall: SingSong asks Windows for permission (UAC) to allow guest phones on the private network.";
  }
  if (status.backend === "ufw") {
    if (status.active === false) return "ufw is installed but inactive, so no rule is needed.";
    if (status.active === null) return "ufw could not be checked without an administrator password.";
    if (status.allowed === true) return "ufw is active and already allows this port.";
    return "ufw is active and does not allow this port yet.";
  }
  if (status.backend === "firewalld") {
    if (status.active === false) return "firewalld is not running, so no rule is needed.";
    if (status.allowed === true) return "firewalld is running and already allows this port.";
    return "firewalld is running and does not allow this port yet.";
  }
  return "No ufw or firewalld was detected. Allow the port in your firewall if phones cannot connect.";
}

export function firewallResultMessage(result) {
  if (!result) return "";
  if (result.started) {
    return (
      result.guidance ||
      "Permission requested — approve the prompt, then test the guest URL from a phone."
    );
  }
  const guidance = result.guidance || "Allow the port in your firewall manually.";
  return result.command ? `${guidance} Command: ${result.command}` : guidance;
}
