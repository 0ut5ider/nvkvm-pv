# ABOUTME: Display a color change for every remote left click and space press.
# ABOUTME: Keep the same GTK 4 window across Weston RDP seat changes.
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib

window = Gtk.Window(title="GPU desktop response")
label = Gtk.Label()
window.set_child(label)
style = Gtk.CssProvider()
Gtk.StyleContext.add_provider_for_display(window.get_display(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
count = 0


def paint():
    color = "#2060e0" if count % 2 == 0 else "#f06020"
    style.load_from_data(f"window {{background-color: {color}; color: white; font-size: 32px;}}".encode())
    label.set_label(f"Remote input {count}")
    if count:
        print(count, window.get_renderer().__gtype__.name, file=render_log, flush=True)
    print(count, color, flush=True)


def key(controller, keyval, code, state):
    global count
    if keyval == Gdk.KEY_space:
        print("key", keyval, flush=True)
        count += 1
        paint()
        return True
    return False


def click(controller, presses, x, y):
    global count
    print("click", x, y, flush=True)
    count += 1
    paint()


render_log = open("render.log", "x")
keys = Gtk.EventControllerKey()
keys.connect("key-pressed", key)
window.add_controller(keys)
pointer = Gtk.GestureClick()
pointer.set_button(1)
pointer.connect("pressed", click)
window.add_controller(pointer)
paint()
window.fullscreen()
window.present()
GLib.MainLoop().run()
