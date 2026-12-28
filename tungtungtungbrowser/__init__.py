"""Native iOS Safari automation with the CPU-only x86Sim phone backend."""
from .browser import Browser, Screenshot
from .guest import GuestError, GuestTransportError
from .inspector import InspectorSession
from .inspector_transport import InspectorError, InspectorTransport
from .page_capture import PageScreenshot
from .profile import BrowserProfile
from .x86sim import Runtime, X86SimError

__version__ = '0.2.0'
__all__ = ['Browser', 'Screenshot', 'GuestError', 'GuestTransportError', 'InspectorSession',
           'InspectorError', 'InspectorTransport', 'PageScreenshot', 'BrowserProfile', 'Runtime', 'X86SimError']
