"""FIDM core: everything that is independent of the desktop UI.

Nothing in this package may import Qt. The desktop application, the native
messaging host and the tests all use the core through plain Python APIs.
"""

__version__ = "0.5.0"
