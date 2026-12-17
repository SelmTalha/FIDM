"""Native Messaging host connecting the browser extension to FIDM.

- messaging: Chrome's stdio framing (4-byte length + JSON)
- host: the program Chrome starts; validates requests and forwards them to
  the running FIDM over the local channel (starting FIDM when needed)
- registration: writes the host manifest and the per-user registry keys
  Chrome and Brave read
"""
