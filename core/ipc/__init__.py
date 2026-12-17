"""Local communication between FIDM, its native messaging host and a second
FIDM start-up.

Requests travel over a Windows named pipe (no network port is opened) and
every connection must pass an HMAC challenge with a random key stored in
the user's FIDM data folder. Messages are JSON, never pickled objects.
"""
