"""Register individual keypad shortcuts on the macOS application thread."""
import ctypes as c
import logging

from keypad import MAC_KEYS

U = c.c_uint32
P = c.c_void_p
Status = c.c_int32
Callback = c.CFUNCTYPE(Status, P, P, P)
SIGNATURE = int.from_bytes(b'APad', 'big')
NOT_HANDLED = -9874


class HotKeyID(c.Structure):
    _fields_ = [('signature', U), ('code', U)]


class EventType(c.Structure):
    _fields_ = [('event_class', U), ('kind', U)]


class MacKeys:
    def __init__(self):
        api = c.CDLL('/System/Library/Frameworks/Carbon.framework/Carbon')
        self.api = api
        self.refs = {}
        self.held = set()
        self.handler = P()
        self.callback = Callback(self.handle)
        for name, result, args in [
            ('GetApplicationEventTarget', P, []),
            ('InstallEventHandler', Status, [P, Callback, U, c.POINTER(EventType), P, c.POINTER(P)]),
            ('RemoveEventHandler', Status, [P]),
            ('RegisterEventHotKey', Status, [U, U, HotKeyID, P, U, c.POINTER(P)]),
            ('UnregisterEventHotKey', Status, [P]),
            ('GetEventKind', U, [P]),
            ('GetEventParameter', Status, [P, U, U, P, U, P, P]),
        ]:
            fn = getattr(api, name)
            fn.restype, fn.argtypes = result, args

    def start(self, owner):
        self.owner = owner
        self.target = self.api.GetApplicationEventTarget()
        keyboard = int.from_bytes(b'keyb', 'big')
        types = (EventType * 2)(EventType(keyboard, 5), EventType(keyboard, 6))
        if not self.target or self.api.InstallEventHandler(
                self.target, self.callback, 2, types, None, c.byref(self.handler)):
            raise RuntimeError('Cannot install hotkey handler')
        if not self.register(92):
            raise RuntimeError('Keypad 9 unavailable')
        self.apply(owner.enabled)

    def register(self, code):
        ref = P()
        if self.api.RegisterEventHotKey(code, 0, HotKeyID(SIGNATURE, code),
                                        self.target, 0, c.byref(ref)):
            return False
        self.refs[code] = ref
        return True

    def release(self, keep_switch):
        for code in list(self.refs):
            if keep_switch and code == 92:
                continue
            self.api.UnregisterEventHotKey(self.refs.pop(code))
            self.held.discard(code)

    def apply(self, enabled):
        self.release(True)
        self.owner.enabled = False
        if enabled:
            for code in MAC_KEYS:
                if code != 92 and not self.register(code):
                    self.release(True)
                    self.owner.status('conflict')
                    return
            self.owner.enabled = True
        self.owner.status('on' if enabled else 'off')

    def handle(self, next_handler, event, data):
        try:
            key = HotKeyID()
            err = self.api.GetEventParameter(event, int.from_bytes(b'----', 'big'),
                int.from_bytes(b'hkid', 'big'), None, c.sizeof(key), None, c.byref(key))
            if err or key.signature != SIGNATURE or key.code not in self.refs:
                return NOT_HANDLED
            if self.api.GetEventKind(event) == 6:
                self.held.discard(key.code)
            elif key.code not in self.held:
                self.held.add(key.code)
                if key.code == 92:
                    self.apply(not self.owner.enabled)
                elif self.owner.enabled:
                    self.owner.events.put(('key', MAC_KEYS[key.code]))
            return 0
        except Exception:
            logging.exception('Keypad shortcut failed')
            return NOT_HANDLED

    def close(self):
        self.release(False)
        if self.handler.value:
            self.api.RemoveEventHandler(self.handler)
            self.handler = P()
