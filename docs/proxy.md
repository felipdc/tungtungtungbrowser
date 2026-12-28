# Per-phone HTTPS proxy

Give every phone a separate loopback relay port and upstream session credentials.
The provider-neutral relay supports authenticated HTTP or HTTPS proxy gateways.
It accepts CONNECT to port 443 only and does not decrypt website traffic.

Create a private JSON file outside the repository:

```json
{"scheme":"https","host":"proxy.example.org","port":443,"username":"user","password":"secret"}
```

```sh
chmod 600 /private/path/phone-1.json
python -m tungtungtungbrowser proxy serve --config /private/path/phone-1.json \
  --port 31801 --metrics /private/path/phone-1-metrics.json
```

Keep the relay running (use your service manager in production). In a second
terminal, after starting the phone:

```sh
python -m tungtungtungbrowser --phone ttt-1 proxy set --port 31801 --strict-egress
```

The controller configures the real iOS dynamic-store system proxy using x86Sim's
native `netconfig` helper, then verifies it. Credentials remain in the host relay,
not in the device or command line. Metrics contain aggregate counts and gateway
status codes, not credentials or page content. Restart the relay to change its
credentials; configuration is read once on startup. An upstream 407 or 410 blocks
further gateway attempts until restart, preventing retries with rejected credentials
or an expired session. The status is recorded as `blocked_upstream_status`; renew
the provider session or correct credentials before restarting. No IP rotation is
performed automatically.

`--strict-egress` requires noninteractive sudo for iptables/ip6tables and cgroup
matching. It allows phone loopback traffic and rejects other direct IPv4/IPv6
traffic, including QUIC. Rules apply only to that phone's cgroup in a uniquely
named chain. Configuration failure leaves an installed guard in place. This is
an HTTP proxy, not a full VPN: host-mediated DNS and host services are outside
the phone cgroup. Plain external HTTP is unsupported. Verify the public egress
address independently before running a geography-sensitive workload.

Saved proxy settings and guards are reapplied when `phone start` completes.
A stopped relay causes requests to fail; there is no direct-connection fallback
with the strict guard active. Configure proxies before navigating external sites.
The guard is applied after boot, so it does not constrain pre-configuration
startup services. Do not treat it as complete sandboxing of untrusted code.

To disable the native proxy and remove only this controller's owned rules:

```sh
python -m tungtungtungbrowser --phone ttt-1 proxy clear
```

Clear while the phone is running. Separate phones need separate ports and
provider session credentials; sharing a gateway session may share an egress IP.
