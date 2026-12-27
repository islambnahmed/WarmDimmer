"""
A tray icon for Linux: StatusNotifierItem plus its menu protocol, spoken over
D-Bus.  KDE, XFCE, Cinnamon, MATE and Ubuntu's GNOME show these; other GNOME
desktops need the "AppIndicator" extension.  Offers the few pystray names that
tray.py uses, so nothing there has to know which system it is on.
"""
import os
import threading
import time

from jeepney import (DBusAddress, HeaderFields, MatchRule, MessageType, message_bus,
                     new_error, new_method_call, new_method_return, new_signal)
from jeepney.io.blocking import open_dbus_connection

ITEM, ITEM_PATH = "org.kde.StatusNotifierItem", "/StatusNotifierItem"
MENU, MENU_PATH = "com.canonical.dbusmenu", "/MenuBar"
PROPS = "org.freedesktop.DBus.Properties"
WATCHER = DBusAddress("/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher",
                      "org.kde.StatusNotifierWatcher")

_INTROSPECT = {
    ITEM_PATH: f"""<node><interface name="{ITEM}">
<property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
<property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
<property name="WindowId" type="i" access="read"/><property name="IconName" type="s" access="read"/>
<property name="IconPixmap" type="a(iiay)" access="read"/>
<property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
<property name="ItemIsMenu" type="b" access="read"/><property name="Menu" type="o" access="read"/>
<method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
<signal name="NewTitle"/><signal name="NewIcon"/><signal name="NewToolTip"/>
</interface></node>""",
    MENU_PATH: f"""<node><interface name="{MENU}">
<property name="Version" type="u" access="read"/><property name="TextDirection" type="s" access="read"/>
<property name="Status" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/>
<arg type="as" direction="in"/><arg type="u" direction="out"/><arg type="(ia{{sv}}av)" direction="out"/></method>
<method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/>
<arg type="a(ia{{sv}})" direction="out"/></method>
<method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/>
<arg type="v" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/>
<arg type="v" direction="in"/><arg type="u" direction="in"/></method>
<method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/>
<arg type="ai" direction="out"/></method>
<signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
</interface></node>""",
}


class MenuItem:
    def __init__(self, text, action, checked=None, default=False, enabled=True):
        self.text, self.action, self.checked = text, action, checked
        self.default, self.enabled = default, enabled

    @property
    def submenu(self):
        return self.action if isinstance(self.action, Menu) else None


class Menu:
    SEPARATOR = MenuItem("", None)

    def __init__(self, *items):
        self.items = items


class Icon:
    def __init__(self, name, icon=None, title=None, menu=None):
        self.name = name
        self._icon, self._title, self._menu = icon, title or name, menu
        self._lock = threading.Lock()
        self._signals = []          # queued by any thread, sent by run()
        self._notes = []
        self._revision = 1
        self._items = {}            # menu id -> MenuItem
        self._stop = False
        self.available = False      # something is actually showing the icon

    # ------------------------------------------- the part tray.py talks to
    @property
    def icon(self):
        return self._icon

    @icon.setter
    def icon(self, image):
        self._icon = image
        self._queue(ITEM, "NewIcon")

    @property
    def title(self):
        return self._title

    @title.setter
    def title(self, text):
        self._title = text
        self._queue(ITEM, "NewTitle")
        self._queue(ITEM, "NewToolTip")
        self.update_menu()          # the "Enabled" tick may have changed

    @property
    def menu(self):
        return self._menu

    @menu.setter
    def menu(self, menu):
        self._menu = menu

    def update_menu(self):
        with self._lock:
            self._revision += 1
            self._signals.append((MENU, "LayoutUpdated", "ui", (self._revision, 0)))

    def notify(self, text, title=None):
        with self._lock:
            self._notes.append((title or self.name, text))

    def stop(self):
        self._stop = True

    def _queue(self, interface, name):
        with self._lock:
            self._signals.append((interface, name, None, ()))

    # --------------------------------------------------------- the bus side
    def run(self):
        while not self._stop:
            try:
                with open_dbus_connection(bus="SESSION") as conn:
                    self._serve(conn)
            except Exception:
                self.available = False
                for _ in range(20):         # the session bus is gone or absent
                    if self._stop:
                        return
                    time.sleep(0.25)

    def _serve(self, conn):
        self.conn = conn
        self._service = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        conn.send(message_bus.RequestName(self._service))
        # A restarted panel forgets every icon, so register again when it is back.
        conn.send(message_bus.AddMatch(MatchRule(
            type="signal", interface="org.freedesktop.DBus", member="NameOwnerChanged")))
        self._register()
        while not self._stop:
            self._flush()
            try:
                msg = conn.receive(timeout=0.25)
            except TimeoutError:
                continue
            kind = msg.header.message_type
            if kind == MessageType.method_call:
                try:
                    reply = self._answer(msg)
                except Exception:
                    reply = new_error(msg, "org.freedesktop.DBus.Error.Failed")
                conn.send(reply)
            elif kind in (MessageType.method_return, MessageType.error):
                if msg.header.fields.get(HeaderFields.reply_serial) == self._registering:
                    self.available = kind == MessageType.method_return
            elif (kind == MessageType.signal
                  and msg.header.fields.get(HeaderFields.member) == "NameOwnerChanged"
                  and msg.body[0] == WATCHER.bus_name):
                self.available = False
                if msg.body[2]:
                    self._register()

    def _register(self):
        self._registering = next(self.conn.outgoing_serial)
        self.conn.send(new_method_call(WATCHER, "RegisterStatusNotifierItem", "s",
                                       (self._service,)), serial=self._registering)

    def _flush(self):
        with self._lock:
            signals, self._signals = self._signals, []
            notes, self._notes = self._notes, []
        for interface, name, signature, body in dict.fromkeys(signals):
            path = MENU_PATH if interface == MENU else ITEM_PATH
            self.conn.send(new_signal(DBusAddress(path, interface=interface), name, signature, body))
        for title, text in notes:
            self.conn.send(new_method_call(
                DBusAddress("/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                            "org.freedesktop.Notifications"),
                "Notify", "susssasa{sv}i",
                (self.name, 0, "warmdimmer", title, text, [], {}, 5000)))

    def _answer(self, msg):
        fields = msg.header.fields
        path, member = fields.get(HeaderFields.path), fields.get(HeaderFields.member)
        interface, body = fields.get(HeaderFields.interface), msg.body
        if member == "Introspect":
            return new_method_return(msg, "s", (_INTROSPECT.get(path, "<node/>"),))
        if interface == "org.freedesktop.DBus.Peer":
            return new_method_return(msg)
        if interface == PROPS:
            props = self._item_props() if body[0] == ITEM else self._menu_props()
            if member == "GetAll":
                return new_method_return(msg, "a{sv}", (props,))
            if member == "Get" and body[1] in props:
                return new_method_return(msg, "v", (props[body[1]],))
            return new_error(msg, "org.freedesktop.DBus.Error.InvalidArgs")
        if path == ITEM_PATH:
            if member == "Activate":
                self._activate_default()
            return new_method_return(msg)
        if member == "GetLayout":
            self._number_items()
            return new_method_return(msg, "u(ia{sv}av)",
                                     (self._revision, self._layout(body[0], body[1])))
        if member == "GetGroupProperties":
            self._number_items()
            wanted = body[0] or list(self._items)
            return new_method_return(msg, "a(ia{sv})",
                                     ([(i, self._props(i)) for i in wanted if i in self._items],))
        if member == "GetProperty":
            return new_method_return(msg, "v", (self._props(body[0])[body[1]],))
        if member == "Event":
            self._event(body[0], body[1])
            return new_method_return(msg)
        if member == "EventGroup":
            for event in body[0]:
                self._event(event[0], event[1])
            return new_method_return(msg, "ai", ([],))
        if member == "AboutToShow":
            return new_method_return(msg, "b", (False,))
        if member == "AboutToShowGroup":
            return new_method_return(msg, "aiai", ([], []))
        return new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod")

    # ----------------------------------------------------------- properties
    def _pixmaps(self):
        image = self._icon.convert("RGBA")
        out = []
        for size in (22, 48):
            r, g, b, a = image.resize((size, size)).split()
            from PIL import Image
            out.append((size, size, Image.merge("RGBA", (a, r, g, b)).tobytes()))
        return out

    def _item_props(self):
        return {
            "Category": ("s", "ApplicationStatus"), "Id": ("s", "warmdimmer"),
            "Title": ("s", self.name), "Status": ("s", "Active"), "WindowId": ("i", 0),
            "IconName": ("s", ""), "IconPixmap": ("a(iiay)", self._pixmaps()),
            "ToolTip": ("(sa(iiay)ss)", ("", [], self._title, "")),
            "ItemIsMenu": ("b", False), "Menu": ("o", MENU_PATH),
        }

    @staticmethod
    def _menu_props():
        return {"Version": ("u", 3), "TextDirection": ("s", "ltr"),
                "Status": ("s", "normal"), "IconThemePath": ("as", [])}

    # ----------------------------------------------------------------- menu
    def _number_items(self):
        """Ids follow the order of the tree, so they are stable until the menu
        itself is replaced."""
        self._items, self._children = {0: None}, {0: []}

        def walk(menu, parent):
            for item in menu.items:
                number = len(self._items)
                self._items[number] = item
                self._children[number] = []
                self._children[parent].append(number)
                if item.submenu:
                    walk(item.submenu, number)

        if self._menu:
            walk(self._menu, 0)

    def _props(self, number):
        item = self._items.get(number)
        if number == 0:
            return {"children-display": ("s", "submenu")}
        if item is Menu.SEPARATOR:
            return {"type": ("s", "separator")}
        props = {"label": ("s", item.text.replace("_", "__")), "enabled": ("b", bool(item.enabled)),
                 "visible": ("b", True)}
        if item.checked is not None:
            props["toggle-type"] = ("s", "checkmark")
            props["toggle-state"] = ("i", int(bool(item.checked(item))))
        if item.submenu:
            props["children-display"] = ("s", "submenu")
        return props

    def _layout(self, number, depth):
        children = [] if depth == 0 else [
            ("(ia{sv}av)", self._layout(n, depth - 1)) for n in self._children.get(number, [])]
        return number, self._props(number), children

    def _event(self, number, kind):
        item = self._items.get(number)
        if kind == "clicked" and item and callable(item.action):
            item.action(self, item)

    def _activate_default(self):
        for item in (self._menu.items if self._menu else ()):
            if item.default:
                item.action(self, item)
                return
